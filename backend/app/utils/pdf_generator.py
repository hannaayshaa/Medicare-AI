from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_prescription_pdf(prescription_data: dict) -> bytes:
    """Generate a formatted medical prescription PDF using ReportLab."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    styles = getSampleStyleSheet()
    navy = colors.HexColor("#0F2A4A")
    med_blue = colors.HexColor("#0D6EFD")
    light_blue = colors.HexColor("#EFF6FF")
    muted = colors.HexColor("#475569")

    title_style = ParagraphStyle(
        "MediTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=med_blue,
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "MediSub",
        parent=styles["Normal"],
        fontSize=10,
        textColor=muted,
        spaceAfter=8,
    )
    section_style = ParagraphStyle(
        "MediSection",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=navy,
        spaceBefore=10,
        spaceAfter=6,
    )
    normal_style = ParagraphStyle(
        "MediBody",
        parent=styles["Normal"],
        fontSize=10,
        textColor=navy,
        leading=14,
    )

    elements = []

    elements.append(Paragraph("MediCare AI - Official Medical Prescription", title_style))
    elements.append(
        Paragraph(
            f"<b>{prescription_data['hospital_name']}</b> | {prescription_data.get('hospital_address', '')} | Tel: {prescription_data.get('hospital_phone', '')}",
            sub_style,
        )
    )
    elements.append(Spacer(1, 4 * mm))

    meta_data = [
        [
            Paragraph(f"<b>Prescription Code:</b> {prescription_data['prescription_code']}", normal_style),
            Paragraph(f"<b>Issued Date:</b> {prescription_data['issued_date']}", normal_style),
        ],
        [
            Paragraph(f"<b>Patient Name:</b> {prescription_data['patient_name']}", normal_style),
            Paragraph(f"<b>Patient Contact:</b> {prescription_data.get('patient_phone', 'N/A')}", normal_style),
        ],
        [
            Paragraph(f"<b>Doctor:</b> {prescription_data['doctor_name']}", normal_style),
            Paragraph(f"<b>Specialization:</b> {prescription_data.get('doctor_specialization', '')}", normal_style),
        ],
        [
            Paragraph(f"<b>Appointment ID:</b> {prescription_data.get('appointment_code', 'N/A')}", normal_style),
            Paragraph(f"<b>Valid Until:</b> {prescription_data.get('valid_until') or 'As advised'}", normal_style),
        ],
    ]

    meta_table = Table(meta_data, colWidths=[87 * mm, 87 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), light_blue),
                ("BOX", (0, 0), (-1, -1), 0.75, med_blue),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 6 * mm))

    elements.append(Paragraph("Rx - Prescribed Medications", section_style))

    table_rows = [
        [
            Paragraph("<b>#</b>", normal_style),
            Paragraph("<b>Medicine</b>", normal_style),
            Paragraph("<b>Dosage</b>", normal_style),
            Paragraph("<b>Frequency</b>", normal_style),
            Paragraph("<b>Duration</b>", normal_style),
            Paragraph("<b>Instructions</b>", normal_style),
        ]
    ]

    for idx, item in enumerate(prescription_data.get("items", []), start=1):
        table_rows.append(
            [
                Paragraph(str(idx), normal_style),
                Paragraph(item["medicine_name"], normal_style),
                Paragraph(item["dosage"], normal_style),
                Paragraph(item["frequency"], normal_style),
                Paragraph(item["duration"], normal_style),
                Paragraph(item.get("instructions") or "-", normal_style),
            ]
        )

    med_table = Table(
        table_rows, colWidths=[10 * mm, 40 * mm, 25 * mm, 32 * mm, 25 * mm, 42 * mm]
    )
    med_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DBEAFE")),
                ("BOX", (0, 0), (-1, -1), 0.75, navy),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(med_table)

    if prescription_data.get("doctor_notes"):
        elements.append(Spacer(1, 5 * mm))
        elements.append(Paragraph("Clinical Advice & Notes", section_style))
        elements.append(Paragraph(prescription_data["doctor_notes"], normal_style))

    elements.append(Spacer(1, 12 * mm))
    elements.append(
        Paragraph(
            f"Digitally generated by MediCare AI on behalf of {prescription_data['doctor_name']} ({prescription_data['hospital_name']}).",
            sub_style,
        )
    )

    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
