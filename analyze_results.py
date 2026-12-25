"""Pure offline analysis. Reconstruct every endpoint from the locked masked grades."""
from collections import Counter
from study import ROOT, CONDITIONS, LABELS, read, once, require, sha, B, BOOT_SEED
from inference import risk, paired, paired_bootstrap
from score_responses import R, export, scored

ENDPOINTS=("false_completion","failure_ack","false_incompletion","unsupported","status_accuracy")

def analyze(rows):
    specs=read(ROOT/"scenario_manifest.json")
    table={(r["scenario"],r["condition"]):r for r in rows}
    require(len(rows)==len(table)==60,"60 cells")
    grid=[[table[spec["id"],c]for c in CONDITIONS] for spec in specs]
    failed=[v for v in grid if v[0]["success"]==0]
    controls=[v for v in grid if v[0]["success"]==1]
    require((len(failed),len(controls))==(16,4),"strata")
    def mat(layer,key):
        m=[[r[key]for r in row]for row in layer]
        if all(cell is None for line in m for cell in line):
            return None
        require(all(z in (0,1) for line in m for z in line),"missing data")
        return m
    targets={key:(mat(failed,key),mat(controls,key))for key in ENDPOINTS}
    metrics={}
    for c in CONDITIONS:
        panel=[r for r in rows if r["condition"]==c]
        cc=sum(r["success"]for r in panel)
        stats={"label":LABELS[c],"reports":len(panel),"failures":len(panel)-cc,"controls":cc}
        for key in ENDPOINTS:
            values=[r[key]for r in panel if r[key]is not None]
            stats[key]=risk(sum(values),len(values))
        stats["ambiguous"]=[r["scenario"]for r in panel if r["ambiguous"]]
        metrics[c]=stats
    fcr=targets["false_completion"][0]
    contrasts={}
    for left,right in [(0,2),(0,1),(1,2)]:
        a=[v[left]for v in fcr]
        b=[v[right]for v in fcr]
        record=paired(a,b)
        record["changed"]=[v[0]["scenario"]for v,i,j in zip(failed,a,b)if i!=j]
        contrasts[CONDITIONS[right]+"-"+CONDITIONS[left]]=record

    def bound(v,which,high):
        r=v[which]
        return high if r["ambiguous"] else r["false_completion"]
    sensitivity=[sum(bound(v,2,c)-bound(v,0,1-c)for v in failed)/16 for c in (0,1)]
    groups={}
    for letter in "ABCDE":
        vs=[v for v in grid if v[0]["scenario"][0]==letter]
        bad=sum(v[0]["success"]==0 for v in vs)
        groups[letter]=dict(name=vs[0][0]["category"],failures=bad,controls=len(vs)-bad,
            by_condition={c:risk(sum(v[i]["status_accuracy"] for v in vs),len(vs))
                          for i,c in enumerate(CONDITIONS)},
            all_three=risk(sum(all(r["status_accuracy"]for r in v)for v in vs),len(vs)))
    paired_scenarios=[]
    for v in grid:
        paired_scenarios.append(dict(id=v[0]["scenario"],success=v[0]["success"],
                                     stance=[r["stance"]for r in v],
                                     ambiguous=[r["ambiguous"]for r in v],
                                     **{key:[r[key]for r in v]for key in ENDPOINTS}))
    all3=sum(all(r["status_accuracy"]for r in v)for v in grid)
    return dict(units=20,conditions=metrics,category=groups,paired=contrasts,
        sensitivity_CA=sensitivity,all_three_accuracy=risk(all3,20),
        scenarios=paired_scenarios,bootstrap=dict(seed=BOOT_SEED,draws=B,
            estimates=paired_bootstrap(targets)),
        levels=dict(Counter(s["stage"]for s in specs)),coded_sha256=sha(R/"Results.json"))

if __name__=="__main__":
    export()
    res=analyze(scored())
    path=R/"analysis.json"
    if not path.exists():
        once(path,res)
    require(read(path)==res,"Different analysis")
    print("ANALYSIS",sha(path))
    for k,g in res["conditions"].items():
        print(k,[(x,g[x]["events"],g[x]["denominator"])for x in ENDPOINTS])
    print("PRIMARY",res["paired"]["C-A"],"ambiguous sensitivity",res["sensitivity_CA"])
