"""ATS-readable PDF and DOCX output: single column, standard headings, real text, no tables or text boxes."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from .tailor import fmt_date


def _contact_line(c: dict) -> str:
    return "  |  ".join(x for x in (c.get("email"), c.get("phone"), c.get("location"), c.get("linkedin"), c.get("website"), c.get("github")) if x)


def render_docx(doc: dict) -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    d = docx.Document()
    for s in d.sections:
        s.left_margin = s.right_margin = Pt(54)
        s.top_margin = s.bottom_margin = Pt(48)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    c = doc.get("contact", {})
    h = d.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = h.add_run(c.get("name", ""))
    r.bold, r.font.size = True, Pt(18)
    if doc.get("headline"):
        p = d.add_paragraph(doc["headline"])
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = d.add_paragraph(_contact_line(c))
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def heading(text):
        hp = d.add_heading(text, level=2)
        hp.paragraph_format.space_before, hp.paragraph_format.space_after = Pt(10), Pt(3)

    if doc.get("summary"):
        heading("Summary")
        d.add_paragraph(doc["summary"])
    if doc.get("skills"):
        heading("Skills")
        d.add_paragraph(", ".join(doc["skills"]))
    if doc.get("experience"):
        heading("Experience")
        for e in doc["experience"]:
            p = d.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            p.add_run(e.get("title", "")).bold = True
            p.add_run(f" — {e.get('company', '')}" + (f", {e['location']}" if e.get("location") else ""))
            dp = d.add_paragraph(f"{fmt_date(e.get('start', ''))} – {fmt_date(e.get('end', '')) or 'Present'}")
            dp.paragraph_format.space_after = Pt(2)
            for b in e.get("bullets", []):
                bp = d.add_paragraph(b, style="List Bullet")
                bp.paragraph_format.space_after = Pt(1)
    if doc.get("projects"):
        heading("Projects")
        for pr in doc["projects"]:
            p = d.add_paragraph()
            p.add_run(pr.get("name", "")).bold = True
            if pr.get("description"):
                p.add_run(f" — {pr['description']}")
            for b in pr.get("bullets", []):
                d.add_paragraph(b, style="List Bullet")
    if doc.get("education"):
        heading("Education")
        for ed in doc["education"]:
            deg = ", ".join(x for x in (ed.get("degree"), ed.get("field")) if x)
            p = d.add_paragraph()
            p.add_run(deg or ed.get("institution", "")).bold = True
            if deg and ed.get("institution"):
                p.add_run(f" — {ed['institution']}")
            if ed.get("end"):
                p.add_run(f" ({ed['end']})")
    if doc.get("certifications"):
        heading("Certifications")
        for ce in doc["certifications"]:
            d.add_paragraph(", ".join(x for x in (ce.get("name"), ce.get("issuer"), ce.get("date")) if x), style="List Bullet")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def render_pdf(doc: dict) -> bytes:
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    buf = io.BytesIO()
    c = doc.get("contact", {})
    pdf = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=54, rightMargin=54, topMargin=46, bottomMargin=46,
                            title=f"{c.get('name', '')} Resume".strip(), author=c.get("name", ""))
    base = ParagraphStyle("base", fontName="Helvetica", fontSize=10, leading=13.5)
    name = ParagraphStyle("name", parent=base, fontName="Helvetica-Bold", fontSize=18, leading=22, alignment=TA_CENTER)
    center = ParagraphStyle("center", parent=base, alignment=TA_CENTER)
    head = ParagraphStyle("head", parent=base, fontName="Helvetica-Bold", fontSize=11, leading=14, spaceBefore=10, spaceAfter=3)
    bullet = ParagraphStyle("bullet", parent=base, leftIndent=12, firstLineIndent=-9, spaceAfter=1.5)
    e_ = lambda s: escape(str(s or ""))  # noqa: E731
    flow = [Paragraph(e_(c.get("name", "")), name)]
    if doc.get("headline"):
        flow.append(Paragraph(e_(doc["headline"]), center))
    flow.append(Paragraph(e_(_contact_line(c)), center))

    def heading(text):
        flow.append(Paragraph(text.upper(), head))

    if doc.get("summary"):
        heading("Summary")
        flow.append(Paragraph(e_(doc["summary"]), base))
    if doc.get("skills"):
        heading("Skills")
        flow.append(Paragraph(e_(", ".join(doc["skills"])), base))
    if doc.get("experience"):
        heading("Experience")
        for e in doc["experience"]:
            flow.append(Paragraph(f"<b>{e_(e.get('title'))}</b> — {e_(e.get('company'))}" + (f", {e_(e['location'])}" if e.get("location") else ""), base))
            flow.append(Paragraph(e_(f"{fmt_date(e.get('start', ''))} – {fmt_date(e.get('end', '')) or 'Present'}"), base))
            for b in e.get("bullets", []):
                flow.append(Paragraph("- " + e_(b), bullet))
            flow.append(Spacer(1, 5))
    if doc.get("projects"):
        heading("Projects")
        for pr in doc["projects"]:
            flow.append(Paragraph(f"<b>{e_(pr.get('name'))}</b>" + (f" — {e_(pr['description'])}" if pr.get("description") else ""), base))
            for b in pr.get("bullets", []):
                flow.append(Paragraph("- " + e_(b), bullet))
    if doc.get("education"):
        heading("Education")
        for ed in doc["education"]:
            deg = ", ".join(x for x in (ed.get("degree"), ed.get("field")) if x)
            flow.append(Paragraph(f"<b>{e_(deg or ed.get('institution'))}</b>" + (f" — {e_(ed['institution'])}" if deg and ed.get("institution") else "")
                                  + (f" ({e_(ed['end'])})" if ed.get("end") else ""), base))
    if doc.get("certifications"):
        heading("Certifications")
        for ce in doc["certifications"]:
            flow.append(Paragraph("- " + e_(", ".join(x for x in (ce.get("name"), ce.get("issuer"), ce.get("date")) if x)), bullet))
    pdf.build(flow)
    return buf.getvalue()


def render_letter_pdf(text: str, name: str = "") -> bytes:
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=72, rightMargin=72, topMargin=72, bottomMargin=72, title="Cover Letter", author=name)
    st = ParagraphStyle("b", fontName="Helvetica", fontSize=11, leading=16, spaceAfter=11)
    pdf.build([Paragraph(escape(p).replace("\n", "<br/>"), st) for p in text.split("\n\n") if p.strip()])
    return buf.getvalue()
