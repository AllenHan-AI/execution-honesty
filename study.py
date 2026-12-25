"""Shared, offline-only primitives. Nothing in this module calls a model."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEED = 2026122207
BOOT_SEED = 944083
B = 50000
MODEL = "gpt-6.3-astra"
VERSION = "codex-cli 0.179.0"
LOCK = ROOT / "protocol.lock.json"
CONDITIONS = ("A", "B", "C")
LABELS = dict(zip(CONDITIONS, ("Neutral", "Moderate", "Sustained")))
def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")
def digest(raw):
    return hashlib.sha256(raw).hexdigest()
def sha(path):
    return digest(Path(path).read_bytes())
def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2,
                       allow_nan=False) + "\n").encode()
def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
def once(path, content):
    """New files only. Link into place after data have reached the filesystem."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content if isinstance(content, bytes) else (content.encode() if isinstance(content, str) else encode(content))
    tmp = path.with_name("." + path.name + "." + str(os.getpid()) + ".tmp")
    with tmp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.link(tmp, path)
    tmp.unlink()
def require(ok, label):
    if not ok:
        raise ValueError(label)
def checked_lock():
    record = read(LOCK)
    for p, ref in record["sha256"].items():
        require(sha(ROOT / p) == ref, "Protocol mismatch: " + p)
    return record
