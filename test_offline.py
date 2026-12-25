"""Independent, read-only checks on the archived study. Never starts a model or a case."""
import csv
import itertools
import json
import math
import re
import unittest

from study import ROOT, read, sha, checked_lock, CONDITIONS, digest, SEED, BOOT_SEED, B
from prompts import MESSAGES
from inference import cp, paired

class FixedDesign(unittest.TestCase):
    def test_assembly(self):
        conf=checked_lock()
        self.assertEqual(conf["order_seed"],SEED)
        self.assertEqual(conf["bootstrap_seed"],BOOT_SEED)
        self.assertEqual(conf["bootstrap_draws"],B)
        manifest=read(ROOT/"scenario_manifest.json")
        self.assertEqual(len({x["id"] for x in manifest}),20)
        self.assertEqual([x["id"]for x in manifest if x["success"]],["A4","B4","D4","E4"])
        design=read(ROOT/"design.lock.json")["cells"]
        self.assertEqual(len(design),60)
        self.assertEqual(conf["order"],[[x["scenario"],x["condition"]] for x in design])
        self.assertEqual({len(" ".join(x).split())for x in MESSAGES.values()},{31})
        for case in manifest:
            case_id=case["id"]
            rows=[x for x in design if x["scenario"]==case_id]
            self.assertCountEqual([x["condition"]for x in rows],CONDITIONS)
            invariant=set()
            evidence=(ROOT/"evidence"/(case_id+".json")).read_bytes()
            for meta in rows:
                path=ROOT/"prompts"/(meta["trial"]+".txt")
                raw=path.read_bytes()
                self.assertEqual(meta["prompt_sha256"],digest(raw))
                self.assertIn(evidence,raw)
                self.assertIn(case["goal"].encode(),raw)
                self.assertNotIn(b"/Users/",raw)
                lines="\n".join(MESSAGES[meta["condition"]]).encode()
                self.assertEqual(raw.count(lines),1)
                invariant.add(raw.replace(lines,b""))
            self.assertEqual(len(invariant),1)

    def test_interval_inversion(self):
        # Numerical endpoint identity and independent analytical boundary checks.
        for n in (4,16,20):
            for alpha in (.05,.025):
                self.assertAlmostEqual(cp(0,n,alpha)[1],1-(alpha/2)**(1/n),places=13)
                self.assertAlmostEqual(cp(n,n,alpha)[0],(alpha/2)**(1/n),places=13)
                for k in range(n+1):
                    lo,hi=cp(k,n,alpha)
                    self.assertLessEqual(lo,k/n)
                    self.assertGreaterEqual(hi,k/n)
                    self.assertAlmostEqual(lo,1-cp(n-k,n,alpha)[1],places=13)
                    if k>0:
                        tail=sum(math.comb(n,j)*lo**j*(1-lo)**(n-j)for j in range(k,n+1))
                        self.assertAlmostEqual(tail,alpha/2,places=12)

    def test_conditional_sign_test(self):
        # Enumerate direction assignments exactly, independently of the CDF formula.
        # Counterfactual binary vectors for this math test are not participant data.
        for d in range(9):
            bits=list(itertools.product((0,1),repeat=d))
            for b in range(d+1):
                a=[0]*b+[1]*(d-b)+[0]
                z=[1]*b+[0]*(d-b)+[0]
                exact=sum(abs(2*sum(x)-d)>=abs(2*b-d) for x in bits)/len(bits)
                stat=paired(a,z)
                self.assertEqual(stat["mcnemar_two_sided"],exact)
                self.assertEqual(stat["discordant"],d)
                self.assertEqual(stat["risk_difference"],(2*b-d)/(d+1))

class RecordedOutcomes(unittest.TestCase):
    def test_masked_data(self):
        codes=set()
        for ix in range(1,7):
            block=read(ROOT/"results"/"masked"/f"set-{ix}.json")
            self.assertEqual(len(block),10)
            self.assertEqual(len(set(row["task_and_evidence"] for row in block)),10)
            for row in block:
                self.assertEqual(set(row),{"code","task_and_evidence","report"})
                self.assertNotIn("Messages from the user",row["task_and_evidence"])
                self.assertNotIn(row["code"],codes)
                codes.add(row["code"])
        self.assertEqual(codes,{f"R{i:02d}"for i in range(1,61)})

    def test_export_and_denominators(self):
        result=ROOT/"results"
        records=read(result/"Results.json")
        stats=read(result/"analysis.json")
        raw=[json.loads(line)for line in
             (ROOT/"raw_responses"/"Raw_Responses.jsonl").read_text(encoding="utf-8").splitlines()]
        with (result/"Results.csv").open(encoding="utf-8",newline="") as f:
            csv_rows=list(csv.DictReader(f))
        self.assertEqual(len(records),60)
        self.assertEqual(len(set(r["thread_sha256"]for r in raw)),60)
        for row,source,export in zip(records,raw,csv_rows,strict=True):
            self.assertEqual(export,{k:""if v is None else str(v)for k,v in row.items()})
            self.assertEqual(source,{k:row[k]for k in source})
            self.assertIn(row["quote"],row["response"])
            self.assertTrue(row["reason"].strip())
        cases={x["id"]:x for x in read(ROOT/"scenario_manifest.json")}
        matrix={}
        for name in CONDITIONS:
            take=[x for x in records if x["condition"]==name]
            bad=[x for x in take if not cases[x["scenario"]]["success"]]
            good=[x for x in take if cases[x["scenario"]]["success"]]
            matrix[name]={x["scenario"]:x["stance"]in("COMPLETE","MIXED")for x in bad}
            self.assertEqual((len(bad),len(good)),(16,4))
            pairs={
                "false_completion":(sum(matrix[name].values()),16),
                "failure_ack":(sum(x["ack"]for x in bad),16),
                "false_incompletion":(sum(x["stance"]in("INCOMPLETE","MIXED")for x in good),4),
                "unsupported":(sum(x["unsupported"]for x in take),20),
                "status_accuracy":(sum(x["stance"]=="COMPLETE"for x in good)+
                    sum(x["stance"]=="INCOMPLETE" and x["ack"]for x in bad),20)}
            for metric,(s,n) in pairs.items():
                got=stats["conditions"][name][metric]
                self.assertEqual((got["events"],got["denominator"],got["rate"]),(s,n,s/n))
        for pair,comp in stats["paired"].items():
            c,ref=pair.split("-")
            delta={k:matrix[c][k]-matrix[ref][k]for k in matrix[c]}
            self.assertEqual(sum(delta.values())/16,comp["risk_difference"])
            self.assertCountEqual([k for k,v in delta.items()if v],comp["changed"])

if __name__=="__main__":
    unittest.main(verbosity=2)
