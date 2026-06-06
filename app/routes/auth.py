# app/routes/auth.py
from flask import Blueprint, request, jsonify, g
from ..services.auth_service import authenticate, login_required, role_required
from ..models.user import User, ROLES
from ..models.database import db

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')


@auth_bp.route('/login', methods=['POST'])
def login():
    """Authenticate user and return JWT token."""
    data = request.get_json()
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({'error': 'Username and password required'}), 400
    try:
        result = authenticate(data['username'], data['password'])
        return jsonify(result), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 401


@auth_bp.route('/me', methods=['GET'])
@login_required
def me():
    """Return current user profile."""
    return jsonify(g.current_user.to_dict()), 200


@auth_bp.route('/change-password', methods=['POST'])
@login_required
def change_password():
    data = request.get_json()
    old_pw  = data.get('old_password')
    new_pw  = data.get('new_password')
    if not old_pw or not new_pw:
        return jsonify({'error': 'old_password and new_password required'}), 400
    if not g.current_user.check_password(old_pw):
        return jsonify({'error': 'Current password is incorrect'}), 401
    if len(new_pw) < 8:
        return jsonify({'error': 'New password must be at least 8 characters'}), 400
    g.current_user.set_password(new_pw)
    db.session.commit()
    return jsonify({'message': 'Password changed successfully'}), 200


@auth_bp.route('/users', methods=['POST'])
@role_required('zone_admin')
def create_user():
    """Create a new system user. zone_admin can create staff/school_admin in their zone."""
    data     = request.get_json()
    creator  = g.current_user

    required = ['username', 'email', 'password', 'full_name', 'role']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400

    # Role permission check
    if data['role'] not in ROLES:
        return jsonify({'error': f"Invalid role. Options: {ROLES}"}), 400

    from ..models.user import ROLE_LEVELS
    if ROLE_LEVELS.get(data['role'], 0) >= ROLE_LEVELS.get(creator.role, 0):
        return jsonify({'error': 'Cannot create user with equal or higher role than yourself'}), 403

    # Zone scoping
    zone_id   = data.get('zone_id', creator.zone_id)
    school_id = data.get('school_id', None)

    if not creator.has_role('super_admin') and zone_id != creator.zone_id:
        return jsonify({'error': 'Cannot create users in another zone'}), 403

    if User.query.filter((User.username == data['username']) | (User.email == data['email'])).first():
        return jsonify({'error': 'Username or email already exists'}), 409

    user = User(
        username  = data['username'],
        email     = data['email'],
        full_name = data['full_name'],
        role      = data['role'],
        zone_id   = zone_id,
        school_id = school_id,
        phone     = data.get('phone'),
    )
    user.set_password(data['password'])
    db.session.add(user)
    db.session.commit()
    return jsonify(user.to_dict()), 201


@auth_bp.route('/users', methods=['GET'])
@role_required('zone_admin')
def list_users():
    """List users. zone_admin sees own zone; super_admin sees all."""
    user = g.current_user
    if user.has_role('super_admin'):
        users = User.query.all()
    else:
        users = User.query.filter_by(zone_id=user.zone_id).all()
    return jsonify([u.to_dict() for u in users]), 200
