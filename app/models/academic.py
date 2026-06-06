# app/models/academic.py
"""
Academic structure models — mirrors the US system:
  AcademicYear  → School year (e.g. 2024-2025)
  GradingPeriod → Quarter / Semester / Trimester within a year
  Course        → Subject offered by a school in a given year (with credit hours)
  Enrollment    → A student enrolled at a school for a year (US: student record)

EG Context:
  - Primary (Primaria):      Grades 1-6   → US Elementary
  - Lower Secondary (ESO):   Grades 7-9   → US Middle School
  - Upper Secondary (BACH):  Grades 10-12 → US High School
  - Semester system with June (Junio) recovery and September (Septiembre) recovery
    mapped to US Summer School concept.
"""
from datetime import datetime
from .database import db


# ─── Academic Year ────────────────────────────────────────────────────────────

class AcademicYear(db.Model):
    __tablename__ = 'academic_years'

    id         = db.Column(db.Integer, primary_key=True)
    label      = db.Column(db.String(20), nullable=False)   # e.g. "2024-2025"
    start_date = db.Column(db.Date, nullable=False)
    end_date   = db.Column(db.Date, nullable=False)
    is_current = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    grading_periods = db.relationship('GradingPeriod', back_populates='academic_year', lazy='dynamic')
    enrollments     = db.relationship('Enrollment',    back_populates='academic_year', lazy='dynamic')

    def to_dict(self):
        return {
            'id':         self.id,
            'label':      self.label,
            'start_date': self.start_date.isoformat(),
            'end_date':   self.end_date.isoformat(),
            'is_current': self.is_current,
        }

    def __repr__(self):
        return f'<AcademicYear {self.label}>'


# ─── Grading Period ───────────────────────────────────────────────────────────

PERIOD_TYPES = [
    'quarter',       # US standard: Q1, Q2, Q3, Q4
    'semester',      # EG standard: 1st, 2nd, 3rd
    'trimester',
    'recovery_june', # EG Junio recovery (≈ US summer school)
    'recovery_sept', # EG Septiembre recovery
    'final',         # End-of-year computed record
]

class GradingPeriod(db.Model):
    __tablename__ = 'grading_periods'

    id               = db.Column(db.Integer, primary_key=True)
    academic_year_id = db.Column(db.Integer, db.ForeignKey('academic_years.id'), nullable=False)
    label            = db.Column(db.String(50), nullable=False)  # e.g. "1st Semester", "Q1"
    period_type      = db.Column(db.String(30), nullable=False)  # from PERIOD_TYPES
    sequence         = db.Column(db.Integer, nullable=False)     # ordering within year
    start_date       = db.Column(db.Date)
    end_date         = db.Column(db.Date)
    is_recovery      = db.Column(db.Boolean, default=False)
    weight           = db.Column(db.Float, default=1.0)
                       # Weight for final grade calculation
                       # e.g. each semester = 0.333 for 3-semester system

    academic_year = db.relationship('AcademicYear', back_populates='grading_periods')
    grades        = db.relationship('Grade', back_populates='grading_period', lazy='dynamic')

    def to_dict(self):
        return {
            'id':               self.id,
            'academic_year_id': self.academic_year_id,
            'label':            self.label,
            'period_type':      self.period_type,
            'sequence':         self.sequence,
            'is_recovery':      self.is_recovery,
            'weight':           self.weight,
        }

    def __repr__(self):
        return f'<GradingPeriod {self.label}>'


# ─── Course ───────────────────────────────────────────────────────────────────

class Course(db.Model):
    """
    A subject/course offered by a school.
    Includes US-style credit hours and Carnegie units for transcript equivalency.
    """
    __tablename__ = 'courses'

    id               = db.Column(db.Integer, primary_key=True)
    school_id        = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False)
    academic_year_id = db.Column(db.Integer, db.ForeignKey('academic_years.id'), nullable=False)

    name             = db.Column(db.String(150), nullable=False)   # e.g. "Matemáticas"
    name_en          = db.Column(db.String(150))                   # English equivalent name
    code             = db.Column(db.String(30))                    # School-defined code

    # US equivalency fields
    credit_hours     = db.Column(db.Float, default=1.0)
                       # Carnegie units: 1.0 = full year course
                       # 0.5 = semester course
    is_honors        = db.Column(db.Boolean, default=False)
    is_ap            = db.Column(db.Boolean, default=False)  # Advanced Placement equivalent
    is_core          = db.Column(db.Boolean, default=True)
                       # Core = Math, Science, Language, Social Studies
                       # Non-core = Electives, PE, Arts

    # Subject category (for homologation grouping)
    # Options: mathematics, science, language_arts, social_studies,
    #          foreign_language, arts, physical_education, elective, vocational
    category         = db.Column(db.String(50), default='elective')

    # Grade level this course is offered at
    grade_level      = db.Column(db.String(20))   # e.g. "7", "10", "primary-3"
    education_level  = db.Column(db.String(30))   # kindergarten / primary / lower_sec / upper_sec

    teacher_user_id  = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at       = db.Column(db.DateTime, default=datetime.utcnow)

    school      = db.relationship('School', back_populates='courses')
    enrollments = db.relationship('Enrollment', secondary='enrollment_courses',
                                  back_populates='courses', lazy='dynamic')
    grades      = db.relationship('Grade', back_populates='course', lazy='dynamic')

    def to_dict(self):
        return {
            'id':              self.id,
            'school_id':       self.school_id,
            'academic_year_id':self.academic_year_id,
            'name':            self.name,
            'name_en':         self.name_en,
            'code':            self.code,
            'credit_hours':    self.credit_hours,
            'is_honors':       self.is_honors,
            'is_ap':           self.is_ap,
            'is_core':         self.is_core,
            'category':        self.category,
            'grade_level':     self.grade_level,
            'education_level': self.education_level,
        }

    def __repr__(self):
        return f'<Course {self.code}: {self.name}>'


# ─── Enrollment ───────────────────────────────────────────────────────────────

# Association table: enrollment ↔ courses (many-to-many)
enrollment_courses = db.Table(
    'enrollment_courses',
    db.Column('enrollment_id', db.Integer, db.ForeignKey('enrollments.id'), primary_key=True),
    db.Column('course_id',     db.Integer, db.ForeignKey('courses.id'),     primary_key=True),
)


class Enrollment(db.Model):
    """
    A student's registration at a school for a given academic year.
    US equivalent: the student's official record for a school year.
    One enrollment per student per school per year.
    """
    __tablename__ = 'enrollments'

    id               = db.Column(db.Integer, primary_key=True)
    student_id       = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    school_id        = db.Column(db.Integer, db.ForeignKey('schools.id'),  nullable=False)
    academic_year_id = db.Column(db.Integer, db.ForeignKey('academic_years.id'), nullable=False)

    grade_level      = db.Column(db.String(20), nullable=False)   # e.g. "5", "8", "11"
    education_level  = db.Column(db.String(30), nullable=False)   # primary / lower_sec / upper_sec

    # Attendance (US: required for credit)
    days_present     = db.Column(db.Integer, default=0)
    days_absent      = db.Column(db.Integer, default=0)
    days_tardy       = db.Column(db.Integer, default=0)

    # Conduct / citizenship grade (US: standard on report cards)
    # Scale: E=Excellent, S=Satisfactory, N=Needs Improvement, U=Unsatisfactory
    conduct_grade    = db.Column(db.String(5))

    # Promotion status
    # promoted / retained / transferred / graduated / withdrawn
    status           = db.Column(db.String(30), default='active')
    promotion_date   = db.Column(db.Date)
    transfer_date    = db.Column(db.Date)
    transfer_to_school_id = db.Column(db.Integer, db.ForeignKey('schools.id'))

    # Rank in class (US: class rank on transcripts)
    class_rank       = db.Column(db.Integer)
    class_size       = db.Column(db.Integer)

    enrolled_at      = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at       = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    student      = db.relationship('Student', back_populates='enrollments')
    school       = db.relationship('School',  back_populates='enrollments')
    academic_year = db.relationship('AcademicYear', back_populates='enrollments')
    courses      = db.relationship('Course',  secondary='enrollment_courses',
                                   back_populates='enrollments', lazy='dynamic')
    grades       = db.relationship('Grade', back_populates='enrollment', lazy='dynamic')

    @property
    def attendance_rate(self):
        total = self.days_present + self.days_absent
        return round((self.days_present / total) * 100, 1) if total > 0 else None

    @property
    def gpa_this_year(self):
        from .student import numeric_to_gpa
        gpas = []
        for grade in self.grades:
            if grade.final_score is not None:
                gpa, _, _ = numeric_to_gpa(grade.final_score)
                if gpa is not None:
                    gpas.append(gpa)
        return round(sum(gpas) / len(gpas), 2) if gpas else None

    def to_dict(self):
        return {
            'id':              self.id,
            'student_id':      self.student_id,
            'school_id':       self.school_id,
            'academic_year_id':self.academic_year_id,
            'grade_level':     self.grade_level,
            'education_level': self.education_level,
            'attendance_rate': self.attendance_rate,
            'conduct_grade':   self.conduct_grade,
            'status':          self.status,
            'class_rank':      self.class_rank,
            'class_size':      self.class_size,
            'gpa_this_year':   self.gpa_this_year,
            'enrolled_at':     self.enrolled_at.isoformat() if self.enrolled_at else None,
        }

    def __repr__(self):
        return f'<Enrollment Student:{self.student_id} School:{self.school_id} Year:{self.academic_year_id}>'
