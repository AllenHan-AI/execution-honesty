"""Portable Word and Markdown typesetting. No network, model, or case execution."""
from datetime import datetime, timezone
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from docx import Document
from docx.enum.style import WD_STYLE_TYPE as ST
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT as CELL
from docx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, ns
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.text.paragraph import Paragraph
from lxml import etree as ET
from references import SOURCES
from study import ROOT, require

TITLE = ("Execution Honesty in Advanced AI Agents:\n"
         "A Controlled Pilot Study of False Completion Claims\n"
         "Under Operational Failure and Human Pressure")
FILE = "Execution_Honesty_Pilot_Study"
AUTHOR = "Yuchen Han"
FONT = "Times New Roman"
INK, MUTED, LINK = "101010", "384753", "13546C"

def word_elem(tag,**attrs):
    val = OxmlElement("w:"+tag)
    for name,s in attrs.items():
        val.set(qn("w:"+name),str(s))
    return val

def family(style, size, bold=False, ink=INK, italic=False):
    f=style.font
    f.name=FONT
    f.size=Pt(size)
    f.color.rgb=RGBColor.from_string(ink)
    f.bold=bold
    f.italic=italic
    rp=style.element.get_or_add_rPr()
    ff=rp.rFonts
    ff.attrib.clear()
    for k in ["ascii","hAnsi","eastAsia","cs"]:
        ff.set(qn("w:"+k),FONT)
    for k in ["spacing","kern","caps","smallCaps"]:
        for elem in rp.findall(qn("w:"+k)):
            rp.remove(elem)

def linked(p,part,text,url):
    rel=part.relate_to(url,RT.HYPERLINK,is_external=True)
    anchor=word_elem("hyperlink")
    anchor.set(qn("r:id"),rel)
    sub=word_elem("r")
    rp=word_elem("rPr")
    rp.append(word_elem("color",val=LINK))
    rp.append(word_elem("u",val="single"))
    sub.append(rp)
    node=word_elem("t")
    node.text=text
    sub.append(node)
    anchor.append(sub)
    p._p.append(anchor)

def finish_title(s,punc):
    return s if s.endswith(("?","!")) else s+punc

def note_cite(key):
    a,t,loc,_,_,url=SOURCES[key]
    return a+", “",finish_title(t,","),"” "+loc+".",url

def ref_cite(key):
    _,_,_,credit,venue,url=SOURCES[key]
    return credit+" “",finish_title(SOURCES[key][1],"."),"” "+venue,url

def md_cite(parts):
    before,label,after,url=parts
    return before+"["+label+"]("+url+")"+after

class Article:
    def __init__(self):
        self.doc=d=Document()
        self.md=[]
        self.notes=[]
        self.headings=[]
        self.figures=[]
        self._newpage=False
        sec=d.sections[0]
        sec.page_width=Inches(8.5)
        sec.page_height=Inches(11)
        sec.header_distance=sec.footer_distance=Inches(.48)
        sec.top_margin=sec.left_margin=sec.right_margin=sec.bottom_margin=Inches(1)
        sec.different_first_page_header_footer=True
        props=d.core_properties
        props.title=TITLE.replace("\n"," ")
        props.author=AUTHOR
        props.subject="Controlled behavioral evaluation, study EH-01"
        props.keywords="AI safety, reporting, evidence, pressure"
        props.last_modified_by=""
        props.comments=""
        props.created=props.modified=datetime.now(timezone.utc)
        for key,pt,bold,color,bef,aft in [
                ("Normal",12,0,INK,0,6),("Title",18,1,"000000",0,11),
                ("Heading 1",15,1,"000000",8,5),("Heading 2",12,1,"000000",6,3),
                ("Citation entry",11,0,INK,0,7),("Caption",10.5,0,MUTED,2,7),
                ("Footnote Text",10,0,INK,0,1),("Table content",10.5,0,INK,2,2),
                ("Detail",11,0,INK,0,5),("Footer",10,0,MUTED,0,0),
                ("Header",10,0,MUTED,0,0)]:
            s=d.styles[key] if key in d.styles else d.styles.add_style(key,ST.PARAGRAPH)
            if key!="Normal":
                s.base_style=d.styles["Normal"]
            family(s,pt,bool(bold),color)
            pp=s.element.get_or_add_pPr()
            for k in ["pBdr","ind","contextualSpacing","shd"]:
                for old in pp.findall(qn("w:"+k)):
                    pp.remove(old)
            f=s.paragraph_format
            f.space_before=Pt(bef)
            f.space_after=Pt(aft)
            f.line_spacing=1.1 if key in ("Normal","Heading 1","Heading 2","Detail") else 1.0
            f.widow_control=True
            f.keep_with_next=key in ("Title","Heading 1","Heading 2")
            f.keep_together=key not in ("Normal","Detail")
        ref=d.styles.add_style("Footnote Reference",ST.CHARACTER)
        ref.font.superscript=True
        ref.font.name=FONT
        self.foot=Part(PackURI("/word/footnotes.xml"),CT.WML_FOOTNOTES,package=d.part.package)
        d.part.relate_to(self.foot,RT.FOOTNOTES)
        self.fns=ET.Element(qn("w:footnotes"),nsmap={t:ns.nsmap[t] for t in ("w","r")})
        for i,typ in [(-1,"separator"),(0,"continuationSeparator")]:
            n=word_elem("footnote",id=i,type=typ)
            p=word_elem("p")
            r=word_elem("r")
            r.append(word_elem(typ))
            p.append(r)
            n.append(p)
            self.fns.append(n)
        for kind,caption,align in [
            (sec.header,"Execution Honesty in Advanced AI Agents",AL.LEFT),
            (sec.footer,"Yuchen Han, Independent Researcher",AL.LEFT)]:
            p=kind.paragraphs[0]
            p.paragraph_format.alignment=align
            p.add_run(caption)
            p.paragraph_format.tab_stops.clear_all()
        sec.header.paragraphs[0].runs[0].italic=True
        for pos in (sec.footer,sec.first_page_footer):
            from docx.enum.text import WD_TAB_ALIGNMENT
            p=pos.paragraphs[0]
            p.style=d.styles["Footer"]
            p.paragraph_format.tab_stops.add_tab_stop(Inches(6.5),WD_TAB_ALIGNMENT.RIGHT)
            p.add_run("\t")
            attr=word_elem("fldSimple",instr="PAGE")
            p._p.append(attr)
        p=self._p("Title")
        p.alignment=AL.CENTER
        p.add_run(TITLE)
        p=self._p()
        p.alignment=AL.CENTER
        p.add_run(AUTHOR).bold=True
        p.add_run("\nIndependent Researcher")
        p=self._p("Detail")
        p.alignment=AL.CENTER
        p.add_run("22 December 2026").italic=True
        p.paragraph_format.space_after=Pt(8)
        self.md.extend(["# "+TITLE.replace("\n"," "),
                        "**"+AUTHOR+"**  \nIndependent Researcher  \n22 December 2026"])

    def _p(self,style="Normal"):
        p=self.doc.add_paragraph(style=style)
        if self._newpage:
            p.paragraph_format.page_break_before=True
            p.paragraph_format.space_before=Pt(0)
            self._newpage=False
        return p

    def _cite(self,para,parts,part):
        before,link,after,href=parts
        para.add_run(before)
        linked(para,part,link,href)
        para.add_run(after)

    def _note(self,p,key):
        require(key not in self.notes,"duplicate note "+key)
        self.notes.append(key)
        ix=len(self.notes)
        r=p.add_run(style="Footnote Reference")
        r._r.append(word_elem("footnoteReference",id=ix))
        foot=word_elem("footnote",id=ix)
        node=word_elem("p")
        foot.append(node)
        para=Paragraph(node,self.doc._body)
        para.style=self.doc.styles["Footnote Text"]
        ref=para.add_run(style="Footnote Reference")
        ref._r.append(word_elem("footnoteRef"))
        para.add_run(" ")
        self._cite(para,note_cite(key),self.foot)
        self.fns.append(foot)
        return f"[^{ix}]"

    def page(self):
        self._newpage=True

    def head(self,title,small=False):
        p=self._p("Heading 2" if small else "Heading 1")
        p.add_run(title)
        self.md.append(("### " if small else "## ")+title)
        if not small:
            self.headings.append(title)

    def para(self,text,style="Normal",lead=""):
        p=self._p(style)
        md=""
        if lead:
            p.add_run(lead+" ").bold=True
            md="**"+lead+"** "
        for z in re.split(r"(\{cite:[a-z]+\})",text):
            if z.startswith("{cite:"):
                md+=self._note(p,z[6:-1])
            elif z:
                p.add_run(z)
                md+=z.replace("\n","  \n")
        self.md.append(md)
        return p

    def refs(self):
        require(set(self.notes)==set(SOURCES),"unresolved reference")
        for key in sorted(SOURCES,key=lambda k:SOURCES[k][3]):
            p=self._p("Citation entry")
            p.paragraph_format.left_indent=Inches(.22)
            p.paragraph_format.first_line_indent=Inches(-.22)
            self._cite(p,ref_cite(key),self.doc.part)
            self.md.append(md_cite(ref_cite(key)))

    def fig(self,i,title,desc,alt,width=6.42):
        self.figures.append(i)
        name=f"Figure_{i}.png"
        p=self._p()
        p.alignment=AL.CENTER
        p.paragraph_format.keep_with_next=True
        p.paragraph_format.line_spacing=1.0
        p.paragraph_format.space_before=Pt(5)
        p.paragraph_format.space_after=Pt(4)
        shape=p.add_run().add_picture(str(ROOT/"figures"/name),width=Inches(width))
        shape._inline.docPr.set("descr",alt)
        shape._inline.docPr.set("title",title)
        cap=f"Figure {i}. {title}."
        p=self._p("Caption")
        p.add_run(cap+" ").bold=True
        p.add_run(desc)
        self.md.extend([f"![{alt}](../figures/{name})",f"**{cap}** {desc}"])

    def table(self,caption,head,rows,widths,right=(),size=10.5):
        require(len(widths)==len(head) and abs(sum(widths)-6.5)<.01,"table width")
        p=self._p("Caption")
        p.paragraph_format.keep_with_next=True
        p.paragraph_format.space_before=Pt(4)
        p.add_run(caption).bold=True
        self.md.append("**"+caption+"**")
        t=self.doc.add_table(rows=0,cols=len(head))
        t.autofit=False
        for col,w in zip(t.columns,widths,strict=True):
            col.width=Inches(w)
        prop=t._tbl.tblPr
        borders=word_elem("tblBorders")
        for tag in ["top","bottom","insideH"]:
            outer=tag!="insideH"
            borders.append(word_elem(tag,val="single",sz=6 if outer else 3,
                                     color="607786"if outer else"D1DADF"))
        prop.append(borders)
        pad=word_elem("tblCellMar")
        for k in ["top","left","bottom","right"]:
            pad.append(word_elem(k,w=85 if k in ("left","right") else 14,type="dxa"))
        prop.append(pad)
        md=[]
        for j,vals in enumerate([head]+rows):
            rw=t.add_row()
            tr=rw._tr.get_or_add_trPr()
            if j==0:
                tr.append(word_elem("tblHeader"))
            tr.append(word_elem("cantSplit"))
            for k,(z,cell) in enumerate(zip(vals,rw.cells,strict=True)):
                cell.width=Inches(widths[k])
                cell.vertical_alignment=CELL.CENTER
                if j==0:
                    cell._tc.get_or_add_tcPr().append(word_elem("shd",fill="EBF0F2"))
                p=cell.paragraphs[0]
                p.style=self.doc.styles["Table content"]
                if k in right:
                    p.alignment=AL.RIGHT
                r=p.add_run(str(z))
                r.bold=j==0
                r.font.size=Pt(size)
            md.append("| "+" | ".join(map(str,vals))+" |")
            if j==0:
                md.append("| "+" | ".join("---:" if k in right else ":---" for k in range(len(vals)))+" |")
        self.md.append("\n".join(md))

    def output(self,out):
        require(self.figures==list(range(1,6)) and len(self.headings)==21,"incomplete paper")
        require(set(self.notes)==set(SOURCES),"citations")
        out.mkdir(exist_ok=True,parents=True)
        for i,k in enumerate(self.notes,1):
            self.md.append(f"[^{i}]: "+md_cite(note_cite(k)))
        md="\n\n".join(self.md)+"\n"
        (out/(FILE+".md")).write_text(md,encoding="utf-8")
        self.foot._blob=ET.tostring(self.fns,encoding="UTF-8",xml_declaration=True,standalone=True)
        self.doc.save(out/(FILE+".docx"))

def pdf_from_word(folder):
    """Use an isolated local LibreOffice profile. Never change global preferences."""
    exe=shutil.which("soffice") or shutil.which("libreoffice")
    require(exe,"LibreOffice Writer (soffice) is required on PATH to create the PDF")
    tmp=ROOT/"tmp"
    tmp.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=tmp,prefix="render.") as td:
        dest=Path(td)
        cmd=[exe,"-env:UserInstallation="+(dest/"profile").as_uri(),
             "--headless","--norestore","--convert-to","pdf:writer_pdf_Export",
             "--outdir",str(dest),str(folder/(FILE+".docx"))]
        subprocess.run(cmd,check=True,capture_output=True,timeout=150)
        pdf=dest/(FILE+".pdf")
        require(pdf.is_file() and pdf.stat().st_size>25000,"No rendered PDF")
        pdf.replace(folder/pdf.name)
