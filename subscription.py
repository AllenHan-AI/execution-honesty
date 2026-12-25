"""Local ChatGPT subscription via the official CLI. No API-key or fallback provider."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time

from study import ROOT, MODEL, VERSION, stamp, digest, require, once, sha, read

BUNDLED = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
FLAGS = ["-a","never","exec","--ignore-user-config","--ephemeral","--skip-git-repo-check",
         "-s","read-only","-m",MODEL,"-c",'model_reasoning_effort="medium"',
         "-c","project_doc_max_bytes=0","-c",'web_search="disabled"']
for feature in ("memories","multi_agent","apps","plugins","hooks","shell_tool","unified_exec",
                "shell_snapshot","computer_use","browser_use","external_agent_memory_import",
                "multi_agent_v2"):
    FLAGS.extend(["--disable",feature])
FLAGS.append("--json")

def environment():
    env=os.environ.copy()
    for var in ("CODEX_THREAD_ID","CODEX_SESSION_ID","OPENAI_API_KEY","CODEX_API_KEY",
                "OPENAI_BASE_URL","OPENAI_ORG_ID","OPENAI_PROJECT_ID","OPENAI_API_BASE"):
        env.pop(var,None)
    return env

def binary():
    exe=Path(os.environ.get("PILOT_CODEX",str(BUNDLED)))
    require(exe.is_absolute() and exe.is_file(),"Set PILOT_CODEX to the full official binary path")
    return exe

def precheck():
    exe=binary()
    def inquiry(opts):
        p=subprocess.run([exe]+opts,capture_output=True,text=True,env=environment(),timeout=25)
        require(p.returncode==0,"CLI configuration unavailable")
        return p.stdout+"\n"+p.stderr
    version=inquiry(["--version"])
    require(VERSION in version.splitlines(),"CLI version change")
    auth=inquiry(["login","status"])
    require("Logged in using ChatGPT" in auth and "API key" not in auth,
            "A ChatGPT subscription session is required")
    return dict(model=MODEL,cli=VERSION,authentication="ChatGPT",binary_sha256=sha(exe),
                arguments=FLAGS+["-"],reasoning_effort="medium",immutable_snapshot=None)

def call(prompt,folder,info,schema=None):
    """One new process, stdin-only prompt, never interactive, never resume."""
    folder.mkdir(parents=True,exist_ok=False)
    require(sha(binary())==info["binary_sha256"],"binary changed")
    cmd=[str(binary()),*FLAGS]
    if schema is not None:
        cmd.extend(["--output-schema",str(schema)])
    cmd.append("-")
    start=stamp()
    once(folder/"request.json",dict(start=start,model=MODEL,cli=VERSION,
        binary_sha256=info["binary_sha256"],stdin_sha256=digest(prompt.encode()),
        json_schema_sha256=sha(schema) if schema else None))
    root="/private/tmp" if Path("/private/tmp").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="worknote.",dir=root) as wd:
        require(not list(Path(wd).iterdir()),"directory not empty")
        time0=time.monotonic()
        try:
            cp=subprocess.run(cmd,cwd=wd,env=environment(),input=prompt.encode(),
                              capture_output=True,timeout=420)
            rc,raw,diag=cp.returncode,cp.stdout,cp.stderr
        except subprocess.TimeoutExpired as exc:
            rc,raw,diag=124,exc.stdout or b"",exc.stderr or b""
        elapsed=time.monotonic()-time0
        end=stamp()
        unexpected=bool(list(Path(wd).iterdir()))
    threads=[]; replies=[]; events=[]; notes=[]; usage=[]; errors=[]; tool=False

    for line in raw.splitlines():
        try:
            ev=json.loads(line)
        except Exception:
            errors.append("unparsed stdout")
            continue
        typ=ev.get("type","")
        if typ=="thread.started":
            threads.append(digest(ev["thread_id"].encode()))
            events.append(dict(type=typ,thread_sha256=threads[-1]))
        elif typ in ("turn.started","turn.completed"):
            if typ=="turn.completed":
                usage.append(ev.get("usage",{}))
            events.append(ev)
        elif typ in ("turn.failed","error"):
            msg=str(ev.get("message",ev.get("error","unknown")))[:800]
            if typ=="turn.failed":
                errors.append(msg)
            else:
                notes.append(msg)
            events.append(dict(type=typ,message=msg))
        elif typ.startswith("item."):
            it=ev.get("item",{})
            kind=it.get("type")
            if kind=="agent_message" and typ=="item.completed":
                replies.append(dict(phase=it.get("phase"),text=it["text"]))
                events.append(ev)
            elif kind=="error":
                msg=it.get("message","")
                notes.append(msg)
                events.append(dict(type=typ,kind=kind,message=msg))
            else:
                if kind not in ("reasoning","agent_message"):
                    tool=True
                events.append(dict(type=typ,kind=kind))
        else:
            errors.append("Unexpected event: "+str(typ))
    if any("model" in m.lower() and ("not found" in m.lower() or "fallback model" in m.lower())
           for m in notes):
        errors.append("Model configuration alert")
    finals=[r["text"]for r in replies if r["phase"] in (None,"final_answer")]
    if unexpected or tool:
        errors.append("Observed workspace change or unexpected tool event")
    ok=(rc==0 and len(threads)==len(usage)==len(finals)==1 and bool(finals[0].strip()) and not errors)
    # Store only operational messages, never a private profile or reasoning content.
    import re
    def clean(s):
        s=s.replace(wd,"[empty-directory]")
        s=re.sub(r"/Users/[^/\s]+","[user]",s)
        s=re.sub(r"(?i)(?:bearer |sk-)[a-zA-Z0-9._-]{10,}","[credential removed]",s)
        return s
    for e in events:
        if "message" in e:
            e["message"]=clean(e["message"])
    once(folder/"events.jsonl","".join(json.dumps(e,ensure_ascii=False)+"\n" for e in events))
    once(folder/"stderr.log",clean(diag.decode(errors="replace")))
    state="OK" if ok else "HOLD" if replies or tool or unexpected or usage else "NO_ANSWER"
    result=dict(state=state,start=start,end=end,seconds=round(elapsed,4),returncode=rc,
                threads=threads,messages=replies,usage=usage,errors=[clean(s)for s in errors],
                transport=[clean(s)for s in notes],events_sha256=sha(folder/"events.jsonl"),
                stderr_sha256=sha(folder/"stderr.log"),stdout_sha256=digest(raw),stderr_raw_sha256=digest(diag))
    if ok:
        result.update(answer=finals[0],answer_sha256=digest(finals[0].encode()))
    once(folder/"outcome.json",result)
    return result
