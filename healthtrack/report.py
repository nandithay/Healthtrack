"""Render a patient-readable PDF of one set of model suggestions."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def create_pdf(symptoms: str, predictions: list[dict], created_at: datetime) -> BytesIO:
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=(8.5 * inch, 11 * inch),
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.7 * inch,
        title="HealthTrack AI — Symptom Suggestions",
        author="HealthTrack AI",
    )
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#153B46")
    styles["Title"].alignment = TA_CENTER
    styles["BodyText"].leading = 15
    heading = styles["Heading2"]
    heading.textColor = colors.HexColor("#153B46")

    safe_symptoms = escape(symptoms).replace("\n", "<br/>")
    story = [
        Paragraph("HealthTrack AI", styles["Title"]),
        Paragraph("Symptom suggestion report", styles["Heading2"]),
        Paragraph(created_at.strftime("Generated %d %B %Y at %H:%M UTC"), styles["BodyText"]),
        Spacer(1, 0.25 * inch),
        Paragraph("Symptoms you entered", heading),
        Paragraph(safe_symptoms, styles["BodyText"]),
        Spacer(1, 0.25 * inch),
        Paragraph("Potential conditions", heading),
    ]
    rows = [["Condition", "Model confidence"]]
    rows.extend(
        [Paragraph(escape(item["condition"]).title(), styles["BodyText"]), f"{item['confidence']:.1%}"]
        for item in predictions
    )
    table = Table(rows, colWidths=[4.7 * inch, 2.0 * inch], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5F3F0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#153B46")),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#A9CCC5")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6FAF9")]),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 12),
            ]
        )
    )
    story.extend(
        [
            table,
            Spacer(1, 0.35 * inch),
            Paragraph(
                "<b>About these scores</b><br/>"
                "These percentages are model scores among 22 conditions in an educational dataset. "
                "They are not the probability that you have a condition and are not a diagnosis. "
                "Discuss your symptoms with a qualified healthcare professional.",
                styles["BodyText"],
            ),
        ]
    )
    document.build(story)
    output.seek(0)
    return output
