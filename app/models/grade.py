# app/models/grade.py
"""
Grade model — the most sensitive table in the system.
Every write is audited. Grades cannot be deleted, only corrected with a reason.
This mirrors US district-level grade integrity policies.
"""
from datetime import datetime
from .database import db
from .student import numeric_to_gpa


class Grade(db.Model):
    """
    A grade record for one student in one course for one grading period.
    
    Score scale: 0.0 – 10.0 (EG standard)
    Stored alongside US letter grade and GPA point for transcript generation.
    
    Grading periods per year:
      EG System:  1st Semester, 2nd Semester, 3rd Semester, Junio (recovery), Septiembre (recovery)
      US Mapping: Q1+Q2 → Sem1, Q3+Q4 → Sem2, Summer School → Recovery
    
    Final grade logic:
      - final_score = weighted average of period scores
      - If score >= 5.0 (passing): promoted
      - If 4.0 <= score < 5.0: eligible for Junio recovery exam
      - If score < 4.0 after recovery: retained (US: held back)
    """
    __tablename__ = 'grades'

    id               = db.Column(db.Integer, primary_key=True)
    enrollment_id    = db.Column(db.Integer, db.ForeignKey('enrollments.id'), nullable=False)
    course_id        = db.Column(db.Integer, db.ForeignKey('courses.id'),     nullable=False)
    grading_period_id = db.Column(db.Integer, db.ForeignKey('grading_periods.id'), nullable=False)

    # Raw score (0.0 – 10.0)
    score            = db.Column(db.Float)

    # Computed at save time for performance
    letter_grade     = db.Column(db.String(5))    # A, A-, B+, B, ... F
    gpa_points       = db.Column(db.Float)        # 4.0 scale
    eg_label         = db.Column(db.String(50))   # Sobresaliente, Notable, etc.

    # For courses with weighted grades (e.g. exams vs. coursework)
    # Breakdown — optional, used for detailed US-style grade book
    classwork_score  = db.Column(db.Float)        # Weight: typically 40%
    exam_score       = db.Column(db.Float)        # Weight: typically 60%
    participation    = db.Column(db.Float)        # Participation/conduct component

    # Computed final score for the full course (only set on 'final' period type)
    final_score      = db.Column(db.Float)
    final_letter     = db.Column(db.String(5))
    final_gpa_points = db.Column(db.Float)
    credits_earned   = db.Column(db.Float)        # US Carnegie units earned (0 if failing)

    # Flags
    is_passing       = db.Column(db.Boolean)      # score >= 5.0
    is_recovery      = db.Column(db.Boolean, default=False)   # recovery/makeup grade
    is_incomplete    = db.Column(db.Boolean, default=False)   # US: I grade
    is_withdrawn     = db.Column(db.Boolean, default=False)   # US: W (withdrew from course)
    is_exempt        = db.Column(db.Boolean, default=False)   # Exempt from exam

    # Comments (US: teacher narrative comments)
    teacher_comment  = db.Column(db.Text)

    # Who entered and when
    entered_by       = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    entered_at       = db.Column(db.DateTime, default=datetime.utcnow)
    last_modified_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    last_modified_at = db.Column(db.DateTime)

    # Lock: once a period is closed by school_admin, grades are locked
    is_locked        = db.Column(db.Boolean, default=False)

    # Relationships
    enrollment      = db.relationship('Enrollment', back_populates='grades')
    course          = db.relationship('Course',     back_populates='grades')
    grading_period  = db.relationship('GradingPeriod', back_populates='grades')
    entered_by_user = db.relationship('User', foreign_keys=[entered_by],
                                      back_populates='grade_entries')
    history         = db.relationship('GradeHistory', back_populates='grade', lazy='dynamic')

    def compute_derived(self):
        """
        Auto-compute letter grade, GPA points, and passing status from score.
        Call this before saving whenever score changes.
        """
        if self.score is not None:
            gpa, letter, eg = numeric_to_gpa(self.score)
            self.gpa_points  = gpa
            self.letter_grade = letter
            self.eg_label    = eg
            self.is_passing  = self.score >= 5.0

    def compute_weighted_score(self, classwork_weight=0.4, exam_weight=0.6):
        """
        If classwork_score and exam_score are provided, compute combined score.
        Default weights: 40% classwork, 60% exam (EG standard for secondary).
        """
        if self.classwork_score is not None and self.exam_score is not None:
            self.score = round(
                (self.classwork_score * classwork_weight) +
                (self.exam_score      * exam_weight),
                2
            )
            self.compute_derived()

    def to_dict(self):
        return {
            'id':               self.id,
            'enrollment_id':    self.enrollment_id,
            'course_id':        self.course_id,
            'grading_period_id':self.grading_period_id,
            'score':            self.score,
            'letter_grade':     self.letter_grade,
            'gpa_points':       self.gpa_points,
            'eg_label':         self.eg_label,
            'classwork_score':  self.classwork_score,
            'exam_score':       self.exam_score,
            'final_score':      self.final_score,
            'final_letter':     self.final_letter,
            'final_gpa_points': self.final_gpa_points,
            'credits_earned':   self.credits_earned,
            'is_passing':       self.is_passing,
            'is_recovery':      self.is_recovery,
            'is_incomplete':    self.is_incomplete,
            'is_locked':        self.is_locked,
            'teacher_comment':  self.teacher_comment,
            'entered_at':       self.entered_at.isoformat() if self.entered_at else None,
        }

    def __repr__(self):
        return f'<Grade Enrollment:{self.enrollment_id} Course:{self.course_id} Score:{self.score}>'


class GradeHistory(db.Model):
    """
    Immutable audit log of every grade change.
    Required for a tamper-evident system — mirrors US grade change request process.
    [SECURITY PARTNER]: Consider appending to a WORM log or blockchain anchor for
    highest-integrity deployments.
    """
    __tablename__ = 'grade_history'

    id             = db.Column(db.Integer, primary_key=True)
    grade_id       = db.Column(db.Integer, db.ForeignKey('grades.id'), nullable=False)
    old_score      = db.Column(db.Float)
    new_score      = db.Column(db.Float)
    old_letter     = db.Column(db.String(5))
    new_letter     = db.Column(db.String(5))
    change_reason  = db.Column(db.Text, nullable=False)  # Required justification
    changed_by     = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    changed_at     = db.Column(db.DateTime, default=datetime.utcnow)
    approved_by    = db.Column(db.Integer, db.ForeignKey('users.id'))
                    # school_admin must approve grade changes after lock

    grade = db.relationship('Grade', back_populates='history')

    def to_dict(self):
        return {
            'id':            self.id,
            'grade_id':      self.grade_id,
            'old_score':     self.old_score,
            'new_score':     self.new_score,
            'old_letter':    self.old_letter,
            'new_letter':    self.new_letter,
            'change_reason': self.change_reason,
            'changed_by':    self.changed_by,
            'changed_at':    self.changed_at.isoformat() if self.changed_at else None,
            'approved_by':   self.approved_by,
        }

    def __repr__(self):
        return f'<GradeHistory Grade:{self.grade_id} {self.old_score}→{self.new_score}>'
