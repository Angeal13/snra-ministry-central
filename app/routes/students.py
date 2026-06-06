# app/routes/students.py
from flask import Blueprint, request, jsonify, g, send_file
from ..services.auth_service import login_required, role_required
from ..services.id_service import generate_national_id
from ..services.photo_service import save_student_photo, get_photo_path
from ..models.student import Student
from ..models.zone import Zone
from ..models.database import db
from datetime import datetime

students_bp = Blueprint('students', __name__, url_prefix='/api/students')


@students_bp.route('', methods=['POST'])
@role_required('school_admin')
def register_student():
    """Register a new student in the national registry."""
    data = request.get_json()
    required = ['first_name', 'last_name', 'date_of_birth', 'zone_id']
    for f in required:
        if not data.get(f):
            return jsonify({'error': f'{f} is required'}), 400

    zone = Zone.query.get(data['zone_id'])
    if not zone:
        return jsonify({'error': 'Zone not found'}), 404

    if not g.current_user.can_access_zone(zone.id):
        return jsonify({'error': 'Access denied to this zone'}), 403

    try:
        dob = datetime.strptime(data['date_of_birth'], '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'error': 'date_of_birth must be YYYY-MM-DD'}), 400

    national_id = generate_national_id(zone.code)

    student = Student(
        national_id   = national_id,
        first_name    = data['first_name'].strip(),
        last_name     = data['last_name'].strip(),
        middle_name   = data.get('middle_name', '').strip() or None,
        date_of_birth = dob,
        gender        = data.get('gender'),
        nationality   = data.get('nationality', 'Equatoguinean'),
        birth_place   = data.get('birth_place'),
        guardian_name = data.get('guardian_name'),
        guardian_phone= data.get('guardian_phone'),
        guardian_email= data.get('guardian_email'),
        home_address  = data.get('home_address'),
        zone_id       = zone.id,
        has_iep       = data.get('has_iep', False),
        iep_notes     = data.get('iep_notes'),
        registered_by = g.current_user.id,
    )
    db.session.add(student)
    db.session.commit()
    return jsonify(student.to_dict()), 201


@students_bp.route('/<int:student_id>', methods=['GET'])
@login_required
def get_student(student_id):
    """Get student record. Client role can only view if authenticated with matching national_id."""
    student = Student.query.get_or_404(student_id)

    # Clients can only look up their own record
    if g.current_user.role == 'client':
        # [SECURITY PARTNER]: implement student→user linkage for client self-lookup
        return jsonify({'error': 'Access denied'}), 403

    return jsonify(student.to_dict(include_photo=True)), 200


@students_bp.route('/lookup', methods=['GET'])
@role_required('staff')
def lookup_student():
    """
    Look up a student by name + DOB or by national_id.
    Used by receiving schools during transfer verification.
    """
    national_id = request.args.get('national_id')
    first_name  = request.args.get('first_name')
    last_name   = request.args.get('last_name')
    dob         = request.args.get('date_of_birth')

    if national_id:
        student = Student.query.filter_by(national_id=national_id.upper()).first()
        if not student:
            return jsonify({'error': 'Student not found'}), 404
        return jsonify(student.to_dict(include_photo=True)), 200

    if first_name and last_name and dob:
        try:
            dob_date = datetime.strptime(dob, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date_of_birth must be YYYY-MM-DD'}), 400

        students = Student.query.filter_by(
            first_name    = first_name.strip(),
            last_name     = last_name.strip(),
            date_of_birth = dob_date,
        ).all()
        return jsonify([s.to_dict(include_photo=True) for s in students]), 200

    return jsonify({'error': 'Provide national_id OR (first_name + last_name + date_of_birth)'}), 400


@students_bp.route('/<int:student_id>/photo', methods=['POST'])
@role_required('school_admin')
def upload_photo(student_id):
    """Upload or replace a student's profile photo."""
    student = Student.query.get_or_404(student_id)
    if not g.current_user.can_access_zone(student.zone_id):
        return jsonify({'error': 'Access denied'}), 403

    if 'photo' not in request.files:
        return jsonify({'error': 'No photo file provided'}), 400

    file = request.files['photo']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    try:
        result = save_student_photo(file.stream, student.national_id, file.filename)
        student.photo_path = result['photo_path']
        db.session.commit()
        return jsonify({
            'message': 'Photo uploaded successfully',
            'hash':    result['hash'],
        }), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@students_bp.route('/<int:student_id>/photo', methods=['GET'])
@login_required
def get_photo(student_id):
    """Serve student photo (authenticated endpoint)."""
    student   = Student.query.get_or_404(student_id)
    thumb     = request.args.get('thumb', 'false').lower() == 'true'
    photo_path = get_photo_path(student.national_id, thumb=thumb)

    if not photo_path:
        return jsonify({'error': 'No photo on file'}), 404

    return send_file(photo_path, mimetype='image/jpeg')


@students_bp.route('/<int:student_id>', methods=['PUT'])
@role_required('school_admin')
def update_student(student_id):
    """Update non-identifying student information."""
    student = Student.query.get_or_404(student_id)
    if not g.current_user.can_access_zone(student.zone_id):
        return jsonify({'error': 'Access denied'}), 403

    data = request.get_json()
    # Immutable: national_id, date_of_birth, zone_id (cannot change identity)
    allowed = ['middle_name', 'gender', 'nationality', 'birth_place',
               'guardian_name', 'guardian_phone', 'guardian_email',
               'home_address', 'has_iep', 'iep_notes']

    for field in allowed:
        if field in data:
            setattr(student, field, data[field])

    db.session.commit()
    return jsonify(student.to_dict()), 200


@students_bp.route('', methods=['GET'])
@role_required('staff')
def list_students():
    """List students. Scoped by zone."""
    user    = g.current_user
    zone_id = request.args.get('zone_id', type=int)
    page    = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 50, type=int), 200)

    query = Student.query.filter_by(is_active=True)

    if not user.has_role('super_admin'):
        query = query.filter_by(zone_id=user.zone_id)
    elif zone_id:
        query = query.filter_by(zone_id=zone_id)

    result = query.paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        'students': [s.to_dict() for s in result.items],
        'total':    result.total,
        'page':     result.page,
        'pages':    result.pages,
    }), 200
