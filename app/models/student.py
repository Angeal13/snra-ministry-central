# app/models/student.py
from datetime import datetime
from .database import db


# EG Education levels mapping to US equivalents
# Used for transcript homologation
LEVEL_MAP = {
    'kindergarten': {'eg': 'Preescolar',    'us': 'Kindergarten',       'years': 1},
    'primary':      {'eg': 'Primaria',      'us': 'Elementary (1-6)',   'years': 6},
    'lower_sec':    {'eg': 'Secundaria',    'us': 'Middle School (7-9)','years': 3},
    'upper_sec':    {'eg': 'Bachillerato',  'us': 'High School (10-12)','years': 3},
}

# GPA scale mapping (US 4.0 scale)
# EG numeric grades are typically 0-10
GPA_SCALE = [
    (9.0, 10.0, 4.0,  'A',  'Sobresaliente',  'Outstanding'),
    (8.0,  9.0, 3.7,  'A-', 'Notable Alto',   'High Merit'),
    (7.0,  8.0, 3.3,  'B+', 'Notable',        'Merit'),
    (6.0,  7.0, 3.0,  'B',  'Bien',           'Good'),
    (5.0,  6.0, 2.7,  'B-', 'Suficiente Alto','Above Passing'),
    (4.0,  5.0, 2.0,  'C',  'Suficiente',     'Passing'),
    (3.0,  4.0, 1.0,  'D',  'Insuficiente',   'Below Passing'),
    (0.0,  3.0, 0.0,  'F',  'Suspenso',       'Failing'),
]


def numeric_to_gpa(score):
    """Convert a 0-10 numeric score to US GPA equivalent."""
    if score is None:
        return None, None, None
    for low, high, gpa, letter, eg_label, us_label in GPA_SCALE:
        if low <= score <= high:
            return gpa, letter, eg_label
    return 0.0, 'F', 'Suspenso'


class Student(db.Model):
    """
    Student record — the core entity of the national registry.
    Once created, a student record is permanent and append-only for grades.
    Only super_admin can delete (and only in case of duplicate/error).
    """
    __tablename__ = 'students'

    id              = db.Column(db.Integer, primary_key=True)

    # National student ID: GQ-[ZONE]-[YEAR]-[SEQ6]
    # e.g. GQ-BIO-2025-000142
    national_id     = db.Column(db.String(30), unique=True, nullable=False, index=True)

    # Personal information
    first_name      = db.Column(db.String(100), nullable=False)
    last_name       = db.Column(db.String(100), nullable=False)
    middle_name     = db.Column(db.String(100))
    date_of_birth   = db.Column(db.Date, nullable=False)
    gender          = db.Column(db.String(10))  # M / F / Other
    nationality     = db.Column(db.String(50), default='Equatoguinean')
    birth_place     = db.Column(db.String(150))

    # Contact / guardian
    guardian_name   = db.Column(db.String(150))
    guardian_phone  = db.Column(db.String(30))
    guardian_email  = db.Column(db.String(150))
    home_address    = db.Column(db.String(255))

    # Profile photo
    # [SECURITY PARTNER]: store outside web root; serve via signed URL
    photo_path      = db.Column(db.String(255))

    # Zone of origin (where first registered)
    zone_id         = db.Column(db.Integer, db.ForeignKey('zones.id'), nullable=False)

    # Special needs / accommodations (US IEP/504 equivalent)
    has_iep         = db.Column(db.Boolean, default=False)
    iep_notes       = db.Column(db.Text)

    # Record metadata
    is_active       = db.Column(db.Boolean, default=True)
    registered_by   = db.Column(db.Integer, db.ForeignKey('users.id'))
    registered_at   = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at      = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    zone        = db.relationship('Zone', back_populates='students')
    enrollments = db.relationship('Enrollment', back_populates='student', lazy='dynamic')
    transcript_requests = db.relationship('TranscriptRequest', back_populates='student', lazy='dynamic')

    @property
    def full_name(self):
        parts = [self.first_name]
        if self.middle_name:
            parts.append(self.middle_name)
        parts.append(self.last_name)
        return ' '.join(parts)

    @property
    def age(self):
        today = datetime.today().date()
        dob = self.date_of_birth
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    def cumulative_gpa(self):
        """Calculate cumulative GPA across all grade records (US 4.0 scale)."""
        grades = []
        for enrollment in self.enrollments:
            for grade in enrollment.grades:
                if grade.final_score is not None:
                    gpa, _, _ = numeric_to_gpa(grade.final_score)
                    if gpa is not None:
                        grades.append(gpa)
        return round(sum(grades) / len(grades), 2) if grades else None

    def to_dict(self, include_photo=False):
        d = {
            'id':            self.id,
            'national_id':   self.national_id,
            'full_name':     self.full_name,
            'first_name':    self.first_name,
            'middle_name':   self.middle_name,
            'last_name':     self.last_name,
            'date_of_birth': self.date_of_birth.isoformat() if self.date_of_birth else None,
            'gender':        self.gender,
            'nationality':   self.nationality,
            'birth_place':   self.birth_place,
            'guardian_name': self.guardian_name,
            'zone_id':       self.zone_id,
            'has_iep':       self.has_iep,
            'cumulative_gpa': self.cumulative_gpa(),
            'registered_at': self.registered_at.isoformat() if self.registered_at else None,
        }
        if include_photo:
            d['photo_path'] = self.photo_path
        return d

    def __repr__(self):
        return f'<Student {self.national_id}: {self.full_name}>'
