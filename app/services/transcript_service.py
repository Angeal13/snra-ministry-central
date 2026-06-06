# app/services/transcript_service.py
"""
Transcript generation service.
Produces official PDF transcripts with:
  - Student identification (photo, national ID, DOB)
  - Full academic history per year
  - EG grades alongside US GPA equivalents
  - Cumulative GPA on 4.0 scale
  - Credit hours earned (Carnegie units)
  - Class rank and attendance
  - Official seal / watermark area [SECURITY PARTNER: add digital signature]
  - QR code linking to online verification endpoint
"""
import os
import hashlib
import qrcode
from io import BytesIO
from datetime import datetime, timedelta
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, HRFlowable, Image as RLImage, KeepTogether)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

from ..models.transcript import TranscriptRequest
from ..models.student import Student
from ..models.database import db
from .grade_service import homologate_transcript
from .id_service import generate_transcript_code, generate_verification_code
from .photo_service import get_photo_path


TRANSCRIPT_DIR     = os.environ.get('TRANSCRIPT_STORAGE_PATH', 'static/uploads/transcripts')
VERIFY_BASE_URL    = os.environ.get('VERIFY_BASE_URL', 'https://egrades.edu.gq/verify')

# Ministry branding
MINISTRY_NAME      = "Ministerio de Educación y Ciencia"
COUNTRY_NAME       = "República de Guinea Ecuatorial"
SYSTEM_NAME        = "Sistema Nacional de Registros Académicos (SNRA)"


def generate_transcript_pdf(request_id: int) -> str:
    """
    Generate an official PDF transcript for a TranscriptRequest.
    Returns the path to the generated PDF.
    """
    tr = TranscriptRequest.query.get(request_id)
    if not tr:
        raise ValueError(f"TranscriptRequest {request_id} not found")

    student = tr.student
    os.makedirs(TRANSCRIPT_DIR, exist_ok=True)

    # Gather enrollment IDs
    enrollments = student.enrollments.order_by('id').all()
    enrollment_ids = [e.id for e in enrollments]

    # Get homologated US data
    us_data = homologate_transcript(enrollment_ids)

    # File path
    pdf_filename = f"transcript_{tr.request_code}.pdf"
    pdf_path     = os.path.join(TRANSCRIPT_DIR, pdf_filename)

    # Build PDF
    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        rightMargin=0.75*inch,
        leftMargin=0.75*inch,
        topMargin=0.75*inch,
        bottomMargin=0.75*inch,
    )

    styles = getSampleStyleSheet()
    story  = []

    # ── Header ────────────────────────────────────────────────────────────────
    header_style = ParagraphStyle('header', fontSize=14, fontName='Helvetica-Bold',
                                   alignment=TA_CENTER, spaceAfter=2)
    sub_style    = ParagraphStyle('sub',    fontSize=10, fontName='Helvetica',
                                   alignment=TA_CENTER, spaceAfter=4)
    label_style  = ParagraphStyle('label',  fontSize=9,  fontName='Helvetica-Bold')
    value_style  = ParagraphStyle('value',  fontSize=9,  fontName='Helvetica')
    section_style = ParagraphStyle('section', fontSize=11, fontName='Helvetica-Bold',
                                    spaceBefore=12, spaceAfter=4, textColor=colors.HexColor('#003366'))

    story.append(Paragraph(COUNTRY_NAME,    header_style))
    story.append(Paragraph(MINISTRY_NAME,   header_style))
    story.append(Paragraph(SYSTEM_NAME,     sub_style))
    story.append(HRFlowable(width='100%', thickness=2, color=colors.HexColor('#003366')))
    story.append(Spacer(1, 0.1*inch))
    story.append(Paragraph("OFFICIAL ACADEMIC TRANSCRIPT / EXPEDIENTE ACADÉMICO OFICIAL", header_style))
    story.append(HRFlowable(width='100%', thickness=1, color=colors.grey))
    story.append(Spacer(1, 0.15*inch))

    # ── Student Info + Photo ──────────────────────────────────────────────────
    photo_path = get_photo_path(student.national_id, thumb=True)

    info_rows = [
        ['National ID / ID Nacional:', student.national_id,
         'Date of Birth / Fecha de Nac.:', student.date_of_birth.strftime('%d/%m/%Y') if student.date_of_birth else 'N/A'],
        ['Full Name / Nombre Completo:', student.full_name, 'Gender / Género:', student.gender or 'N/A'],
        ['Nationality / Nacionalidad:', student.nationality or 'N/A', 'Birth Place / Lugar de Nac.:', student.birth_place or 'N/A'],
        ['Cumulative GPA:', str(us_data.get('cumulative_gpa', 'N/A')) + ' / 4.0',
         'Total Credits / Créditos:', str(us_data.get('total_credits', 0))],
    ]

    info_table_data = []
    for row in info_rows:
        info_table_data.append([
            Paragraph(row[0], label_style),
            Paragraph(str(row[1]), value_style),
            Paragraph(row[2], label_style),
            Paragraph(str(row[3]), value_style),
        ])

    if photo_path and os.path.exists(photo_path):
        photo_img = RLImage(photo_path, width=1.0*inch, height=1.2*inch)
        info_section = Table(
            [[Table(info_table_data,
                    colWidths=[1.8*inch, 1.8*inch, 1.8*inch, 1.3*inch],
                    style=TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                                      ('ROWBACKGROUNDS', (0,0), (-1,-1), [colors.white, colors.HexColor('#f5f5f5')])])),
              photo_img]],
            colWidths=[6.5*inch, 1.0*inch]
        )
    else:
        info_section = Table(info_table_data,
                             colWidths=[1.8*inch, 1.8*inch, 1.8*inch, 1.3*inch])

    info_section.setStyle(TableStyle([
        ('BOX',      (0,0), (-1,-1), 0.5, colors.grey),
        ('VALIGN',   (0,0), (-1,-1), 'MIDDLE'),
        ('ROWBACKGROUNDS', (0,0), (-1,-1), [colors.white, colors.HexColor('#f5f5f5')]),
        ('PADDING',  (0,0), (-1,-1), 4),
    ]))

    story.append(info_section)
    story.append(Spacer(1, 0.15*inch))

    # ── Academic Records per Year ─────────────────────────────────────────────
    for year_rec in us_data.get('us_records', []):
        story.append(Paragraph(
            f"Academic Year: {year_rec['year']}  |  Grade Level: {year_rec['us_grade']}  |  "
            f"School: {year_rec['school']}  |  "
            f"GPA: {year_rec['gpa'] or 'N/A'} / 4.0  |  "
            f"Attendance: {year_rec['attendance'] or 'N/A'}%  |  "
            f"Conduct: {year_rec['conduct'] or 'N/A'}",
            section_style
        ))

        if year_rec['courses']:
            course_header = ['Course / Asignatura', 'US Category', 'EG Score (0-10)',
                             'Letter Grade', 'GPA Pts', 'Credits', 'Honors']
            course_rows   = [course_header]
            for c in year_rec['courses']:
                course_rows.append([
                    c['us_equivalent'] or c['course_name'],
                    c['us_category'],
                    str(c['eg_score']) if c['eg_score'] is not None else 'N/A',
                    c['letter_grade'] or 'N/A',
                    str(c['gpa_points']) if c['gpa_points'] is not None else 'N/A',
                    str(c['credit_hours']) if c['credit_hours'] else '0.0',
                    'Yes' if c['is_honors'] else '',
                ])

            t = Table(course_rows, colWidths=[2.2*inch, 1.3*inch, 1.0*inch, 0.8*inch, 0.65*inch, 0.6*inch, 0.65*inch])
            t.setStyle(TableStyle([
                ('BACKGROUND',   (0,0), (-1,0), colors.HexColor('#003366')),
                ('TEXTCOLOR',    (0,0), (-1,0), colors.white),
                ('FONTNAME',     (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE',     (0,0), (-1,-1), 8),
                ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#eaf0fb')]),
                ('GRID',         (0,0), (-1,-1), 0.3, colors.grey),
                ('PADDING',      (0,0), (-1,-1), 3),
                ('ALIGN',        (2,0), (-1,-1), 'CENTER'),
            ]))
            story.append(t)
        else:
            story.append(Paragraph("No finalized grades on record for this year.", value_style))

        story.append(Spacer(1, 0.1*inch))

    # ── GPA Scale Legend ─────────────────────────────────────────────────────
    story.append(HRFlowable(width='100%', thickness=1, color=colors.grey))
    story.append(Paragraph("Grade Scale / Escala de Calificaciones", section_style))

    scale_rows = [['EG Score', 'Letter', 'GPA', 'EG Label', 'US Equivalent']]
    from ..models.student import GPA_SCALE
    for low, high, gpa, letter, eg_lbl, us_lbl in GPA_SCALE:
        scale_rows.append([f"{low}–{high}", letter, str(gpa), eg_lbl, us_lbl])

    scale_table = Table(scale_rows, colWidths=[0.8*inch, 0.7*inch, 0.6*inch, 1.5*inch, 1.5*inch])
    scale_table.setStyle(TableStyle([
        ('BACKGROUND',   (0,0), (-1,0), colors.HexColor('#003366')),
        ('TEXTCOLOR',    (0,0), (-1,0), colors.white),
        ('FONTNAME',     (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE',     (0,0), (-1,-1), 8),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f5f5f5')]),
        ('GRID',         (0,0), (-1,-1), 0.3, colors.grey),
        ('PADDING',      (0,0), (-1,-1), 3),
        ('ALIGN',        (0,0), (-1,-1), 'CENTER'),
    ]))
    story.append(scale_table)

    # ── Footer: Verification QR + Disclaimer ─────────────────────────────────
    story.append(Spacer(1, 0.2*inch))
    story.append(HRFlowable(width='100%', thickness=2, color=colors.HexColor('#003366')))

    verify_url = f"{VERIFY_BASE_URL}/{tr.verification_code}"
    qr_img     = _generate_qr(verify_url)

    footer_data = [[
        qr_img,
        Paragraph(
            f"<b>Verification / Verificación:</b><br/>{verify_url}<br/><br/>"
            f"Request Code: {tr.request_code}<br/>"
            f"Issued: {datetime.utcnow().strftime('%d/%m/%Y %H:%M')} UTC<br/>"
            f"Expires: {(datetime.utcnow() + timedelta(days=90)).strftime('%d/%m/%Y')}<br/><br/>"
            f"This is an official document of the Ministry of Education of the Republic of Equatorial Guinea. "
            f"Any alteration constitutes a criminal offense.",
            ParagraphStyle('footer', fontSize=8, fontName='Helvetica', leading=11)
        )
    ]]
    footer_table = Table(footer_data, colWidths=[1.2*inch, 6.0*inch])
    footer_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('PADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(footer_table)

    # Build PDF
    doc.build(story)

    # Compute hash
    with open(pdf_path, 'rb') as f:
        pdf_hash = hashlib.sha256(f.read()).hexdigest()

    # Update transcript request record
    tr.transcript_path = pdf_path
    tr.transcript_hash = pdf_hash
    tr.issued_at       = datetime.utcnow()
    tr.expires_at      = datetime.utcnow() + timedelta(days=90)
    tr.status          = 'issued'
    db.session.commit()

    return pdf_path


def _generate_qr(url: str):
    """Generate a QR code image for ReportLab."""
    qr = qrcode.QRCode(version=1, box_size=3, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white')
    buf = BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return RLImage(buf, width=1.0*inch, height=1.0*inch)
