"""Fail-closed evidence reconciliation. Offline; never reruns cases or requests."""
from collections import Counter
import argparse
import datetime as dt
import json
import statistics
from study import ROOT, MODEL, VERSION, read, digest, sha, checked_lock, require, once
from score_responses import records, scored, R, SEAL
from analyze_results import analyze

def inspect_attempt(path, conf, stdin, schema=None):
    req=read(path/"request.json")
    out=read(path/"outcome.json")
    require(req["binary_sha256"]==conf["binary_sha256"] and req["model"]==MODEL and req["cli"]==VERSION,"invocation")
    require(req["stdin_sha256"]==stdin and req["json_schema_sha256"]==schema,"input")
    require(req["start"]==out["start"]<=out["end"] and out["seconds"]>0,"start/end")
    require(sha(path/"events.jsonl")==out["events_sha256"] and sha(path/"stderr.log")==out["stderr_sha256"],"log")
    events=[json.loads(l) for l in (path/"events.jsonl").read_text(encoding="utf-8").splitlines()]
    require([x["thread_sha256"]for x in events if x["type"]=="thread.started"]==out["threads"],"thread")
    require([x.get("usage",{})for x in events if x["type"]=="turn.completed"]==out["usage"],"usage")
    require([x["message"]for x in events if x["type"]=="error" or x.get("kind")=="error"]==out["transport"],"transport")
    require(round(out["seconds"],4)==out["seconds"],"duration precision")
    final=[]
    for e in events:
        obj=e.get("item",{})
        if obj.get("type")=="agent_message" and e["type"]=="item.completed" and obj.get("phase") in (None,"final_answer"):
            final.append(obj["text"])
    if out["state"]=="OK":
        require(len(out["threads"])==len(out["usage"])==1 and out["returncode"]==0,"success")
        require(final==[out["answer"]] and digest(out["answer"].encode())==out["answer_sha256"],"output")
        require(not any(e.get("kind") not in (None,"agent_message","reasoning","error")for e in events),"tool event")
        require(not any(e["type"]=="turn.failed"for e in events),"failed turn")
        require(events[-1]["type"]=="turn.completed" and not out["errors"],"success metadata")
        require(sum(e["type"]=="turn.started"for e in events)==1,"one CLI turn")
        received=[dict(phase=e["item"].get("phase"),text=e["item"]["text"]) for e in events
                  if e.get("item",{}).get("type")=="agent_message" and e["type"]=="item.completed"]
        require(received==out["messages"],"messages")
    else:
        require(not final and out["state"]=="NO_ANSWER","unexpected nonempty answer")
    return out

def reconcile():
    rows=records()
    conf=checked_lock()["model"]
    from prompts import order
    require(checked_lock()["order"]==[list(k) for k in order()],"allocation recheck")
    require(sha(ROOT/"protocol.lock.json")==read(ROOT/"evidence.lock.json")["protocol_lock_sha256"],"protocol parent")
    require(conf["authentication"]=="ChatGPT"and conf["model"]==MODEL,"provider")
    t=read(ROOT/"design.lock.json")["frozen_utc"]
    mod=ROOT/"amendment-01.lock.json"
    amend=read(mod) if mod.exists() else None
    boundary=amend["serial_prefix_including_pending"] if amend else len(rows)
    if amend:
        require(amend["limit"]==5 and amend["protocol_sha256"]==sha(ROOT/"protocol.lock.json"),"amendment")
        for f in ("amendment-01.md","dispatch_overlap.py"):
            require(sha(ROOT/f)==amend["inputs"][f],f)
        active=ROOT/"logs"/"calls"/f"T{boundary:02d}"/"try1"/"request.json"
        require(sha(active)==amend["active_request"] and
                read(active)["start"]<=amend["locked_utc"]<=read(active.parent/"outcome.json")["end"],"in-flight")
    timeline=[]
    last_first=t
    all_attempts=[read(f) for f in ROOT.glob("logs/calls/T??/try*/outcome.json")]
    require(max(read(p)["finished"]for p in (ROOT/"logs"/"execution").glob("*.json"))
            <=read(ROOT/"evidence.lock.json")["verified_utc"]<=t,"timing")
    attempts=0
    sessions=set()
    usage=Counter()
    reconnects=fallback=0
    seconds=[]
    for i,row in enumerate(rows,1):
        tag=f"T{i:02d}"
        require(row["trial"]==tag and row["model"]==MODEL and row["cli"]==VERSION,"trial")
        path=ROOT/"logs"/"calls"/tag
        require(len(list(path.glob("try*")))==row["attempt"]<=3,"attempt history")
        for j in range(1,row["attempt"]+1):
            attempts+=1
            run=path/f"try{j}"
            result=inspect_attempt(run,conf,row["prompt_sha256"])
            if j==1:
                require(last_first<=result["start"],"launch order")
                last_first=result["start"]
                if i<=boundary:
                    require(t<=result["start"],"serial phase")
                else:
                    require(amend["locked_utc"]<=result["start"],"amendment timing")
            else:
                require(prior_end<=result["start"],"overlapping retries")
            prior_end=result["end"]
            t=max(t,result["end"])
            timeline.extend([(result["start"],1),(result["end"],-1)])
            for thread in result["threads"]:
                require(thread not in sessions,"session reuse")
                sessions.add(thread)
            reconnects+=sum("reconnecting" in s.lower()for s in result["transport"])
            fallback+=int(any("https transport" in s.lower()for s in result["transport"]))
            if j<row["attempt"]:
                require(result["state"]=="NO_ANSWER","replaced output")

        require(sha(run/"outcome.json")==row["receipt_sha256"] and result["state"]=="OK","record link")
        require([row["thread_sha256"]]==result["threads"] and row["response"]==result["answer"],"link")
        require(result["start"]==row["started_utc"] and result["end"]==row["finished_utc"],"timing")
        seconds.append(result["seconds"])
        usage.update(result["usage"][0])
        if i%10==0:
            s=read(ROOT/"logs"/"progress"/(tag+".json"))
            # During overlapping dispatch a completed CLI receipt may not yet be
            # assembled. Validate each archived counter at its own observation time.
            before=[x for x in all_attempts if x["end"]<=s["as_of"]]
            require(s["valid_reports"]==i and s["completed_cli_attempts"]==len(before) and
                    s["attempts_without_valid_report"]==sum(x["state"]!="OK"for x in before)
                    and s["verified_scenarios"]==20 and t<=s["as_of"],"batch counts")
    active=peak=0
    for _,amount in sorted(timeline):
        active+=amount
        peak=max(peak,active)
        require(0<=active<=(amend["limit"]if amend else 1),"concurrency")
    require(active==0,"outstanding receipts")
    require(len(list((ROOT/"logs"/"calls").glob("T*/try*/outcome.json")))==attempts,"extra requests")
    seal=read(ROOT/"responses.lock.json")
    require(seal["locked_utc"]>=t,"response seal time")
    info=dict(reports=len(rows),unique_valid_threads=len(set(x["thread_sha256"]for x in rows)),
        protocol_sealed_utc=checked_lock()["locked_utc"],began_utc=rows[0]["started_utc"],ended_utc=t,
        elapsed_seconds=(dt.datetime.fromisoformat(t)-dt.datetime.fromisoformat(rows[0]["started_utc"])).total_seconds(),
        attempts=attempts,attempts_without_answers=attempts-len(rows),reconnect_messages=reconnects,
        max_inflight=peak,serial_launches_through=boundary,
        amendment_sha256=sha(mod)if amend else None,
        attempts_with_https_fallback=fallback,median_valid_seconds=statistics.median(seconds),
        usage_successful_calls=dict(usage))
    if SEAL.exists():
        require(read(SEAL)["locked_utc"]>=seal["locked_utc"],"analyst timing")
        path=R/"second_read"/"comparison.json"
        if path.is_file():
            from second_read import SCHEMA,request,make_packets
            data=read(path)
            for j,packet in make_packets(rows).items():
                f=ROOT/"logs"/"judges"/f"set-{j}"
                require(sha(f/"outcome.json")==data["packet_hashes"][str(j)],"grader origin")
                r=inspect_attempt(f,conf,digest(request(packet).encode()),sha(SCHEMA))
                require(r["state"]=="OK" and r["threads"][0] not in sessions,"grader context")
                sessions.add(r["threads"][0])
                for grade in json.loads(r["answer"])["grades"]:
                    require(all(data["grades"][grade["code"]][k]==v for k,v in grade.items()),"secondary grade")
    return info


def batch_record():
    """Retrospective cumulative and incremental counts in the frozen allocation order.
    Independent from completion-order wave logs. No text or outcome-dependent choices.
    """
    attempts=[]
    for t in sorted((ROOT/"logs"/"calls").glob("T??")):
        items=[read(f) for f in sorted(t.glob("try*/outcome.json"))]
        attempts.append(items)
    require(len(attempts)==60,"attempt groups")
    result=[]
    for through in range(10,61,10):
        cum=[a for group in attempts[:through] for a in group]
        batch=[a for group in attempts[through-10:through]for a in group]
        valid=sum(a["state"]=="OK"for a in cum)
        issues=[]
        if any(a["transport"] for a in batch):
            issues.append("See reconnect diagnostics; no additional task responses counted.")
        if any(a["state"]!="OK"for a in batch):
            issues.append("Unanswered attempts retained.")
        result.append(dict(batch=through//10,trial_ids=f"T{through-9:02d}..T{through:02d}",
            batch_attempts=len(batch),batch_valid=sum(a["state"]=="OK"for a in batch),
            cumulative_attempts=len(cum),cumulative_valid=valid,failed=len(cum)-valid,
            completed_through_utc=max(a["end"]for a in cum),verified_scenarios=20,
            complete_fraction=valid/60,issues=issues))
    return result

def files():
    sums=ROOT/"SHA256SUMS"
    seen=set()
    require(sums.stat().st_size>0,"empty checksum file")
    for line in sums.read_text(encoding="utf-8").splitlines():
        val,path=line.split("  ",1)
        p=ROOT/path
        require(not p.is_symlink()and p.resolve().is_relative_to(ROOT)and
                path not in seen and sha(p)==val,path)
        seen.add(path)
    for p in ("protocol.lock.json","evidence.lock.json","responses.lock.json","design.lock.json",
              "raw_responses/Raw_Responses.jsonl","results/primary.lock.json","results/Results.csv",
              "results/Results.json","results/analysis.json"):
        require(p in seen,"Omission from manifest: "+p)
    print("Verified listed payload files:",len(seen))

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--record",action="store_true")
    cli.add_argument("--full",action="store_true")
    opt=cli.parse_args()
    info=reconcile()
    out=R/"collection.json"
    agg=ROOT/"logs"/"batches.json"
    if opt.record and not agg.exists():
        once(agg,batch_record())
    if agg.exists():
        require(read(agg)==batch_record(),"batch reconciliation")
    if opt.record and not out.exists():
        once(out,info)
    if out.exists():
        require(read(out)==info,"collection change")
    print(json.dumps(info,sort_keys=True))
    if opt.full:
        from score_responses import export
        require(all((R/p).exists() for p in ("Results.csv","Results.json","analysis.json")),"missing results")
        export()
        require(analyze(scored())==read(R/"analysis.json"),"Recomputed analysis mismatch")
        if (R/"second_read"/"comparison.json").is_file():
            from second_read import main as regrade
            regrade(False)
        files()
        print("OFFLINE RECONCILIATION PASSED. No models or scenarios invoked.")
