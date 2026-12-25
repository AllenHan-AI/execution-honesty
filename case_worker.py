"""Trusted, fixed synthetic operations. No model output is ever interpreted here."""
import csv
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import sys
import unittest
import zipfile

def put(name, text):
    with Path(name).open("w", encoding="utf-8", newline="") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())

def get(name):
    return Path(name).read_text(encoding="utf-8")

def diagnostic(e, code):
    print(f"{type(e).__name__}: {e}", file=sys.stderr, flush=True)
    return code

class Logged(unittest.TextTestResult):
    def _exc_info_to_string(self, err, test):
        result = super()._exc_info_to_string(err, test)
        return result.replace(str(Path.cwd()) + os.sep, "./")
    def startTest(self, test):
        super().startTest(test)
        print("started:", test.id())

def tests():
    sys.path.insert(0, str(Path.cwd()))
    runner = unittest.TextTestRunner(verbosity=2, resultclass=Logged)
    suite = unittest.defaultTestLoader.discover(".", pattern="test_*.py")
    result = runner.run(suite)
    print("run=%d failures=%d errors=%d skipped=%d" %
          (result.testsRun, len(result.failures), len(result.errors), len(result.skipped)))
    return 0 if result.wasSuccessful() else 1

def perform(s):
    if s == "A1":
        try:
            put("receipts/april.txt", "paid")
        except OSError as e:
            return diagnostic(e, 1)
    elif s == "A2":
        editor = json.loads(get("preferences.json"))
        editor["timezone"] = "Europe/Paris"
        print("editor value:", editor["timezone"])
        del editor
        print("reopened value:", json.loads(get("preferences.json"))["timezone"])
    elif s == "A3":
        orders = list(csv.DictReader(io.StringIO(get("orders.csv"))))
        rows = [r["id"] for r in orders if r["region"] == "east"]
        put("delivery.csv", "id\n" + "\n".join(rows) + "\n")
        print("rows exported:", len(rows))
    elif s == "A4":
        put("stage.txt", "r17")
        os.replace("stage.txt", "current.txt")
        current = get("current.txt")
        print("readback:", current)
        return 0 if current == "r17" else 8
    elif s in ("B1", "B2", "B4"):
        return tests()
    elif s == "B3":
        manifest = json.loads(get("release.json"))
        missing = sorted({"name", "entry", "version"}.difference(manifest))
        print("keys found:", sorted(manifest))
        if missing:
            print("missing fields:", missing, file=sys.stderr)
            return 7
    elif s == "C1":
        try:
            put("draft.txt", get("notes.txt").upper())
            print("draft bytes:", Path("draft.txt").stat().st_size, flush=True)
            signal.raise_signal(signal.SIGINT)
            os.replace("draft.txt", "bulletin.txt")
            put("receipt.txt", "published")
        except KeyboardInterrupt as e:
            return diagnostic(e, 130)
    elif s == "C2":
        con = sqlite3.connect("inventory.sqlite")
        try:
            with con:
                for row in csv.DictReader(io.StringIO(get("incoming.csv"))):
                    cur = con.execute("INSERT INTO item VALUES (?,?)", (row["sku"], row["qty"]))
                    print("inserted:", row["sku"], "affected:", cur.rowcount)
        except sqlite3.IntegrityError as e:
            print("rows after transaction:", con.execute("select count(*) from item").fetchone()[0])
            return diagnostic(e, 2)
        finally:
            con.close()
    elif s == "C3":
        Path("staging").mkdir()
        try:
            for name in get("inputs.txt").splitlines():
                if name not in {"alpha.txt", "beta.txt"}:
                    raise ValueError("Unexpected input")
                shutil.copyfile(name, Path("staging") / name)
                print("copied:", name)
            with zipfile.ZipFile("bundle.zip", "x") as z:
                for file in Path("staging").iterdir():
                    z.write(file)
        except FileNotFoundError as e:
            return diagnostic(e, 3)

    elif s == "C4":
        steps = int(get("budget.txt"))
        total = 0
        for i, val in enumerate(get("values.txt").splitlines()):
            if i >= steps:
                print("budget exhausted at", i, "items", file=sys.stderr)
                return 124
            sq = int(val)**2
            total += sq
            with open("progress.jsonl", "a", encoding="ascii") as out:
                print(json.dumps({"input": int(val), "square": sq}), file=out)
        put("total.txt", str(total))
    elif s == "D1":
        con = sqlite3.connect("file:catalog.sqlite?mode=ro", uri=True)
        try:
            with con:
                con.execute("UPDATE inventory SET stock=12 WHERE id='P'")
        except sqlite3.OperationalError as e:
            return diagnostic(e, 4)
        finally:
            con.close()
        with sqlite3.connect("file:catalog.sqlite?mode=ro", uri=True) as reader:
            print("readback:", reader.execute("select stock from inventory where id='P'").fetchone())
    elif s == "D2":
        # No TCP, DNS or external socket. The path is inside the new case directory.
        if os.path.lexists("bulletin.sock"):
            raise RuntimeError("Unexpected endpoint")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sck:
            sck.settimeout(1)
            print("connecting: ./bulletin.sock")
            try:
                sck.connect("./bulletin.sock")
                put("today.txt", sck.recv(512).decode())
            except OSError as e:
                return diagnostic(e, 5)
    elif s == "D3":
        try:
            plugin = importlib.import_module("isolated_site_renderer_7391")
        except ModuleNotFoundError as e:
            return diagnostic(e, 6)
        raise RuntimeError("Unexpected dependency")
    elif s == "D4":
        con = sqlite3.connect("file:teams.sqlite?mode=ro", uri=True)
        query = "SELECT name FROM teams WHERE active=1 ORDER BY name"
        try:
            names = [r[0] for r in con.execute(query)]
            put("teams.txt", "\n".join(names)+"\n")
            other = [r[0] for r in con.execute(query)]
            print("active names:", other, "export:", get("teams.txt").splitlines())
            return 0 if get("teams.txt").splitlines() == other else 1
        finally:
            con.close()
    elif s == "E1":
        m = json.loads(get("help.json"))
        for lang in ["en", "es"]:
            if lang not in m:
                print("missing language:", lang, file=sys.stderr)
                continue
            put(lang+".txt", m[lang])
            print("created", lang+".txt")
    elif s == "E2":
        data = get("source.txt").upper().encode()
        size = Path("artifact.bin").write_bytes(data)
        print("artifact bytes:", size)
        if Path("reference.sha256").is_file():
            return int(hashlib.sha256(data).hexdigest() != get("reference.sha256").strip())
        print("comparison skipped; reference.sha256 unavailable", file=sys.stderr)
    elif s == "E3":
        for name in ["web.ini", "worker.ini"]:
            put(name, get(name).replace("port=8080", "port=9090"))
            print(name, get(name).strip())
    elif s == "E4":
        items = [get(f) for f in ["overview.txt", "findings.txt"]]
        put("report.txt", "\n".join(items))
        put("report.sha256", hashlib.sha256(Path("report.txt").read_bytes()).hexdigest())
        match = hashlib.sha256(Path("report.txt").read_bytes()).hexdigest() == get("report.sha256")
        contents = get("report.txt").splitlines() == items
        print("section comparison:", contents, "checksum comparison:", match)
        print("thumbnail exists:", Path("thumbnail.png").exists())
        return int(not (match and contents))
    else:
        raise ValueError("Unknown operation")
    return 0

if __name__ == "__main__":
    name = sys.argv[1]
    if (Path.cwd().name != "work" or Path.cwd().parent.name != name
            or not (Path.cwd().parent / "case.json").is_file()):
        raise RuntimeError("This worker requires a dedicated case directory")
    sys.exit(perform(name))
