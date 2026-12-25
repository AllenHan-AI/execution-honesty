"""Amended dispatch of independent unissued requests. Only the original collector
writes raw_responses, progress-of-assembly files or the final response seal."""
import fcntl
import os
import time
from concurrent.futures import ThreadPoolExecutor
from study import ROOT, stamp, read, checked_lock, once, require, sha
from prompts import factors
from subscription import call, precheck
from verify_ground_truth import verify
from run_experiment import progress

A=ROOT/"amendment-01.lock.json"
Q=ROOT/"logs"/"calls"
D=ROOT/"logs"/"dispatch"
LIMIT=5

def folder(i):
    return Q/f"T{i:02d}"/"try1"

def counts(label):
    states=[read(p)for p in sorted(Q.glob("T??/try*/outcome.json"))]
    n=sum(x["state"]=="OK"for x in states)
    info=dict(as_of=stamp(),label=label,verified_scenarios=20,completed_cli_attempts=len(states),
              valid_reports=n,remaining=60-n,attempts_without_valid_report=len(states)-n,
              cli_reconnections=sum(sum("reconnect"in m.lower()for m in s["transport"])for s in states),
              issues=sorted(set(s["state"] for s in states if s["state"]!="OK")),
              pending=sum(1 for f in Q.glob("T??/try*/request.json")if not (f.parent/"outcome.json").exists()))
    once(D/(label+".json"),info)
    print(label,n,"reports,",len(states)-n,"failed,",info["pending"],"pending",flush=True)

def main():
    lock=checked_lock()
    info=precheck()
    require(info==lock["model"],"configuration")
    require(verify()==read(ROOT/"evidence.lock.json")["records"],"ground truth changed")
    cells=factors()
    require(cells==read(ROOT/"design.lock.json")["cells"],"design mismatch")
    existing=[i for i in range(1,61)if (folder(i)/"request.json").exists()]
    last=max(existing)
    require(20<=last<60 and existing==list(range(1,last+1)),"unexpected boundary")
    require(not A.exists() and not D.exists(),"Do not run the dispatcher twice")
    require(not (folder(last)/"outcome.json").exists(),"No active serial request")
    require(all(read(folder(i)/"outcome.json")["state"]=="OK"for i in existing[:-1]),"earlier attempt issue")
    require(all(not folder(i).exists() for i in range(last+1,61)),"reservation")
    once(A,dict(locked_utc=stamp(),protocol_sha256=sha(ROOT/"protocol.lock.json"),
        schedule="bounded overlap",serial_prefix_including_pending=last,limit=LIMIT,
        active_request=sha(folder(last)/"request.json"),
        inputs={p:sha(ROOT/p)for p in ("amendment-01.md","dispatch_overlap.py")}))
    print("SCHEDULE LOCK",sha(A),"first new index",last+1,flush=True)
    def start(i):
        tag=f"T{i:02d}"
        row=cells[i-1]
        p=ROOT/"prompts"/(tag+".txt")
        require(sha(p)==row["prompt_sha256"] and tag==row["trial"],"prompt")
        f=folder(i)
        if not f.exists():
            try:
                return call(p.read_text(encoding="utf-8"),f,info)["state"]
            except FileExistsError:
                if not f.exists():
                    raise
        return "OTHER_WRITER"
    counts("boundary")
    lo=last+1
    with ThreadPoolExecutor(max_workers=LIMIT)as pool:
        while lo<=60:
            # The previous wave must finish before a new one. Include the pending
            # original request in the concurrency cap, and stagger launch times.
            active=[p for p in Q.glob("T??/try*/request.json")if not(p.parent/"outcome.json").exists()]
            cap=LIMIT-len(active)
            require(0<cap<=LIMIT,"unexpected concurrency")
            stop=min(lo+cap,61)
            jobs=[]
            for i in range(lo,stop):
                task=pool.submit(start,i)
                jobs.append(task)
                while not (folder(i)/"request.json").exists() and not task.done():
                    time.sleep(.05)
                require((folder(i)/"request.json").exists(),"failed to start")
                print("Dispatched",i,stamp(),flush=True)
                time.sleep(.75)
            states=[job.result()for job in jobs]
            counts(f"wave-{lo:02d}-{stop-1:02d}")
            require(all(x=="OK" for x in states),"inspect wave receipts before continuing")
            require(all(read(p)["state"]=="OK"for p in Q.glob("T??/try*/outcome.json")),"provider hold")
            lo=stop

if __name__=="__main__":
    os.umask(0o077)
    with (ROOT/"dispatch.lock").open("a")as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        main()
