from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

STATUS = {
    "TODO": "К исполнению",
    "IN_PROGRESS": "В работе",
    "DONE": "Выполнено",
    "CANCELLED": "Отменено",
}


def date(value):
    return str(value)[:10] if value else "Не указан"


def text_blocks(meeting, people, protocol):
    return [
        ("ПРОТОКОЛ", meeting.title),
        (
            "Сведения о совещании",
            f"Дата: {date(meeting.meeting_date)}\nРедакция: {protocol['version']} · Статус: {protocol['status']}",
        ),
        (
            "Участники",
            "\n".join(
                p.full_name + (f" — {p.position}" if p.position else "") for p in people
            )
            or "Не указаны",
        ),
        (
            "ПОВЕСТКА",
            "\n".join(
                f"{i + 1}. {x['title']}\n{x['summary']}"
                for i, x in enumerate(protocol["agenda_items"])
            )
            or "Не выделена",
        ),
        ("ОБСУЖДЕНИЕ", protocol["discussion_summary"]),
        (
            "РЕШЕНИЯ",
            "\n".join(
                f"{i + 1}. {x['text']}" for i, x in enumerate(protocol["decisions"])
            )
            or "Подтверждённые решения отсутствуют",
        ),
    ]


def tasks_table(people, protocol):
    names = {p.id: p.full_name for p in people}
    return [["Поручение", "Ответственный", "Срок", "Статус"]] + [
        [
            x["description"],
            names.get(x["participant_id"]) or x["assignee_name"] or "Не указан",
            date(x["deadline"]),
            STATUS.get(x["status"], x["status"]),
        ]
        for x in protocol["action_items"]
    ]


def tail(protocol, approver):
    return [
        ("ИТОГОВОЕ РЕЗЮМЕ", protocol["final_summary"]),
        (
            "Утверждение",
            f"Утвердил(а): {approver}\nДата: {date(protocol['approved_at'])}"
            if protocol["approved_at"]
            else "Проект протокола. Не утверждён.",
        ),
        ("Замечания", "\n".join(protocol["warnings"]) or "Нет"),
    ]


def docx_bytes(meeting, people, protocol, approver):
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2)
    section.right_margin = Cm(2)
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(10)
    style.paragraph_format.space_after = Pt(5)
    style.paragraph_format.line_spacing = 1.15
    for name in ("Title", "Heading 1"):
        heading_style = doc.styles[name]
        heading_style.font.color.rgb = RGBColor(0, 0, 0)
        heading_style.font.size = Pt(22 if name == "Title" else 12)
        heading_style.paragraph_format.space_before = Pt(10)
        heading_style.paragraph_format.space_after = Pt(5)
        props = heading_style.element.find(qn("w:pPr"))
        if props is not None:
            for border in list(props.findall(qn("w:pBdr"))):
                props.remove(border)
    for heading, body in text_blocks(meeting, people, protocol):
        doc.add_heading(heading, 0 if heading == "ПРОТОКОЛ" else 1)
        for line in body.split("\n"):
            doc.add_paragraph(line)
    doc.add_heading("ПОРУЧЕНИЯ", 1)
    rows = tasks_table(people, protocol)
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    table.autofit = False
    for column, width in zip(table.columns, (7, 4.5, 2.5, 3)):
        column.width = Cm(width)
    header = OxmlElement("w:tblHeader")
    table.rows[0]._tr.get_or_add_trPr().append(header)
    for i, cell in enumerate(rows[0]):
        table.rows[0].cells[i].text = cell
    for row in rows[1:]:
        for cell, value in zip(table.add_row().cells, row):
            cell.text = value
    for heading, body in tail(protocol, approver):
        doc.add_heading(heading, 1)
        doc.add_paragraph(body)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def pdf_bytes(meeting, people, protocol, approver):
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not font.exists():
        raise RuntimeError("Cyrillic font unavailable")
    pdfmetrics.registerFont(TTFont("AP", str(font)))
    regular = ParagraphStyle(
        "body", fontName="AP", fontSize=10, leading=14, spaceAfter=5
    )
    heading = ParagraphStyle(
        "heading",
        parent=regular,
        fontSize=13,
        leading=19,
        spaceBefore=10,
        spaceAfter=6,
        keepWithNext=True,
    )
    title = ParagraphStyle("title", parent=heading, fontSize=20, alignment=TA_CENTER)

    def p(value, style=regular):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)

    story = []
    for name, body in text_blocks(meeting, people, protocol):
        story.extend([p(name, title if name == "ПРОТОКОЛ" else heading), p(body)])
    story.append(p("ПОРУЧЕНИЯ", heading))
    table = Table(
        [[p(cell) for cell in row] for row in tasks_table(people, protocol)],
        colWidths=[195, 115, 75, 90],
        repeatRows=1,
        splitInRow=1,
        hAlign="LEFT",
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf3")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b8c2d0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([table, Spacer(1, 10)])
    for name, body in tail(protocol, approver):
        story.extend([p(name, heading), p(body)])
    stream = BytesIO()

    def footer(canvas, doc):
        canvas.setFont("AP", 8)
        canvas.drawString(42, 25, f"Аудиопротокол · Редакция {protocol['version']}")
        canvas.drawRightString(553, 25, str(doc.page))

    SimpleDocTemplate(
        stream, rightMargin=42, leftMargin=42, topMargin=40, bottomMargin=45
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()
