# app/models/user.py
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from .database import db

# Role hierarchy (higher index = more privilege)
ROLES = [
    'client',        # Student or parent: read-only transcript access
    'staff',         # Teacher/registrar: grade entry for assigned courses
    'school_admin',  # School principal/secretary: manages school records
    'zone_admin',    # Zone education director: manages all schools in zone
    'super_admin',   # Ministry of Education: full national access
]

ROLE_LEVELS = {role: i for i, role in enumerate(ROLES)}


class User(db.Model):
    """
    System user. Roles determine what they can see and do.
    [SECURITY PARTNER]: Password hashing uses werkzeug PBKDF2 by default.
    Recommend upgrading to Argon2 for production via passlib.
    MFA (TOTP) hook is provided but not implemented here.
    """
    __tablename__ = 'users'

    id            = db.Column(db.Integer, primary_key=True)
    national_id   = db.Column(db.String(50), unique=True)       # Government-issued ID (optional)
    username      = db.Column(db.String(80), unique=True, nullable=False)
    email         = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name     = db.Column(db.String(150), nullable=False)
    role          = db.Column(db.String(30), nullable=False, default='staff')

    # Scope: a staff/school_admin is scoped to a school; zone_admin to a zone
    zone_id       = db.Column(db.Integer, db.ForeignKey('zones.id'))
    school_id     = db.Column(db.Integer, db.ForeignKey('schools.id'))

    phone         = db.Column(db.String(30))
    is_active     = db.Column(db.Boolean, default=True)

    # [SECURITY PARTNER]: Hook for TOTP/MFA secret storage
    mfa_secret    = db.Column(db.String(100))  # Store TOTP seed (encrypted at rest)
    mfa_enabled   = db.Column(db.Boolean, default=False)

    last_login_at = db.Column(db.DateTime)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at    = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    zone   = db.relationship('Zone', back_populates='users')
    school = db.relationship('School', back_populates='staff')
    grade_entries = db.relationship('Grade', back_populates='entered_by_user', lazy='dynamic')

    def set_password(self, password):
        # [SECURITY PARTNER]: swap for Argon2 in production
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def has_role(self, required_role):
        """True if user's role is >= required_role in hierarchy."""
        return ROLE_LEVELS.get(self.role, -1) >= ROLE_LEVELS.get(required_role, 999)

    def can_access_school(self, school_id):
        if self.has_role('super_admin'):
            return True
        if self.has_role('zone_admin'):
            from .school import School
            school = School.query.get(school_id)
            return school and school.zone_id == self.zone_id
        return self.school_id == school_id

    def can_access_zone(self, zone_id):
        if self.has_role('super_admin'):
            return True
        return self.zone_id == zone_id

    def to_dict(self):
        return {
            'id':          self.id,
            'username':    self.username,
            'email':       self.email,
            'full_name':   self.full_name,
            'role':        self.role,
            'zone_id':     self.zone_id,
            'school_id':   self.school_id,
            'is_active':   self.is_active,
            'mfa_enabled': self.mfa_enabled,
            'last_login':  self.last_login_at.isoformat() if self.last_login_at else None,
        }

    def __repr__(self):
        return f'<User {self.username} [{self.role}]>'
