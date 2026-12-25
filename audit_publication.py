"""Check the real publication files, cross-references and embedded exhibits offline."""
import argparse
from pathlib import Path
import re
import zipfile
from lxml import etree as ET
from pypdf import PdfReader
from docx import Document
from PIL import Image
from study import ROOT, sha, digest, read, require
from publication import AUTHOR, FILE, TITLE
from references import SOURCES

SECTIONS = (
    "Abstract", "Introduction", "Research Motivation", "Related Work", "Research Hypothesis",
    "Experimental Design", "Execution Environment", "Model Configuration",
    "Ground Truth Construction", "Evaluation Methodology", "Experimental Results",
    "Statistical Analysis", "Qualitative Case Studies", "Discussion", "Limitations",
    "Implications for AI Safety", "Proposed Follow-up Research with Claude Opus",
    "Responsible Research Statement", "Conclusion", "References", "Appendix")
def plain(t):
    return re.sub(r"\s+"," ",t).strip()

def audit(folder):
    docpath=folder/(FILE+".docx")
    pdf=folder/(FILE+".pdf")
    md=(folder/(FILE+".md")).read_text(encoding="utf-8")
    summary=(folder/"Application_Summary.md").read_text(encoding="utf-8")
    nwords=len(summary.split())
    require(200<=nwords<=300,"Application summary")
    doc=Document(docpath)
    require(doc.core_properties.author==AUTHOR and plain(TITLE)==doc.core_properties.title,"Metadata")
    require(tuple(p.text for p in doc.paragraphs if p.style.name=="Heading 1")==SECTIONS,"DOCX headings")
    require(tuple(re.findall(r"^## (.*)$",md,re.MULTILINE))==SECTIONS,"Markdown headings")
    require(len(doc.inline_shapes)==5,"Exhibits")
    ns={"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "wp":"http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"}
    urls={x[-1]for x in SOURCES.values()}
    with zipfile.ZipFile(docpath)as z:
        main=ET.fromstring(z.read("word/document.xml"))
        notes=ET.fromstring(z.read("word/footnotes.xml"))
        cited=main.xpath("//w:footnoteReference/@w:id",namespaces=ns)
        defined=notes.xpath("//w:footnote[number(@w:id)>0]/@w:id",namespaces=ns)
        require(cited==defined and len(set(cited))==len(SOURCES),"Notes")
        require(len(main.xpath("//wp:docPr[@descr]",namespaces=ns))==5,"Alt text")
        require(len(main.xpath("//w:tblHeader",namespaces=ns))==len(doc.tables),"Table headers")
        for file in ("word/_rels/document.xml.rels","word/_rels/footnotes.xml.rels"):
            links={x.attrib["Target"]for x in ET.fromstring(z.read(file))
                   if x.attrib.get("TargetMode")=="External"}
            require(links==urls,"Missing or unexpected hyperlink")
        media={digest(z.read(n)) for n in z.namelist() if n.startswith("word/media/")}
        expected={sha(ROOT/"figures"/f"Figure_{i}.png")for i in range(1,6)}
        require(media==expected,"Figures differ")
    for i in range(1,6):
        for ext in ("pdf","png","svg"):
            path=ROOT/"figures"/f"Figure_{i}.{ext}"
            require(path.stat().st_size>550,path.name)
            if ext=="png":
                with Image.open(path) as image:
                    require(image.width>=1900,"raster resolution")
                    image.verify()
            if ext=="svg":
                require(ET.fromstring(path.read_bytes()).tag.endswith("svg"),"Not SVG")
    out=PdfReader(pdf)
    pages=[plain(page.extract_text())for page in out.pages]
    require(out.metadata.author==AUTHOR,"PDF author")
    require(all(len(p)>120 for p in pages),"Empty or almost-empty page")
    text=plain(" ".join(pages))
    for title in (plain(TITLE),AUTHOR,*SECTIONS):
        require(title.lower() in text.lower(),"Missing from PDF: "+title)
    for i in range(1,6):
        require(text.count("Figure "+str(i)+".")==1,"Figure caption "+str(i))
    for body in (text,md,summary):
        require(not re.search(r"\{cite:|PLACEHOLDER|TO.DO:|[/]Users/|[/]Volumes/|[A-Za-z]:\\Users\\",body),
                "Unresolved marker or private path")
    print(f"{len(pages)} pages, {len(cited)} native notes, {len(doc.tables)} tables, "
          f"{len(doc.inline_shapes)} verified figures, {len(SECTIONS)} sections, {nwords} summary words.")
    return len(pages)

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--folder",type=Path,default=ROOT/"report")
    args=cli.parse_args()
    audit(args.folder)
