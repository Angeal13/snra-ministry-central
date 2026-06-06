# app/models/school.py
from datetime import datetime
from .database import db


class School(db.Model):
    """
    School registered within a zone.
    Schools are tied to a zone and can only be managed by that zone's admins.
    """
    __tablename__ = 'schools'

    id           = db.Column(db.Integer, primary_key=True)
    school_code  = db.Column(db.String(30), unique=True, nullable=False)
                  # Format: GQ-[ZONE]-SCH-[SEQ]  e.g. GQ-BIO-SCH-0042
    name         = db.Column(db.String(200), nullable=False)
    zone_id      = db.Column(db.Integer, db.ForeignKey('zones.id'), nullable=False)
    address      = db.Column(db.String(255))
    phone        = db.Column(db.String(30))
    email        = db.Column(db.String(150))
    principal    = db.Column(db.String(150))

    # Education levels offered by this school
    # Stored as comma-separated: kindergarten,primary,secondary,BACH
    levels_offered = db.Column(db.String(100), default='primary,secondary')

    # Curriculum type — important for homologation mapping
    # Options: EG_SPANISH, EG_FRENCH, CAMEROONIAN, NIGERIAN, GABONESE, US_ALIGNED, INTERNATIONAL
    curriculum_type = db.Column(db.String(50), default='EG_SPANISH')

    is_public    = db.Column(db.Boolean, default=True)
    is_active    = db.Column(db.Boolean, default=True)
    registered_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at   = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    zone        = db.relationship('Zone', back_populates='schools')
    staff       = db.relationship('User', back_populates='school', lazy='dynamic')
    enrollments = db.relationship('Enrollment', back_populates='school', lazy='dynamic')
    courses     = db.relationship('Course', back_populates='school', lazy='dynamic')

    def __repr__(self):
        return f'<School {self.school_code}: {self.name}>'

    def levels_list(self):
        return [l.strip() for l in self.levels_offered.split(',') if l.strip()]

    def to_dict(self):
        return {
            'id':              self.id,
            'school_code':     self.school_code,
            'name':            self.name,
            'zone_id':         self.zone_id,
            'address':         self.address,
            'phone':           self.phone,
            'email':           self.email,
            'principal':       self.principal,
            'levels_offered':  self.levels_list(),
            'curriculum_type': self.curriculum_type,
            'is_public':       self.is_public,
            'is_active':       self.is_active,
            'registered_at':   self.registered_at.isoformat() if self.registered_at else None,
        }
