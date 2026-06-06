# app/routes/transcripts.py
from flask import Blueprint, request, jsonify, g, send_file
from ..services.auth_service import login_required, role_required
from ..services.transcript_service import generate_transcript_pdf
from ..services.id_service import generate_transcript_code, generate_verification_code
from ..models.transcript import TranscriptRequest
from ..models.student import Student
from ..models.database import db
from datetime import datetime

transcripts_bp = Blueprint('transcripts', __name__, url_prefix='/api/transcripts')


@transcripts_bp.route('', methods=['POST'])
@role_required('staff')
def request_transcript():
    """Create a new transcript request."""
    data = request.get_json()
    if not data.get('student_id') or not data.get('purpose'):
        return jsonify({'error': 'student_id and purpose required'}), 400

    student = Student.query.get(data['student_id'])
    if not student:
        return jsonify({'error': 'Student not found'}), 404

    tr = TranscriptRequest(
        request_code             = generate_transcript_code(),
        student_id               = student.id,
        requested_by             = g.current_user.id,
        requester_name           = data.get('requester_name'),
        requester_org            = data.get('requester_org'),
        purpose                  = data['purpose'],
        destination_school_id    = data.get('destination_school_id'),
        destination_zone_id      = data.get('destination_zone_id'),
        include_all_years        = data.get('include_all_years', True),
        include_us_equivalency   = data.get('include_us_equivalency', True),
        verification_code        = generate_verification_code(),
        status                   = 'pending',
    )
    db.session.add(tr)
    db.session.commit()
    return jsonify(tr.to_dict()), 201


@transcripts_bp.route('/<int:request_id>/approve', methods=['POST'])
@role_required('school_admin')
def approve_transcript(request_id):
    """Approve and generate a transcript PDF."""
    tr = TranscriptRequest.query.get_or_404(request_id)
    if tr.status != 'pending':
        return jsonify({'error': f'Request is already {tr.status}'}), 400

    tr.approved_by = g.current_user.id
    tr.approved_at = datetime.utcnow()
    tr.status      = 'approved'
    db.session.commit()

    try:
        pdf_path = generate_transcript_pdf(request_id)
        return jsonify({
            'message':          'Transcript generated successfully',
            'request_code':     tr.request_code,
            'verification_code': tr.verification_code,
            'expires_at':       tr.expires_at.isoformat() if tr.expires_at else None,
        }), 200
    except Exception as e:
        tr.status = 'pending'
        db.session.commit()
        return jsonify({'error': f'PDF generation failed: {e}'}), 500


@transcripts_bp.route('/<int:request_id>/download', methods=['GET'])
@login_required
def download_transcript(request_id):
    """Download a generated transcript PDF."""
    tr = TranscriptRequest.query.get_or_404(request_id)
    if tr.status != 'issued' or not tr.transcript_path:
        return jsonify({'error': 'Transcript not yet issued'}), 404
    return send_file(tr.transcript_path, mimetype='application/pdf',
                     as_attachment=True,
                     download_name=f"transcript_{tr.request_code}.pdf")


@transcripts_bp.route('/verify/<verification_code>', methods=['GET'])
def verify_transcript(verification_code):
    """
    Public endpoint: verify a transcript by its verification code.
    Used by receiving schools scanning the QR code on the PDF.
    No authentication required — publicly accessible.
    """
    tr = TranscriptRequest.query.filter_by(verification_code=verification_code).first()
    if not tr:
        return jsonify({'valid': False, 'error': 'Verification code not found'}), 404

    if tr.status != 'issued':
        return jsonify({'valid': False, 'error': f'Transcript status: {tr.status}'}), 400

    if tr.expires_at and datetime.utcnow() > tr.expires_at:
        return jsonify({'valid': False, 'error': 'Transcript has expired. Request a new one.'}), 400

    student = tr.student
    return jsonify({
        'valid':          True,
        'request_code':   tr.request_code,
        'student_name':   student.full_name if student else 'N/A',
        'national_id':    student.national_id if student else 'N/A',
        'issued_at':      tr.issued_at.isoformat() if tr.issued_at else None,
        'expires_at':     tr.expires_at.isoformat() if tr.expires_at else None,
        'purpose':        tr.purpose,
        'document_hash':  tr.transcript_hash,
    }), 200
