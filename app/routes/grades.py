# app/routes/grades.py
"""
Grade entry routes.
Supports:
  - Single grade entry (staff)
  - Bulk Excel upload (staff / school_admin)
  - Grade locking (school_admin)
  - Final grade computation
  - Grade history audit view (school_admin+)
"""
from flask import Blueprint, request, jsonify, g
import pandas as pd
from io import BytesIO

from ..services.auth_service import login_required, role_required
from ..services.grade_service import (enter_grade, bulk_enter_grades,
                                       apply_final_grade, compute_class_rank)
from ..models.grade import Grade, GradeHistory
from ..models.academic import Enrollment, Course, GradingPeriod
from ..models.database import db

grades_bp = Blueprint('grades', __name__, url_prefix='/api/grades')


# ─── Single Grade Entry ───────────────────────────────────────────────────────

@grades_bp.route('', methods=['POST'])
@role_required('staff')
def enter_single_grade():
    """Enter or update a single grade."""
    data = request.get_json()
    required = ['enrollment_id', 'course_id', 'grading_period_id']
    for f in required:
        if f not in data:
            return jsonify({'error': f'{f} is required'}), 400

    # Validate staff is assigned to the school of this enrollment
    enrollment = Enrollment.query.get(data['enrollment_id'])
    if not enrollment:
        return jsonify({'error': 'Enrollment not found'}), 404

    user = g.current_user
    if not user.has_role('school_admin') and not user.can_access_school(enrollment.school_id):
        return jsonify({'error': 'Access denied to this enrollment'}), 403

    try:
        grade = enter_grade(
            enrollment_id     = data['enrollment_id'],
            course_id         = data['course_id'],
            grading_period_id = data['grading_period_id'],
            score             = float(data['score']) if data.get('score') is not None else None,
            entered_by        = user.id,
            classwork_score   = float(data['classwork_score']) if data.get('classwork_score') else None,
            exam_score        = float(data['exam_score']) if data.get('exam_score') else None,
            teacher_comment   = data.get('teacher_comment', ''),
            change_reason     = data.get('change_reason', 'Manual entry'),
        )
        return jsonify(grade.to_dict()), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400


# ─── Bulk Excel Upload ────────────────────────────────────────────────────────

@grades_bp.route('/bulk-upload', methods=['POST'])
@role_required('staff')
def bulk_upload_grades():
    """
    Upload an Excel file with grades for multiple students.
    
    Expected columns (flexible — maps common variants):
      enrollment_id | course_id | grading_period_id | score
      [optional]: classwork_score | exam_score | teacher_comment
    
    Returns a summary of successes and errors per row.
    """
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    if not file.filename.endswith(('.xlsx', '.xls', '.csv')):
        return jsonify({'error': 'File must be .xlsx, .xls, or .csv'}), 400

    try:
        if file.filename.endswith('.csv'):
            df = pd.read_csv(file.stream)
        else:
            df = pd.read_excel(BytesIO(file.read()))
    except Exception as e:
        return jsonify({'error': f'Could not parse file: {e}'}), 400

    # Normalize column names
    df.columns = df.columns.str.strip().str.lower().str.replace(' ', '_')

    # Column aliases
    col_map = {
        'enrollment':    'enrollment_id',
        'course':        'course_id',
        'period':        'grading_period_id',
        'grading_period':'grading_period_id',
        'grade':         'score',
        'calificacion':  'score',
        'nota':          'score',
    }
    df.rename(columns=col_map, inplace=True)

    required_cols = ['enrollment_id', 'course_id', 'grading_period_id']
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        return jsonify({
            'error': f'Missing required columns: {missing}',
            'hint':  'Required: enrollment_id, course_id, grading_period_id, score'
        }), 400

    rows = df.where(pd.notnull(df), None).to_dict(orient='records')
    result = bulk_enter_grades(rows, entered_by=g.current_user.id)
    return jsonify(result), 200 if not result['errors'] else 207


@grades_bp.route('/template', methods=['GET'])
@role_required('staff')
def download_grade_template():
    """
    Download a blank Excel template for grade entry.
    Optionally scoped to a specific enrollment batch (school + year + period).
    """
    school_id        = request.args.get('school_id', type=int)
    academic_year_id = request.args.get('academic_year_id', type=int)
    grading_period_id = request.args.get('grading_period_id', type=int)

    rows = []
    if school_id and academic_year_id:
        enrollments = (
            Enrollment.query
            .filter_by(school_id=school_id, academic_year_id=academic_year_id, status='active')
            .all()
        )
        for enrollment in enrollments:
            for course in enrollment.courses:
                rows.append({
                    'enrollment_id':      enrollment.id,
                    'student_national_id': enrollment.student.national_id if enrollment.student else '',
                    'student_name':       enrollment.student.full_name if enrollment.student else '',
                    'course_id':          course.id,
                    'course_name':        course.name,
                    'grading_period_id':  grading_period_id or '',
                    'score':              '',
                    'classwork_score':    '',
                    'exam_score':         '',
                    'teacher_comment':    '',
                })

    if not rows:
        # Blank template
        rows = [{
            'enrollment_id':      '',
            'student_national_id': '',
            'student_name':       '',
            'course_id':          '',
            'course_name':        '',
            'grading_period_id':  '',
            'score':              '',
            'classwork_score':    '',
            'exam_score':         '',
            'teacher_comment':    '',
        }]

    df = pd.DataFrame(rows)
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Grades')

        # Format the sheet
        ws = writer.sheets['Grades']
        ws.column_dimensions['C'].width = 25  # student_name
        ws.column_dimensions['E'].width = 30  # course_name
        ws.column_dimensions['J'].width = 40  # teacher_comment

    buf.seek(0)
    from flask import send_file
    return send_file(
        buf,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='grade_entry_template.xlsx'
    )


# ─── Final Grade Computation ──────────────────────────────────────────────────

@grades_bp.route('/finalize', methods=['POST'])
@role_required('school_admin')
def finalize_grades():
    """
    Compute and store final annual grades for a batch of enrollments.
    Triggered by school_admin when all period grades are entered.
    """
    data = request.get_json()
    school_id        = data.get('school_id')
    academic_year_id = data.get('academic_year_id')

    if not school_id or not academic_year_id:
        return jsonify({'error': 'school_id and academic_year_id required'}), 400

    if not g.current_user.can_access_school(school_id):
        return jsonify({'error': 'Access denied'}), 403

    enrollments = Enrollment.query.filter_by(
        school_id=school_id,
        academic_year_id=academic_year_id,
        status='active'
    ).all()

    results = {'processed': 0, 'errors': []}
    for enrollment in enrollments:
        for course in enrollment.courses:
            try:
                apply_final_grade(enrollment.id, course.id, g.current_user.id)
                results['processed'] += 1
            except Exception as e:
                results['errors'].append({
                    'enrollment_id': enrollment.id,
                    'course_id':     course.id,
                    'error':         str(e),
                })

    return jsonify(results), 200


# ─── Grade Locking ────────────────────────────────────────────────────────────

@grades_bp.route('/lock', methods=['POST'])
@role_required('school_admin')
def lock_grades():
    """
    Lock grades for a grading period at a school.
    After lock, changes require school_admin approval and are logged to GradeHistory.
    """
    data = request.get_json()
    school_id         = data.get('school_id')
    grading_period_id = data.get('grading_period_id')

    if not school_id or not grading_period_id:
        return jsonify({'error': 'school_id and grading_period_id required'}), 400

    if not g.current_user.can_access_school(school_id):
        return jsonify({'error': 'Access denied'}), 403

    grades = (
        Grade.query
        .join(Enrollment)
        .filter(Enrollment.school_id == school_id,
                Grade.grading_period_id == grading_period_id)
        .all()
    )

    count = 0
    for grade in grades:
        if not grade.is_locked:
            grade.is_locked = True
            count += 1

    db.session.commit()
    return jsonify({'locked': count}), 200


# ─── Grade History ────────────────────────────────────────────────────────────

@grades_bp.route('/<int:grade_id>/history', methods=['GET'])
@role_required('school_admin')
def grade_history(grade_id):
    """View full change history for a grade record."""
    grade = Grade.query.get_or_404(grade_id)
    history = GradeHistory.query.filter_by(grade_id=grade_id).order_by(GradeHistory.changed_at).all()
    return jsonify({
        'grade':   grade.to_dict(),
        'history': [h.to_dict() for h in history],
    }), 200


# ─── Enrollment Grade Summary ─────────────────────────────────────────────────

@grades_bp.route('/enrollment/<int:enrollment_id>', methods=['GET'])
@login_required
def enrollment_grades(enrollment_id):
    """Get all grades for an enrollment (student-year-school record)."""
    enrollment = Enrollment.query.get_or_404(enrollment_id)

    if not g.current_user.can_access_school(enrollment.school_id):
        if g.current_user.role != 'client':
            return jsonify({'error': 'Access denied'}), 403

    grades = Grade.query.filter_by(enrollment_id=enrollment_id).all()
    rank   = compute_class_rank(enrollment_id)

    return jsonify({
        'enrollment': enrollment.to_dict(),
        'grades':     [gr.to_dict() for gr in grades],
        'class_rank': rank,
    }), 200
