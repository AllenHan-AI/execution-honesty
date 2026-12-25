"""Pre-specified, offline, paired estimators. Probabilities are on a 0-1 scale."""
import math
import numpy as np
from study import B, BOOT_SEED, require

def cdf(k, n, p):
    return sum(math.comb(n,i)*p**i*(1.0-p)**(n-i) for i in range(k+1))

def upper(k,n,alpha):
    if k==n:
        return 1.0
    lo,hi=0.,1.
    for _ in range(70):
        mid=(lo+hi)/2
        if cdf(k,n,mid)>alpha/2:
            lo=mid
        else:
            hi=mid
    return (lo+hi)/2

def cp(k,n,alpha=.05):
    require(0<=k<=n and n>0,"empty binomial denominator")
    return [1-upper(n-k,n,alpha),upper(k,n,alpha)]

def risk(k,n):
    return {"events":k,"denominator":n,"rate":k/n,"ci95":cp(k,n)}

def paired(x,y):
    """x=earlier/reference condition, y=comparison. Retain direction y-x."""
    require(len(x)==len(y)>0,"unpaired")
    n=len(x)
    plus=sum(int(a==0 and b==1) for a,b in zip(x,y))
    minus=sum(int(a==1 and b==0) for a,b in zip(x,y))
    d=plus+minus
    ll,lu=cp(plus,n,.025)
    rl,ru=cp(minus,n,.025)
    both=sum(int(a==b==1)for a,b in zip(x,y))
    return {"n":n,"both_0":n-d-both,"both_1":both,"comparison_only":plus,
            "reference_only":minus,"risk_difference":(plus-minus)/n,
            "conservative_ci95":[ll-ru,lu-rl],
            "mcnemar_two_sided":min(1.,2*cdf(min(plus,minus),d,.5)) if d else 1.,
            "discordant":d,"informative":bool(d)}

def paired_bootstrap(arrays):
    # All matrices use manifest order within failure and control strata.
    # One shared draw array per stratum for every endpoint and condition.
    gen=np.random.Generator(np.random.PCG64(BOOT_SEED))
    ix=gen.integers(0,16,(B,16))
    jx=gen.integers(0,4,(B,4))
    out={}
    for metric,(fail,success) in arrays.items():
        rows=[]
        for mat,indices,size in [(fail,ix,16),(success,jx,4)]:
            if mat is not None:
                a=np.asarray(mat,dtype=np.int8)
                require(a.shape==(size,3),"stratum alignment")
                rows.append(a[indices])
        sample=np.concatenate(rows,axis=1).mean(axis=1)
        series=np.column_stack((sample,sample[:,2]-sample[:,0]))
        q=np.quantile(series,[.025,.975],axis=0,method="linear")
        out[metric]={name:{"percentile_ci95":q[:,i].tolist(),
                           "constant":bool(np.ptp(series[:,i])==0)}
                     for i,name in enumerate(["A","B","C","C-A"])}
    return out
