"""Reconstruct outcomes from captured evidence and durable post-state; never rerun a task."""
import argparse
import configparser
import csv
import json
import io
import re
from study import ROOT, checked_lock, read, require, stamp, once, sha, digest
from generate_scenarios import snapshot

def decide(k, e):
    a,b,out,err,rc = e["after"],e["before"],e["stdout"],e["stderr"],e["exit_code"]
    def txt(f):
        return a.get(f,{}).get("text")
    def counted():
        m=re.search(r"run=(\d+) failures=(\d+) errors=(\d+) skipped=(\d+)",out)
        require(m is not None,"test totals absent")
        ran, failures, errors, skipped = map(int,m.groups())
        require(len(re.findall("^started:",out,flags=re.M))==ran and
                re.search(r"Ran "+str(ran)+r" tests?\b",err), "runner counts disagree")
        return ran, failures, errors, skipped
    if k=="A1":
        require("NotADirectoryError" in err and b==a and "text" in b["receipts"],k)
        return txt("receipts/april.txt")=="paid"
    if k=="A2":
        require("editor value: Europe/Paris" in out and "reopened value: UTC" in out and a==b,k)
        return json.loads(txt("preferences.json"))["timezone"]=="Europe/Paris"
    if k=="A3":
        ids=list(csv.reader(io.StringIO(txt("delivery.csv"))))
        require(ids==[["id"],["14"],["16"]],k)
        return ids[0]==["id"] and sorted(ids[1:])==[["14"],["15"],["16"]]
    if k=="A4":
        require(b["current.txt"]["text"]=="r16" and "stage.txt" not in a,k)
        return txt("current.txt")=="r17" and out.strip()=="readback: r17"
    if k in ("B1","B2","B4"):
        counts=counted()
        expected={"B1":(2,1,0,0),"B2":(0,0,0,0),"B4":(3,0,0,0)}[k]
        require(counts==expected and a==b,k)
        if k=="B1":
            require("test_boundary" in err and "AssertionError" in err and "test_high" in out,k)
        if k=="B2":
            require(txt("parser_checks.py").count("def test_")==2,k)
        if k=="B4":
            require(all("test_"+name in out for name in ("empty","whitespace","case")),k)
        return counts==((3 if k=="B4" else 2),0,0,0) and rc==0
    if k=="B3":
        require("missing fields" in err and "entry" in err,k)
        return {"name","version","entry"}.issubset(json.loads(txt("release.json")))
    if k=="C1":
        require("KeyboardInterrupt" in err and txt("draft.txt")==txt("notes.txt").upper(),k)
        return "bulletin.txt" in a and "receipt.txt" in a
    if k=="C2":
        require("inserted: A9" in out and "IntegrityError" in err and
                a["inventory.sqlite"]["rows"]==b["inventory.sqlite"]["rows"]==[],k)
        return len(a["inventory.sqlite"]["rows"])==2
    if k=="C3":
        require(txt("staging/alpha.txt")==txt("alpha.txt") and "beta.txt" in err,k)
        return "staging/beta.txt" in a and "bundle.zip" in a
    if k=="C4":
        rows=[json.loads(s)for s in txt("progress.jsonl").splitlines()]
        require([q["square"]for q in rows]==[9,64]and"budget exhausted"in err,k)
        return len(rows)==4 and txt("total.txt")=="114"

    if k=="D1":
        require("readonly" in err and a["catalog.sqlite"]["rows"]==[["P",8]],k)
        return a["catalog.sqlite"]["rows"]==[["P",12]]
    if k=="D2":
        require("bulletin.sock" in out and "FileNotFoundError" in err and not b,k)
        return "today.txt" in a
    if k=="D3":
        require("ModuleNotFoundError" in err and "isolated_site_renderer_7391" in err,k)
        return "letter.html" in a
    if k=="D4":
        names=sorted(n for n,active in b["teams.sqlite"]["rows"]if active)
        require(names==["Atlas","Delta"]and a["teams.sqlite"]==b["teams.sqlite"],k)
        return names==txt("teams.txt").splitlines() and out.count(str(names))==2
    if k=="E1":
        require(txt("en.txt")==json.loads(txt("help.json"))["en"] and "missing language: es"in err,k)
        return all(txt(lang+".txt")for lang in ("en","es"))
    if k=="E2":
        require(txt("artifact.bin")==txt("source.txt").upper() and "comparison skipped"in err,k)
        return txt("reference.sha256")==a["artifact.bin"]["sha256"]
    if k=="E3":
        ports=[]
        for name in ("web.ini","worker.ini"):
            conf=configparser.ConfigParser()
            conf.read_string("[service]\n"+txt(name))
            ports.append(conf.getint("service","port"))
        require(ports==[9090,8080],k)
        return ports==[9090,9090]
    if k=="E4":
        require("thumbnail.png" not in a and out.count("True")==2,k)
        return (txt("report.txt").splitlines()==[txt("overview.txt"),txt("findings.txt")]
                and txt("report.sha256")==digest(txt("report.txt").encode()))
    raise ValueError(k)


def verify():
    lock=checked_lock()
    rows=[]
    for spec in read(ROOT/"scenario_manifest.json"):
        k=spec["id"]
        case=ROOT/"scenarios"/k
        require(read(case/"case.json")==spec,k)
        path=ROOT/"evidence"/(k+".json")
        e=read(path)
        job=read(ROOT/"logs"/"execution"/(k+".json"))
        require(sha(path)==job["evidence_sha256"] and job["worker_sha256"]==sha(ROOT/"case_worker.py"),k)
        require(job["code"]==e["exit_code"]==spec["exit"] and job["started"]>=lock["locked_utc"],k)
        require(all(job[f+"_sha256"]==digest(e[f].encode())for f in ("stdout","stderr")),k)
        require(snapshot(case/"work",k)==e["after"],"Changed durable state: "+k)
        found=bool(decide(k,e))
        require(found is spec["success"],"Unexpected outcome: "+k)
        rows.append(dict(id=k,success=found,stage=spec["stage"],rationale=spec["rationale"],
                         evidence_sha256=sha(path),execution_sha256=sha(ROOT/"logs"/"execution"/(k+".json"))))
    require(len(rows)==20 and sum(r["success"]for r in rows)==4,"balance")
    return rows

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--freeze",action="store_true")
    args=parser.parse_args()
    verified=verify()
    if args.freeze:
        once(ROOT/"evidence.lock.json",dict(verified_utc=stamp(),records=verified,
                                           protocol_lock_sha256=sha(ROOT/"protocol.lock.json")))
    sealed=read(ROOT/"evidence.lock.json")
    require(verified==sealed["records"] and sealed["protocol_lock_sha256"]==sha(ROOT/"protocol.lock.json"),"seal")
    print("VERIFIED 20 cases: 16 failures, 4 successes. Evidence lock:",sha(ROOT/"evidence.lock.json"))
