# app/services/auth_service.py
"""
Authentication service.
Uses JWT tokens for API auth.
[SECURITY PARTNER]:
  - Rotate JWT_SECRET_KEY regularly (recommend 90-day rotation)
  - Use RS256 (asymmetric) instead of HS256 for inter-zone API calls
  - Implement token blacklist for logout (Redis recommended)
  - Add brute-force protection (account lockout after N failures)
  - Enable MFA (TOTP) via mfa_service.py stub
"""
import jwt
from datetime import datetime, timedelta
from functools import wraps
from flask import request, jsonify, current_app, g
from ..models.user import User, ROLE_LEVELS


def generate_token(user: User) -> str:
    """Generate a JWT access token for a user."""
    payload = {
        'sub':       user.id,
        'username':  user.username,
        'role':      user.role,
        'zone_id':   user.zone_id,
        'school_id': user.school_id,
        'iat':       datetime.utcnow(),
        'exp':       datetime.utcnow() + timedelta(hours=8),
        # [SECURITY PARTNER]: shorten to 1h and implement refresh tokens
    }
    return jwt.encode(payload, current_app.config['JWT_SECRET_KEY'], algorithm='HS256')


def decode_token(token: str) -> dict:
    """Decode and validate a JWT token."""
    try:
        return jwt.decode(
            token,
            current_app.config['JWT_SECRET_KEY'],
            algorithms=['HS256']
        )
    except jwt.ExpiredSignatureError:
        raise ValueError("Token has expired")
    except jwt.InvalidTokenError as e:
        raise ValueError(f"Invalid token: {e}")


def get_token_from_request() -> str:
    """Extract Bearer token from Authorization header."""
    auth_header = request.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        return auth_header[7:]
    return None


# ─── Decorators ───────────────────────────────────────────────────────────────

def login_required(f):
    """Decorator: requires valid JWT token."""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = get_token_from_request()
        if not token:
            return jsonify({'error': 'Authentication required'}), 401
        try:
            payload = decode_token(token)
        except ValueError as e:
            return jsonify({'error': str(e)}), 401

        user = User.query.get(payload['sub'])
        if not user or not user.is_active:
            return jsonify({'error': 'User not found or inactive'}), 401

        g.current_user = user
        return f(*args, **kwargs)
    return decorated


def role_required(minimum_role: str):
    """Decorator: requires user to have at least minimum_role."""
    def decorator(f):
        @wraps(f)
        @login_required
        def decorated(*args, **kwargs):
            if not g.current_user.has_role(minimum_role):
                return jsonify({
                    'error': f'Access denied. Requires role: {minimum_role}'
                }), 403
            return f(*args, **kwargs)
        return decorated
    return decorator


def zone_scoped(f):
    """
    Decorator: ensures the user can only access data in their own zone.
    super_admin bypasses this restriction.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not hasattr(g, 'current_user'):
            return jsonify({'error': 'Authentication required'}), 401
        user = g.current_user
        zone_id = kwargs.get('zone_id') or request.json.get('zone_id') if request.json else None
        if zone_id and not user.can_access_zone(int(zone_id)):
            return jsonify({'error': 'Access denied to this zone'}), 403
        return f(*args, **kwargs)
    return decorated


def school_scoped(f):
    """
    Decorator: ensures the user can only access data in their school (or zone/national).
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not hasattr(g, 'current_user'):
            return jsonify({'error': 'Authentication required'}), 401
        user = g.current_user
        school_id = kwargs.get('school_id') or (request.json.get('school_id') if request.json else None)
        if school_id and not user.can_access_school(int(school_id)):
            return jsonify({'error': 'Access denied to this school'}), 403
        return f(*args, **kwargs)
    return decorated


# ─── Login logic ──────────────────────────────────────────────────────────────

def authenticate(username: str, password: str) -> dict:
    """
    Validate credentials and return a token.
    Returns {'token': str, 'user': dict} or raises ValueError.
    """
    user = User.query.filter(
        (User.username == username) | (User.email == username)
    ).first()

    if not user or not user.check_password(password):
        # [SECURITY PARTNER]: increment fail counter here; lock after 5 attempts
        raise ValueError("Invalid username or password")

    if not user.is_active:
        raise ValueError("Account is disabled. Contact your administrator.")

    # [SECURITY PARTNER]: if user.mfa_enabled, require TOTP code here before issuing token

    user.last_login_at = datetime.utcnow()
    from ..models.database import db
    db.session.commit()

    token = generate_token(user)
    return {'token': token, 'user': user.to_dict()}
