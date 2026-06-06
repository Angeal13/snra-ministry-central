# app/routes/sync.py
"""
Zone ↔ Ministry sync endpoints.
[NETWORK ENGINEER]:
  - These endpoints should be behind a dedicated VPN or mTLS tunnel
  - Rate-limit to zone node IP ranges only (firewall rule, not just API key)
  - Sync schedule: nightly push from zone nodes; real-time for transfer requests
  - Conflict resolution: central wins for read-only fields; zone wins for grade entry
    (zones are authoritative for their own school data)
[SECURITY PARTNER]:
  - API keys must be rotated quarterly
  - All sync traffic must be logged and anomaly-detected
  - Consider mutual TLS (mTLS) instead of API keys for zone auth
"""
from flask import Blueprint, request, jsonify, g, current_app
from ..services.auth_service import login_required, role_required
from ..models.sync import SyncLog
from ..models.zone import Zone
from ..models.student import Student
from ..models.grade import Grade
from ..models.academic import Enrollment
from ..models.database import db
from datetime import datetime
import time
import hashlib

sync_bp = Blueprint('sync', __name__, url_prefix='/api/sync')


def verify_zone_api_key(zone_code: str, api_key: str) -> Zone:
    """
    Verify a zone node's API key.
    [SECURITY PARTNER]: Replace with vault-based key lookup and Argon2 hash comparison.
    """
    zone = Zone.query.filter_by(code=zone_code.upper(), is_active=True).first()
    if not zone:
        return None
    # Compare hashed key
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()
    if zone.api_key_hash and key_hash == zone.api_key_hash:
        return zone
    return None


def zone_auth_required(f):
    """Decorator: authenticate a zone node by API key."""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        zone_code = request.headers.get('X-Zone-Code')
        api_key   = request.headers.get('X-Zone-API-Key')
        if not zone_code or not api_key:
            return jsonify({'error': 'Zone authentication required (X-Zone-Code + X-Zone-API-Key)'}), 401
        zone = verify_zone_api_key(zone_code, api_key)
        if not zone:
            return jsonify({'error': 'Invalid zone credentials'}), 401
        g.sync_zone = zone
        return f(*args, **kwargs)
    return decorated


# ─── Push: Zone → Central ─────────────────────────────────────────────────────

@sync_bp.route('/push', methods=['POST'])
@zone_auth_required
def zone_push():
    """
    Zone node pushes new/updated records to central.
    Payload: { students: [...], grades: [...], enrollments: [...] }
    """
    start_time = time.time()
    zone       = g.sync_zone
    data       = request.get_json()

    sent      = 0
    conflicts = 0
    errors    = []

    # ── Sync Students ──────────────────────────────────────────────────────────
    for s_data in data.get('students', []):
        try:
            existing = Student.query.filter_by(national_id=s_data['national_id']).first()
            if existing:
                # Zone is authoritative for its own students
                # Only update non-identity fields
                for field in ['guardian_name', 'guardian_phone', 'home_address',
                              'photo_path', 'has_iep', 'iep_notes']:
                    if field in s_data:
                        setattr(existing, field, s_data[field])
                conflicts += 1  # counts as a merge, not strict conflict
            else:
                student = Student(
                    national_id   = s_data['national_id'],
                    first_name    = s_data['first_name'],
                    last_name     = s_data['last_name'],
                    middle_name   = s_data.get('middle_name'),
                    date_of_birth = datetime.strptime(s_data['date_of_birth'], '%Y-%m-%d').date(),
                    gender        = s_data.get('gender'),
                    nationality   = s_data.get('nationality', 'Equatoguinean'),
                    zone_id       = zone.id,
                    registered_by = None,
                )
                db.session.add(student)
            sent += 1
        except Exception as e:
            errors.append({'record': s_data.get('national_id', '?'), 'error': str(e)})

    # ── Sync Grades ────────────────────────────────────────────────────────────
    for g_data in data.get('grades', []):
        try:
            existing = Grade.query.get(g_data.get('id'))
            if existing:
                if not existing.is_locked:
                    existing.score         = g_data.get('score', existing.score)
                    existing.final_score   = g_data.get('final_score', existing.final_score)
                    existing.compute_derived()
                    sent += 1
                else:
                    conflicts += 1
            # New grades from zone are trusted as-is (zone is authoritative)
        except Exception as e:
            errors.append({'record': f"grade {g_data.get('id', '?')}", 'error': str(e)})

    db.session.commit()

    duration_ms = int((time.time() - start_time) * 1000)
    log = SyncLog(
        zone_id          = zone.id,
        direction        = 'push',
        status           = 'success' if not errors else 'partial',
        records_sent     = sent,
        records_received = 0,
        conflicts        = conflicts,
        error_message    = str(errors) if errors else None,
        duration_ms      = duration_ms,
    )
    db.session.add(log)
    zone.last_sync_at = datetime.utcnow()
    db.session.commit()

    return jsonify({
        'status':    'success' if not errors else 'partial',
        'processed': sent,
        'conflicts': conflicts,
        'errors':    errors,
        'duration_ms': duration_ms,
    }), 200


# ─── Pull: Zone ← Central ─────────────────────────────────────────────────────

@sync_bp.route('/pull', methods=['GET'])
@zone_auth_required
def zone_pull():
    """
    Zone node pulls records updated at central since last sync.
    Used for: transcript verifications, inter-zone transfer records.
    """
    zone          = g.sync_zone
    since_str     = request.args.get('since')
    student_id    = request.args.get('student_national_id')

    since = None
    if since_str:
        try:
            since = datetime.fromisoformat(since_str)
        except ValueError:
            return jsonify({'error': 'since must be ISO datetime'}), 400

    # If pulling a specific student (transfer lookup)
    if student_id:
        student = Student.query.filter_by(national_id=student_id.upper()).first()
        if not student:
            return jsonify({'found': False}), 200
        enrollments = student.enrollments.all()
        return jsonify({
            'found':       True,
            'student':     student.to_dict(include_photo=False),
            'enrollments': [e.to_dict() for e in enrollments],
        }), 200

    # General pull: all records updated since last sync
    query = Student.query
    if since:
        query = query.filter(Student.updated_at >= since)

    students = query.limit(500).all()  # Batch limit

    return jsonify({
        'students':  [s.to_dict() for s in students],
        'pulled_at': datetime.utcnow().isoformat(),
    }), 200


# ─── Transfer Request (Cross-zone) ────────────────────────────────────────────

@sync_bp.route('/transfer-lookup', methods=['POST'])
@zone_auth_required
def transfer_lookup():
    """
    Receiving zone looks up a student transferring from another zone.
    Returns full academic record for homologation.
    [NETWORK ENGINEER]: This call triggers cross-zone sync if student not in central yet.
    """
    data       = request.get_json()
    national_id = data.get('national_id')
    first_name  = data.get('first_name')
    last_name   = data.get('last_name')
    dob         = data.get('date_of_birth')

    student = None
    if national_id:
        student = Student.query.filter_by(national_id=national_id.upper()).first()
    elif first_name and last_name and dob:
        try:
            dob_date = datetime.strptime(dob, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date_of_birth must be YYYY-MM-DD'}), 400
        student = Student.query.filter_by(
            first_name=first_name, last_name=last_name, date_of_birth=dob_date
        ).first()

    if not student:
        return jsonify({'found': False, 'message': 'Student not found in national registry'}), 200

    enrollments = student.enrollments.order_by('id').all()
    from ..services.grade_service import homologate_transcript
    us_data = homologate_transcript([e.id for e in enrollments])

    return jsonify({
        'found':         True,
        'student':       student.to_dict(include_photo=False),
        'enrollments':   [e.to_dict() for e in enrollments],
        'us_homologation': us_data,
    }), 200


# ─── Sync Status (Ministry Dashboard) ────────────────────────────────────────

@sync_bp.route('/status', methods=['GET'])
@role_required('zone_admin')
def sync_status():
    """View sync health across all zones."""
    zones = Zone.query.filter_by(is_active=True).all()
    result = []
    for zone in zones:
        last_log = SyncLog.query.filter_by(zone_id=zone.id).order_by(SyncLog.synced_at.desc()).first()
        result.append({
            'zone':       zone.to_dict(),
            'last_sync':  last_log.to_dict() if last_log else None,
        })
    return jsonify(result), 200
