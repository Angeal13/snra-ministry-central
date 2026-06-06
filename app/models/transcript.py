# app/models/transcript.py
from datetime import datetime
from .database import db


class TranscriptRequest(db.Model):
    """
    Formal transcript request — triggered when a student transfers between schools
    or zones, or when a third party (university, employer) requests verification.
    This is the core homologation workflow trigger.
    """
    __tablename__ = 'transcript_requests'

    id               = db.Column(db.Integer, primary_key=True)
    request_code     = db.Column(db.String(30), unique=True, nullable=False)
                       # Format: TR-[YEAR]-[SEQ6]  e.g. TR-2025-000042

    student_id       = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)

    # Who is requesting
    requested_by     = db.Column(db.Integer, db.ForeignKey('users.id'))
    requester_name   = db.Column(db.String(150))   # For external (non-user) requests
    requester_org    = db.Column(db.String(200))   # Receiving school or institution

    # Purpose: transfer_internal / transfer_external / university / employment / official
    purpose          = db.Column(db.String(50), nullable=False, default='transfer_internal')

    # If transfer: destination school
    destination_school_id = db.Column(db.Integer, db.ForeignKey('schools.id'))
    destination_zone_id   = db.Column(db.Integer, db.ForeignKey('zones.id'))

    # Scope: which years to include
    include_all_years = db.Column(db.Boolean, default=True)
    from_year_id     = db.Column(db.Integer, db.ForeignKey('academic_years.id'))
    to_year_id       = db.Column(db.Integer, db.ForeignKey('academic_years.id'))

    # Include US homologation mapping on transcript
    include_us_equivalency = db.Column(db.Boolean, default=True)

    # Status: pending / approved / issued / denied / expired
    status           = db.Column(db.String(30), default='pending')
    approved_by      = db.Column(db.Integer, db.ForeignKey('users.id'))
    approved_at      = db.Column(db.DateTime)
    denial_reason    = db.Column(db.Text)

    # Generated transcript file path (PDF)
    # [SECURITY PARTNER]: sign PDF with ministry certificate; store hash for verification
    transcript_path  = db.Column(db.String(255))
    transcript_hash  = db.Column(db.String(128))   # SHA-256 of PDF for integrity check
    issued_at        = db.Column(db.DateTime)
    expires_at       = db.Column(db.DateTime)       # Transcripts valid for 90 days

    # Verification QR / access code for receiving school to verify authenticity
    verification_code = db.Column(db.String(64), unique=True)

    requested_at     = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at       = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    student = db.relationship('Student', back_populates='transcript_requests')

    def to_dict(self):
        return {
            'id':                    self.id,
            'request_code':          self.request_code,
            'student_id':            self.student_id,
            'purpose':               self.purpose,
            'destination_school_id': self.destination_school_id,
            'destination_zone_id':   self.destination_zone_id,
            'include_us_equivalency':self.include_us_equivalency,
            'status':                self.status,
            'transcript_hash':       self.transcript_hash,
            'verification_code':     self.verification_code,
            'issued_at':             self.issued_at.isoformat() if self.issued_at else None,
            'expires_at':            self.expires_at.isoformat() if self.expires_at else None,
            'requested_at':          self.requested_at.isoformat() if self.requested_at else None,
        }

    def __repr__(self):
        return f'<TranscriptRequest {self.request_code} [{self.status}]>'
