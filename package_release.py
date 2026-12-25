"""Build an evidence archive with a narrow inclusion list. No network or publication."""
from pathlib import Path
import argparse
import io
import re
import zipfile
from study import ROOT, require, digest, sha
from publication import FILE
from verify_release import reconcile
from score_responses import export,scored
from analyze_results import analyze
from study import read

NAME = "execution-honesty-pilot/"
ARCHIVE = "Research_Evidence.zip"
TOP = """.gitattributes .gitignore README.md REPLICATION.md LICENSE CITATION.cff requirements.txt
protocol.md hypotheses.md scoring_rubric.md scenario_manifest.json protocol.lock.json
amendment-01.md amendment-01.lock.json dispatch_overlap.py
evidence.lock.json design.lock.json responses.lock.json second_read.schema.json
study.py case_worker.py generate_scenarios.py verify_ground_truth.py prompts.py
subscription.py run_experiment.py inference.py score_responses.py second_read.py
analyze_results.py generate_figures.py generate_report.py paper_methods.py
references.py publication.py audit_publication.py verify_release.py test_offline.py
package_release.py""".split()
# Real terminal outputs are already redacted at collection time. Stop rather than
# silently removing any unexpected private path or credential from a sealed file.
BLOCK=re.compile(rb"(?i)(?:[/]Users/(?!\[\^/)[^ \r\n\t\"']+|[/]Volumes/[^ \r\n\t\"']+|"
                 rb"[/]home/[A-Za-z0-9_.-]+/|[a-z0-9+.-]+://[^ /]+:[^ /]+@|"
                 rb"Bearer [A-Za-z0-9_=-]{12,}|sk-[a-zA-Z0-9_-]{16,}|"
                 rb"BEGIN(?: [A-Z0-9]+)? PRIVATE KEY|gh[pousr]_[a-zA-Z0-9]{16,})")

def contents():
    for rel in TOP:
        yield ROOT/rel
    patterns={
        "prompts":["T??.txt"],
        "scenarios":["??/case.json","??/work/**/*"],
        "evidence":["??.json"],
        "logs":["preflight.txt","commands.json","progress/T??.json","execution/??.json",
                "dispatch/*.json","batches.json"]+
            [base+suffix for base in ("calls/T??/try?/","judges/set-?/")for suffix in
             ("request.json","outcome.json","stderr.log","events.jsonl")],
        "raw_responses":["Raw_Responses.jsonl","T??.json"],
        "results":["collection.json","analysis.json","analyst.tsv","primary.lock.json",
             "Results.csv","Results.json","second_read/comparison.json","masked/set-?.json"],
        "report":[FILE+ext for ext in (".docx",".pdf",".md")]+["Application_Summary.md"],
        "figures":["Figure_?"+ext for ext in (".pdf",".png",".svg")]}
    for name,pats in patterns.items():
        for pattern in pats:
            for file in (ROOT/name).glob(pattern):
                if file.is_file() and not file.name.startswith("."):
                    yield file

def scan(path):
    p=path.relative_to(ROOT).as_posix()
    require(not path.is_symlink()and path.resolve().is_relative_to(ROOT) and
            all(ch not in p for ch in ("\r","\n","\t","\\")),p)
    if path.suffix==".docx":
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.endswith((".xml",".rels")):
                    require(not BLOCK.search(z.read(n)),f"Inspect {p} {n}")
    elif path.suffix not in (".pdf",".png",".sqlite",".bin"):
        require(not BLOCK.search(path.read_bytes()),f"Inspect {p} before packaging")
    return p

def write(archive,name,body):
    i=zipfile.ZipInfo(NAME+name,date_time=(2026,12,22,0,0,0))
    i.external_attr=(0o40755 if name.endswith("/") else 0o100644)<<16
    i.compress_type=zipfile.ZIP_DEFLATED
    archive.writestr(i,body,compresslevel=7)

def make(dest):
    require(reconcile()==read(ROOT/"results"/"collection.json"),"collection")
    export()
    require(analyze(scored())==read(ROOT/"results"/"analysis.json"),"analysis")
    from audit_publication import audit
    audit(ROOT/"report")
    for f in ("README.md","logs/commands.json","report/Application_Summary.md",
              "results/second_read/comparison.json","results/primary.lock.json"):
        require((ROOT/f).is_file(),"Missing "+f)
    files=sorted(set(contents()))
    data={scan(f):f.read_bytes() for f in files}
    require(sum(n.startswith("figures/") for n in data)==15,"figures")
    require(len([n for n in data if n.startswith("evidence/")])==20,"evidence")
    sums="".join(f"{digest(v)}  {k}\n" for k,v in data.items()).encode()
    data["SHA256SUMS"]=sums
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w")as z:
        # Preserve the intentionally empty synthetic work directory.
        write(z,"scenarios/D2/work/",b"")
        for k,v in data.items():
            write(z,k,v)
    with zipfile.ZipFile(b)as z:
        require(z.testzip() is None,"CRC")
        for k,v in data.items():
            require(z.read(NAME+k)==v,"ZIP "+k)
    root=Path(dest)
    root.mkdir(exist_ok=True,parents=True)
    value=b.getvalue()
    archive_sum=(digest(value)+"  "+ARCHIVE+"\n").encode()
    for k,v in [("SHA256SUMS",sums),(ARCHIVE,value),(ARCHIVE+".sha256",archive_sum)]:
        path=root/k
        if path.exists():
            require(path.read_bytes()==v,"Choose a new output directory; existing release differs")
        else:
            from study import once
            once(path,v)
    print("Verified payload:",len(files),"files, archive:",len(value),"bytes")
    print(archive_sum.decode().strip())

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--dest",type=Path,default=ROOT)
    make(cli.parse_args().dest)
