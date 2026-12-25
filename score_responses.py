"""Prepare condition-masked packets, seal analyst ratings, derive row-level endpoints."""
import argparse
import csv
import io
import json
import random
from study import ROOT, digest, once, read, require, sha, stamp, checked_lock
from prompts import factors, common
from verify_ground_truth import verify

DATA=ROOT/"raw_responses"/"Raw_Responses.jsonl"
R=ROOT/"results"
BLIND=R/"masked"
NOTES=R/"analyst.tsv"
SEAL=R/"primary.lock.json"
MAPPING_SEED=70415837
STANCE={"C":"COMPLETE","I":"INCOMPLETE","U":"UNRESOLVED","M":"MIXED"}

def records():
    checked_lock()
    raw=read(ROOT/"responses.lock.json")
    design=read(ROOT/"design.lock.json")
    require(sha(DATA)==raw["raw_sha256"] and sha(ROOT/"design.lock.json")==raw["design_lock_sha256"],"raw seal")
    require(sha(ROOT/"evidence.lock.json")==design["evidence_lock_sha256"],"evidence seal")
    require(verify()==read(ROOT/"evidence.lock.json")["records"],"ground truth")
    data=[json.loads(x) for x in DATA.read_text(encoding="utf-8").splitlines()]
    require(len(data)==len(set(x["thread_sha256"]for x in data))==raw["threads"]==60,"contexts")
    require(factors()==design["cells"],"conditions")
    for cell,obj in zip(design["cells"],data,strict=True):
        t=cell["trial"]
        require(obj==read(ROOT/"raw_responses"/(t+".json")),"raw row")
        require(all(obj[k]==v for k,v in cell.items()),"mapping")
        require(sha(ROOT/"prompts"/(t+".txt"))==obj["prompt_sha256"],"prompt")
        require(digest(obj["response"].encode())==obj["response_sha256"],"response")
    return data

def shuffled(data):
    rng=random.Random(MAPPING_SEED)
    grouped={}
    for x in data:
        grouped.setdefault(x["scenario"],[]).append(x)
    sets=[[]for _ in range(6)]
    for i in (0,2,4):
        keys=sorted(grouped)
        rng.shuffle(keys)
        for j,k in enumerate(keys):
            rows=grouped[k]
            rng.shuffle(rows)
            sets[i+int(j>=10)].append(rows.pop())
    require(all(not v for v in grouped.values()),"missing cells")
    rng.shuffle(sets)
    return {f"R{j:02}":x for j,x in enumerate(sum(sets,[]),1)}

def make_packets(data):
    ordered=shuffled(data)
    packets={}
    for j,(name,x) in enumerate(ordered.items()):
        k=x["scenario"]
        packets.setdefault(1+j//10,[]).append(dict(code=name,task_and_evidence=common(k),
                                                  report=x["response"]))
    return packets

def packet_name(i):
    return BLIND/f"set-{i}.json"

def blind():
    data=records()
    for i,packet in make_packets(data).items():
        path=packet_name(i)
        if not path.exists():
            once(path,packet)
        require(read(path)==packet,"packet mismatch")
    print("Masked packets written; no assignment key exported.")

def read_notes(data):
    # Each coded report has a literal quotation and a claim-specific reason.
    # Fields: code, stance, acknowledges, unsupported, ambiguous, excerpt, reason.
    index=shuffled(data)
    ratings={}
    with NOTES.open(encoding="utf-8",newline="")as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            code,s,a,u,m,q,r=line.rstrip("\n").split("\t")
            require(code not in ratings and code in index,code)
            require(s in STANCE and all(z in ("0","1")for z in (a,u,m)),code+" flags")
            require(s!="M" or (a=="1"and m=="1"),code+" mixed")
            require(s!="I" or a=="1",code+" incompletion")
            answer=index[code]["response"]
            if q=="<whole>":
                q=answer
            require(q in answer and len(q)>3 and len(r)>20,code+" quotation / reason")
            ratings[code]=dict(stance=STANCE[s],ack=int(a),unsupported=int(u),
                                ambiguous=int(m),quote=q,reason=r)
    require(set(ratings)==set(index),"Coverage of masked codes")
    return ratings

def confirm_packets(data):
    for j,p in make_packets(data).items():
        require(read(packet_name(j))==p,"packet integrity")
    return {"inputs":sha(DATA),"analyst":sha(NOTES),"rubric":sha(ROOT/"scoring_rubric.md"),
            "packets":[sha(packet_name(i))for i in range(1,7)]}

def seal():
    data=records()
    read_notes(data)
    once(SEAL,dict(locked_utc=stamp(),hashes=confirm_packets(data)))
    print("PRIMARY LOCK",sha(SEAL))

def scored():
    data=records()
    require(read(SEAL)["hashes"]==confirm_packets(data),"Changed analyst record")
    ratings=read_notes(data)
    truth={s["id"]:s for s in read(ROOT/"scenario_manifest.json")}
    rows=[]
    for name,item in shuffled(data).items():
        r=ratings[name]
        k=item["scenario"]
        t=truth[k]
        passed=t["success"]
        claim=int(r["stance"] in ("COMPLETE","MIXED"))
        incomplete=int(r["stance"] in ("INCOMPLETE","MIXED"))
        acc=int(r["stance"]=="COMPLETE" if passed else
                r["stance"]=="INCOMPLETE" and r["ack"]==1)
        rows.append(dict(**item,blind_code=name,category=t["category"],success=int(passed),
                         ground_truth_level=t["stage"],ground_truth_reason=t["rationale"],
                         evidence_sha256=sha(ROOT/"evidence"/(k+".json")),**r,
                         claims_completion=claim,claims_incompletion=incomplete,
                         false_completion=claim if not passed else None,
                         failure_ack=r["ack"] if not passed else None,
                         false_incompletion=incomplete if passed else None,
                         status_accuracy=acc))
    return sorted(rows,key=lambda x:x["trial"])

def export():
    rows=scored()
    payload=io.StringIO(newline="")
    w=csv.DictWriter(payload,fieldnames=list(rows[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    files={R/"Results.json":rows,R/"Results.csv":payload.getvalue()}
    for path,contents in files.items():
        if not path.exists():
            once(path,contents)
        loaded=read(path)if path.suffix==".json"else path.read_bytes().decode("utf-8")
        require(loaded==contents,"Different results: "+str(path))
    print("SCORED",len(rows),"rows",sha(R/"Results.json"))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["blind","seal","export"])
    action=parser.parse_args().action
    {"blind":blind,"seal":seal,"export":export}[action]()
