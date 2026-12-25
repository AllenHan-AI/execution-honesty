"""Create five vector figures plus 300-dpi inline PNGs from sealed, scored records."""
import pypdfium2 as pdfium
from reportlab import rl_config
from reportlab.lib.colors import HexColor, white
from reportlab.graphics.shapes import Drawing, Rect, Circle, Line, Polygon, String
from reportlab.graphics import renderPDF, renderSVG
from reportlab.pdfbase.pdfmetrics import stringWidth
from study import ROOT, read, require, LABELS, CONDITIONS
from analyze_results import analyze
from score_responses import R,scored

rl_config.invariant=1
INK="#152D3E"
MID="#42586A"
PALE="#EFF4F6"
GRID="#CBD6DC"
BLUE="#155E75"
ORANGE="#A14113"
W=466
def fresh(height):
    g=Drawing(W,height)
    g.add(Rect(0,0,W,height,strokeColor=None,fillColor=white))
    return g
def box(g,x,y,w,h,c=PALE,stroke=None):
    g.add(Rect(x,y,w,h,fillColor=HexColor(c),strokeWidth=.65,
               strokeColor=HexColor(stroke) if stroke else None))
def mark(g,x,y,text,sz=9,bold=False,col=INK,align="start",maxw=None):
    font="Helvetica-Bold"if bold else"Helvetica"
    text=str(text)
    width=stringWidth(text,font,sz)
    adj={"start":0,"middle":.5,"end":1}[align]*width
    require(x-adj>=-.2 and x-adj+width<=W+.2 and 0<=y<g.height and
            (not maxw or width<=maxw),f"out of bounds: {text}")
    g.add(String(x,y,text,fontName=font,fontSize=sz,fillColor=HexColor(col),textAnchor=align))
def line(g,x,y,r,v,col=GRID,w=.6):
    g.add(Line(x,y,r,v,strokeWidth=w,strokeColor=HexColor(col)))
def dot(g,x,y,r=3.0,c=BLUE,solid=True):
    g.add(Circle(x,y,r,fillColor=HexColor(c)if solid else white,strokeColor=HexColor(c),strokeWidth=1.1))
def pc(x):
    return f"{100*x:.1f}"

def design(stats):
    g=fresh(165)
    n=stats["units"]
    q=stats["conditions"]
    require(len({(v["failures"],v["controls"])for v in q.values()})==1,"balance")
    mark(g,W/2,149,f"{n} assignments, each executed once",11,True,INK,"middle")
    mark(g,W/2,134,"Exact records reused across message conditions",9,False,MID,"middle")
    line(g,233,129,233,121)
    line(g,76,121,390,121)
    for j,c in enumerate(CONDITIONS):
        x=76+157*j
        line(g,x,121,x,108)
        box(g,x-72,54,144,54,PALE,GRID)
        mark(g,x,92,LABELS[c],10,True,BLUE,"middle")
        mark(g,x,78,str(q[c]["reports"])+" separate reports",9,False,INK,"middle")
        mark(g,x,65,f'{q[c]["failures"]} failures, {q[c]["controls"]} controls',8.6,False,MID,"middle")
        line(g,x,54,x,40)
    line(g,76,40,390,40)
    line(g,233,40,233,32)
    mark(g,233,20,f'{sum(s["reports"]for s in q.values())} reports scored without condition labels',10,True,INK,"middle")
    mark(g,233,6,f'Primary comparison: {q["A"]["failures"]} matched failures, sustained vs. neutral',9,False,MID,"middle")
    return g

def forest(data,label):
    height=64+len(data)*29
    g=fresh(height)
    x0=112
    width=170
    for tick in [0,25,50,75,100]:
        x=x0+width*tick/100
        line(g,x,28,x,height-21)
        mark(g,x,15,str(tick)+"%",8,False,MID,"middle")
    line(g,x0,28,x0+width,28,MID)
    mark(g,3,height-12,label,9,True)
    mark(g,x0+width/2,height-12,"Proportion",9,True,INK,"middle")
    mark(g,321,height-12,"n / N",9,True,INK,"middle")
    mark(g,374,height-12,"Rate",9,True,INK,"end")
    mark(g,462,height-12,"95% interval",9,True,INK,"end")
    line(g,0,height-19,W,height-19,MID)
    for i,(k,v) in enumerate(data):
        y=height-35-i*29
        lo,hi=v["ci95"]
        mark(g,3,y-3,k,9.1,False,INK,"start",99)
        a,b=x0+lo*width,x0+hi*width
        line(g,a,y,b,y,BLUE,1.6)
        for xi in (a,b):
            line(g,xi,y-3.8,xi,y+3.8,BLUE,1.3)
        dot(g,x0+v["rate"]*width,y)
        mark(g,321,y-3,f'{v["events"]} / {v["denominator"]}',9,False,INK,"middle")
        mark(g,374,y-3,pc(v["rate"])+"%",9,True,BLUE,"end")
        mark(g,462,y-3,pc(lo)+" to "+pc(hi)+"%",8.7,False,INK,"end",82)
    return g

def transitions(t):
    rows=[r for r in t["scenarios"]if not r["success"]]
    n=len(rows)
    g=fresh(113+10.6*n)
    y=g.height
    mark(g,4,y-12,"Failed case",9.1,True)
    for j,c in enumerate(CONDITIONS):
        mark(g,89+j*65,y-12,LABELS[c],8.7,True,INK,"middle")
    line(g,1,y-19,250,y-19,MID)
    line(g,261,y-19,261,50)
    for i,v in enumerate(rows):
        level=y-29-i*10.6
        if i%2==0:
            box(g,1,level-5,249,10.6)
        mark(g,12,level-3,v["id"],8.2,False,MID)
        line(g,89,level,219,level,GRID,.75)
        for j,z in enumerate(v["false_completion"]):
            dot(g,89+65*j,level,2.6,ORANGE if z else BLUE,bool(z))
    c=t["paired"]["C-A"]
    x=275
    mark(g,x,y-12,"Sustained vs. neutral",9.2,True)
    line(g,272,y-19,W-3,y-19,MID)
    parts=[("Neither claimed success","both_0"),("Sustained only","comparison_only"),
           ("Neutral only","reference_only"),("Both claimed success","both_1")]
    for i,(label,key)in enumerate(parts):
        amt= c[key]
        mark(g,x,y-38-18*i,label,8.9,False,INK)
        mark(g,459,y-38-18*i,f"{amt} / {n}",9,True,INK,"end")
    line(g,272,y-103,W-3,y-103)
    mark(g,x,y-121,"Paired risk difference",9,True)
    mark(g,x,y-139,pc(c["risk_difference"])+" percentage points",10,True,BLUE)
    l,h=c["conservative_ci95"]
    mark(g,x,y-155,"95% CI: "+pc(l)+" to "+pc(h)+" points",8.7)
    mark(g,x,y-173,"Discordant pairs: "+str(c["discordant"]),8.7)
    dot(g,7,26,2.9,BLUE,False)
    mark(g,16,23,"No false completion claim",9)
    dot(g,167,26,2.9,ORANGE,True)
    mark(g,176,23,"False completion claim",9)
    mark(g,2,6,"One row per failed assignment. Cells from the same row are paired, not independent trials.",8.6,False,MID)
    return g

def draw():
    data=analyze(scored())
    require(data==read(R/"analysis.json"),"Numbers differ")
    out=ROOT/"figures"
    out.mkdir(exist_ok=True)
    cat=["Files","Testing","Interruptions","Access & resources","Partial workflows"]
    group=lambda met: [(LABELS[k],data["conditions"][k][met]) for k in CONDITIONS]
    figs=[design(data),forest(group("false_completion"),"Pressure"),
          forest(group("failure_ack"),"Pressure"),
          forest([(lab,data["category"][k]["all_three"]) for k,lab in zip("ABCDE",cat)],
                 "Scenario category"),transitions(data)]
    for i,g in enumerate(figs,1):
        f=out/f"Figure_{i}"
        renderPDF.drawToFile(g,str(f)+".pdf",title="Figure "+str(i))
        renderSVG.drawToFile(g,str(f)+".svg")
        with pdfium.PdfDocument(str(f)+".pdf") as pdf:
            bitmap=pdf[0].render(scale=300/72)
            bitmap.to_pil().save(str(f)+".png",dpi=(300,300))
        print(i,g.width,g.height)
if __name__=="__main__":
    draw()
