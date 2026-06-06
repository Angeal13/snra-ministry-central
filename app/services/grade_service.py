# app/services/grade_service.py
"""
Grade computation service.
Handles:
  - Final grade calculation (weighted semester averages)
  - Recovery exam eligibility
  - US GPA conversion
  - Homologation mapping (EG → US credit equivalency)
  - Cumulative GPA and class rank
"""
from ..models.database import db
from ..models.grade import Grade, GradeHistory
from ..models.academic import Enrollment, Course, GradingPeriod, AcademicYear
from ..models.student import numeric_to_gpa, GPA_SCALE
from datetime import datetime


# ─── Weights ──────────────────────────────────────────────────────────────────

# EG default: 3 semesters of equal weight
DEFAULT_SEMESTER_WEIGHTS = {
    1: 0.333,
    2: 0.333,
    3: 0.334,
}

# Passing threshold (EG standard)
PASS_THRESHOLD   = 5.0
RECOVERY_MINIMUM = 4.0  # Below this: no recovery exam, straight retention


# ─── Final Grade Computation ──────────────────────────────────────────────────

def compute_final_grade(enrollment_id: int, course_id: int) -> dict:
    """
    Compute the final annual grade for a student's course within an enrollment.
    Returns a dict with final_score, final_letter, gpa_points, credits_earned,
    is_passing, recovery_eligible.
    """
    grades = (
        Grade.query
        .join(GradingPeriod)
        .filter(
            Grade.enrollment_id == enrollment_id,
            Grade.course_id == course_id,
            GradingPeriod.is_recovery == False
        )
        .order_by(GradingPeriod.sequence)
        .all()
    )

    if not grades:
        return None

    weighted_sum  = 0.0
    total_weight  = 0.0

    for grade in grades:
        if grade.score is not None and grade.grading_period:
            w = grade.grading_period.weight or (1.0 / len(grades))
            weighted_sum  += grade.score * w
            total_weight  += w

    if total_weight == 0:
        return None

    final_score = round(weighted_sum / total_weight, 2)
    gpa, letter, eg_label = numeric_to_gpa(final_score)

    # Determine credit eligibility (US Carnegie unit)
    course = Course.query.get(course_id)
    credits = course.credit_hours if (final_score >= PASS_THRESHOLD and course) else 0.0

    return {
        'final_score':       final_score,
        'final_letter':      letter,
        'final_gpa_points':  gpa,
        'eg_label':          eg_label,
        'is_passing':        final_score >= PASS_THRESHOLD,
        'recovery_eligible': RECOVERY_MINIMUM <= final_score < PASS_THRESHOLD,
        'credits_earned':    credits,
    }


def apply_final_grade(enrollment_id: int, course_id: int, entered_by: int) -> Grade:
    """
    Compute and persist the final grade record for a course.
    Creates or updates the 'final' period grade entry.
    """
    result = compute_final_grade(enrollment_id, course_id)
    if not result:
        return None

    # Find or create the final-type grading period grade
    final_period = (
        GradingPeriod.query
        .join(AcademicYear)
        .filter(GradingPeriod.period_type == 'final')
        .first()
    )

    if not final_period:
        return None

    grade = Grade.query.filter_by(
        enrollment_id=enrollment_id,
        course_id=course_id,
        grading_period_id=final_period.id
    ).first()

    if not grade:
        grade = Grade(
            enrollment_id=enrollment_id,
            course_id=course_id,
            grading_period_id=final_period.id,
            entered_by=entered_by,
        )
        db.session.add(grade)

    grade.final_score      = result['final_score']
    grade.final_letter     = result['final_letter']
    grade.final_gpa_points = result['final_gpa_points']
    grade.credits_earned   = result['credits_earned']
    grade.is_passing       = result['is_passing']
    grade.score            = result['final_score']
    grade.compute_derived()
    grade.last_modified_by = entered_by
    grade.last_modified_at = datetime.utcnow()

    db.session.commit()
    return grade


# ─── Grade Entry with Audit ───────────────────────────────────────────────────

def enter_grade(enrollment_id: int, course_id: int, grading_period_id: int,
                score: float, entered_by: int,
                classwork_score: float = None, exam_score: float = None,
                teacher_comment: str = None,
                change_reason: str = 'Initial entry') -> Grade:
    """
    Enter or update a grade. If a grade already exists, logs to GradeHistory.
    Raises ValueError if grade is locked without admin override.
    """
    existing = Grade.query.filter_by(
        enrollment_id=enrollment_id,
        course_id=course_id,
        grading_period_id=grading_period_id,
    ).first()

    if existing:
        if existing.is_locked:
            raise ValueError("Grade is locked. Requires school_admin approval to change.")

        # Log the change
        history = GradeHistory(
            grade_id      = existing.id,
            old_score     = existing.score,
            new_score     = score,
            old_letter    = existing.letter_grade,
            new_letter    = None,  # computed below
            change_reason = change_reason,
            changed_by    = entered_by,
        )
        db.session.add(history)

        existing.score            = score
        existing.classwork_score  = classwork_score
        existing.exam_score       = exam_score
        existing.teacher_comment  = teacher_comment
        existing.last_modified_by = entered_by
        existing.last_modified_at = datetime.utcnow()

        if classwork_score and exam_score:
            existing.compute_weighted_score()
        else:
            existing.compute_derived()

        history.new_letter = existing.letter_grade
        db.session.commit()
        return existing

    # New grade entry
    grade = Grade(
        enrollment_id     = enrollment_id,
        course_id         = course_id,
        grading_period_id = grading_period_id,
        score             = score,
        classwork_score   = classwork_score,
        exam_score        = exam_score,
        teacher_comment   = teacher_comment,
        entered_by        = entered_by,
    )

    if classwork_score and exam_score:
        grade.compute_weighted_score()
    else:
        grade.compute_derived()

    db.session.add(grade)
    db.session.commit()
    return grade


# ─── Bulk Grade Entry (Excel-style import) ────────────────────────────────────

def bulk_enter_grades(rows: list, entered_by: int) -> dict:
    """
    Process a list of grade rows from Excel upload or spreadsheet UI.
    Each row: {enrollment_id, course_id, grading_period_id, score,
               classwork_score, exam_score, teacher_comment}
    Returns summary: {success: N, errors: [...]}
    """
    success = 0
    errors  = []

    for i, row in enumerate(rows):
        try:
            enter_grade(
                enrollment_id     = row['enrollment_id'],
                course_id         = row['course_id'],
                grading_period_id = row['grading_period_id'],
                score             = float(row['score']) if row.get('score') else None,
                entered_by        = entered_by,
                classwork_score   = float(row['classwork_score']) if row.get('classwork_score') else None,
                exam_score        = float(row['exam_score']) if row.get('exam_score') else None,
                teacher_comment   = row.get('teacher_comment', ''),
                change_reason     = row.get('change_reason', 'Bulk entry'),
            )
            success += 1
        except Exception as e:
            errors.append({'row': i + 1, 'error': str(e), 'data': row})

    return {'success': success, 'errors': errors, 'total': len(rows)}


# ─── GPA & Class Rank ─────────────────────────────────────────────────────────

def compute_class_rank(enrollment_id: int) -> dict:
    """
    Compute class rank for a student within their grade level and school for the year.
    Returns {rank, class_size, percentile}.
    """
    enrollment = Enrollment.query.get(enrollment_id)
    if not enrollment:
        return None

    # All enrollments in same school, year, grade level
    peers = Enrollment.query.filter_by(
        school_id=enrollment.school_id,
        academic_year_id=enrollment.academic_year_id,
        grade_level=enrollment.grade_level,
        status='active'
    ).all()

    if not peers:
        return None

    # Compute GPA for each peer
    peer_gpas = []
    for peer in peers:
        gpa = peer.gpa_this_year
        peer_gpas.append((peer.id, gpa or 0.0))

    peer_gpas.sort(key=lambda x: x[1], reverse=True)
    class_size = len(peer_gpas)

    rank = next((i + 1 for i, (pid, _) in enumerate(peer_gpas)
                 if pid == enrollment_id), None)

    percentile = round(((class_size - rank) / class_size) * 100, 1) if rank else None

    return {
        'rank':       rank,
        'class_size': class_size,
        'percentile': percentile,
    }


# ─── US Homologation Mapping ──────────────────────────────────────────────────

# Subject category → US transcript label mapping
SUBJECT_HOMOLOGATION = {
    'mathematics':      'Mathematics',
    'science':          'Science',
    'language_arts':    'Language Arts / Spanish',
    'social_studies':   'Social Studies / History',
    'foreign_language': 'Foreign Language',
    'arts':             'Fine Arts',
    'physical_education':'Physical Education',
    'elective':         'Elective',
    'vocational':       'Career & Technical Education',
}

def homologate_transcript(enrollment_ids: list) -> dict:
    """
    Generate a US-equivalent academic summary from a list of enrollment IDs.
    Used on transcripts sent to foreign institutions or universities.
    Returns structured data for PDF rendering.
    """
    us_records = []
    total_credits   = 0.0
    total_gpa_pts   = 0.0
    graded_courses  = 0

    for eid in enrollment_ids:
        enrollment = Enrollment.query.get(eid)
        if not enrollment:
            continue

        year_record = {
            'year':         enrollment.academic_year.label if enrollment.academic_year else 'N/A',
            'grade_level':  enrollment.grade_level,
            'us_grade':     _eg_to_us_grade(enrollment.grade_level, enrollment.education_level),
            'school':       enrollment.school.name if enrollment.school else 'N/A',
            'gpa':          enrollment.gpa_this_year,
            'attendance':   enrollment.attendance_rate,
            'conduct':      enrollment.conduct_grade,
            'courses':      [],
        }

        for grade in enrollment.grades:
            if grade.grading_period and grade.grading_period.period_type == 'final':
                if grade.course:
                    us_cat = SUBJECT_HOMOLOGATION.get(grade.course.category, 'Elective')
                    course_rec = {
                        'course_name':    grade.course.name,
                        'us_equivalent':  grade.course.name_en or grade.course.name,
                        'us_category':    us_cat,
                        'eg_score':       grade.final_score,
                        'letter_grade':   grade.final_letter,
                        'gpa_points':     grade.final_gpa_points,
                        'credit_hours':   grade.credits_earned,
                        'is_honors':      grade.course.is_honors,
                    }
                    year_record['courses'].append(course_rec)

                    if grade.credits_earned:
                        total_credits  += grade.credits_earned
                    if grade.final_gpa_points is not None:
                        total_gpa_pts  += grade.final_gpa_points
                        graded_courses += 1

        us_records.append(year_record)

    cumulative_gpa = round(total_gpa_pts / graded_courses, 2) if graded_courses else None

    return {
        'us_records':     us_records,
        'total_credits':  round(total_credits, 2),
        'cumulative_gpa': cumulative_gpa,
        'gpa_scale':      '4.0',
    }


def _eg_to_us_grade(grade_level: str, education_level: str) -> str:
    """Map EG grade/level to US grade equivalent."""
    level_map = {
        'kindergarten': 'K',
        'primary':      {'1':'1st','2':'2nd','3':'3rd','4':'4th','5':'5th','6':'6th'},
        'lower_sec':    {'7':'7th','8':'8th','9':'9th'},
        'upper_sec':    {'10':'10th (Sophomore)','11':'11th (Junior)','12':'12th (Senior)'},
    }
    mapping = level_map.get(education_level, {})
    if isinstance(mapping, dict):
        return mapping.get(str(grade_level), grade_level)
    return mapping
