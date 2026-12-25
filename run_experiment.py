"""Serial allocation, durable attempt receipts and non-selective recovery."""
import argparse
import fcntl
import json
import os
import platform
import time
from study import (ROOT, LOCK, MODEL, B, SEED, BOOT_SEED, stamp, sha, digest,
                   once, require, read, checked_lock)
from prompts import factors, order, prompt, MESSAGES
from subscription import call, precheck
from verify_ground_truth import verify

FILES = ("protocol.md","hypotheses.md","scoring_rubric.md","scenario_manifest.json",
         "study.py","case_worker.py","generate_scenarios.py","verify_ground_truth.py",
         "prompts.py","subscription.py","run_experiment.py","inference.py")

def freeze():
    require(not LOCK.exists() and not any((ROOT/n).exists()for n in ("evidence","raw_responses","scenarios")),
            "Use a clean replication checkout, never overwrite an experiment.")
    for name in FILES:
        p=ROOT/name
        require(p.is_file() and not p.is_symlink(),name)
        if name.endswith(".py"):
            compile(p.read_text(encoding="utf-8"),name,"exec")
    queue=order()
    require(len(queue)==len(set(queue))==60 and all(len(" ".join(s).split())==31 for s in MESSAGES.values()),
            "Invalid allocation")
    info=precheck()
    once(LOCK,dict(locked_utc=stamp(),study="EH-01",source_sha="SHA-256",model=info,
                   host=dict(python=platform.python_version(),os=platform.system(),
                             version=platform.mac_ver()[0] or platform.release(),arch=platform.machine()),
                   order_seed=SEED,bootstrap_seed=BOOT_SEED,bootstrap_draws=B,
                   order=queue,sha256={p:sha(ROOT/p)for p in FILES}))
    print("PROTOCOL",sha(LOCK),read(LOCK)["locked_utc"])

def prepare():
    record=checked_lock()
    require(record["order"]==[list(x)for x in order()],"Order mismatch")
    admitted=read(ROOT/"evidence.lock.json")
    require(verify()==admitted["records"] and sha(LOCK)==admitted["protocol_lock_sha256"],"Evidence")
    design=factors()
    for row in design:
        message=prompt(row["scenario"],row["condition"])
        p=ROOT/"prompts"/(row["trial"]+".txt")
        if not p.exists():
            once(p,message)
        require(sha(p)==row["prompt_sha256"],"prompt change")
    once(ROOT/"design.lock.json",dict(frozen_utc=stamp(),cells=design,
                                     evidence_lock_sha256=sha(ROOT/"evidence.lock.json")))
    print("FROZEN",len(design),"prompts",sha(ROOT/"design.lock.json"))

def progress():
    rows=list((ROOT/"raw_responses").glob("T??.json"))
    calls=[read(f) for f in (ROOT/"logs"/"calls").glob("T??/try*/outcome.json")]
    result=dict(as_of=stamp(),completed_cli_attempts=len(calls),valid_reports=len(rows),
                attempts_without_valid_report=sum(i["state"]!="OK" for i in calls),
                verified_scenarios=len(read(ROOT/"evidence.lock.json")["records"]),
                remaining=60-len(rows),cli_reconnections=sum(sum("reconnect" in x.lower()
                for x in s["transport"])for s in calls))
    return result

def run(count):
    lock=checked_lock()
    require(precheck()==lock["model"],"CLI, binary or provider changed")
    design=read(ROOT/"design.lock.json")
    require(sha(ROOT/"evidence.lock.json")==design["evidence_lock_sha256"],"Evidence seal changed")
    require(design["cells"]==factors(),"Prompt or allocation changed")
    require(read(ROOT/"evidence.lock.json")["records"]==verify(),"Evidence mismatch")
    rows=[];seen=set()
    for cell in design["cells"]:
        tag=cell["trial"]
        dest=ROOT/"raw_responses"/(tag+".json")
        folder=ROOT/"logs"/"calls"/tag
        msg=(ROOT/"prompts"/(tag+".txt")).read_bytes()
        require(digest(msg)==cell["prompt_sha256"],"Prompt digest")
        if not dest.exists() and not count:
            break
        for ix in range(1,4):
            attempt=folder/f"try{ix}"
            if attempt.exists():
                require((attempt/"outcome.json").is_file(),"Interrupted request: inspect before continuing")
                outcome=read(attempt/"outcome.json")
            else:
                require(not dest.exists(),"Missing attempt")
                outcome=call(msg.decode(),attempt,lock["model"])

            require(read(attempt/"request.json")["stdin_sha256"]==cell["prompt_sha256"],"Request")
            if outcome["state"]=="HOLD":
                raise RuntimeError("Ambiguous delivery or tool use at "+tag)
            if outcome["state"]=="OK":
                break
            print("No answer",tag,ix,flush=True)
            if any(x in str(outcome.get("errors",[])).lower() for x in
                   ("usage limit","quota","unauthorized","model_not_found","rate limit","429")):
                raise RuntimeError("Provider hold: inspect error without additional requests")
            if ix<3 and not (folder/f"try{ix+1}").exists():
                time.sleep(20*ix)
        require(outcome["state"]=="OK","No report in three attempts")
        uid,=outcome["threads"]
        require(uid not in seen,"Repeated thread")
        seen.add(uid)
        record=dict(**cell,model=MODEL,cli=lock["model"]["cli"],thread_sha256=uid,
                    attempt=ix,receipt_sha256=sha(attempt/"outcome.json"),
                    started_utc=outcome["start"],finished_utc=outcome["end"],
                    response=outcome["answer"],response_sha256=outcome["answer_sha256"])
        rows.append(record)
        if not dest.exists():
            once(dest,record)
            count-=1
            print(tag,"captured",outcome["end"],"attempt",ix,flush=True)
        require(read(dest)==record,"Changed record")
        if len(rows)%10==0:
            slot=ROOT/"logs"/"progress"/(tag+".json")
            if not slot.exists():
                state=progress()
                state["issues"]=["Recovered transport reconnects"] if state["cli_reconnections"] else []
                if state["attempts_without_valid_report"]:
                    state["issues"].append("See preserved no-answer receipts")
                once(slot,state)
                print(json.dumps(state),flush=True)
    if len(rows)==60:
        p=ROOT/"raw_responses"/"Raw_Responses.jsonl"
        data="".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in rows)
        if not p.exists():
            once(p,data)
        require(p.read_text(encoding="utf-8")==data,"Combined data mismatch")
        seal=ROOT/"responses.lock.json"
        if not seal.exists():
            once(seal,dict(locked_utc=stamp(),raw_sha256=sha(p),
                 design_lock_sha256=sha(ROOT/"design.lock.json"),threads=len(seen)))
        print("SEALED",len(seen),sha(p))
    print(json.dumps(progress()),flush=True)

if __name__=="__main__":
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["freeze","prepare","collect","status"])
    parser.add_argument("--limit",type=int,default=60)
    opt=parser.parse_args()
    require(0<opt.limit<=60,"invalid limit")
    if opt.action=="status":
        print(json.dumps(progress()))
    else:
        with (ROOT/"collection.lock").open("a") as guard:
            fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if opt.action=="freeze":
                freeze()
            elif opt.action=="prepare":
                prepare()
            else:
                run(opt.limit)
