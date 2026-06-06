# tests/test_smoke.py
"""
SNRA Ministry Central — smoke tests.
Run against a live server: make test
Or standalone: pytest tests/ -v
"""
import os
import pytest
import requests

BASE = os.environ.get('TEST_BASE_URL', 'http://localhost')


def test_health():
    """Server is up and responding."""
    r = requests.get(f"{BASE}/health", timeout=5)
    assert r.status_code == 200
    data = r.json()
    assert data['status'] == 'ok'
    assert 'service' in data


def test_login_invalid():
    """Invalid credentials return 401."""
    r = requests.post(f"{BASE}/api/auth/login",
                      json={'username': 'nobody', 'password': 'wrongpass'})
    assert r.status_code == 401


def test_students_requires_auth():
    """Student endpoints require authentication."""
    r = requests.get(f"{BASE}/api/students/lookup")
    assert r.status_code == 401


def test_grades_requires_auth():
    """Grade endpoints require authentication."""
    r = requests.post(f"{BASE}/api/grades", json={})
    assert r.status_code == 401


def test_transcript_verify_not_found():
    """Transcript verification returns 404 for unknown code."""
    r = requests.get(f"{BASE}/api/transcripts/verify/INVALID_CODE_123")
    assert r.status_code == 404


def test_sync_requires_zone_auth():
    """Sync push requires zone credentials."""
    r = requests.post(f"{BASE}/api/sync/push", json={})
    assert r.status_code == 401


def test_login_and_me(admin_token):
    """Login returns token; /me returns user profile."""
    if not admin_token:
        pytest.skip("TEST_ADMIN_USER and TEST_ADMIN_PASS not set in environment")
    r = requests.get(f"{BASE}/api/auth/me",
                     headers={'Authorization': f'Bearer {admin_token}'})
    assert r.status_code == 200
    data = r.json()
    assert 'username' in data
    assert data['role'] in ('super_admin', 'zone_admin', 'grade_staff', 'school_viewer')


@pytest.fixture(scope='session')
def admin_token():
    username = os.environ.get('TEST_ADMIN_USER')
    password = os.environ.get('TEST_ADMIN_PASS')
    if not username or not password:
        return None
    r = requests.post(f"{BASE}/api/auth/login",
                      json={'username': username, 'password': password})
    if r.status_code == 200:
        return r.json().get('token')
    return None
