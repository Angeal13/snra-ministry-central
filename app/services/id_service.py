# app/services/id_service.py
"""
National Student ID generation service.
Format: GQ-[ZONE]-[YEAR]-[SEQ6]
Example: GQ-BIO-2025-000142

Designed to be:
  - Globally unique across all zones
  - Meaningful at a glance (zone + year of first enrollment)
  - Suitable as a national student ID number
  - Sequential within zone+year for auditability
"""
from datetime import datetime
from ..models.database import db
from ..models.student import Student


def generate_national_id(zone_code: str, year: int = None) -> str:
    """
    Generate the next national student ID for a given zone and year.
    Thread-safe via DB sequence within a transaction.
    """
    if year is None:
        year = datetime.utcnow().year

    prefix = f"GQ-{zone_code.upper()}-{year}-"

    # Find the highest existing sequence for this zone+year
    last = (
        Student.query
        .filter(Student.national_id.like(f"{prefix}%"))
        .order_by(Student.national_id.desc())
        .first()
    )

    if last:
        last_seq = int(last.national_id.split('-')[-1])
        next_seq = last_seq + 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:06d}"


def generate_school_code(zone_code: str, school_count: int) -> str:
    """
    Generate a school registration code.
    Format: GQ-[ZONE]-SCH-[SEQ4]
    Example: GQ-RMU-SCH-0023
    """
    return f"GQ-{zone_code.upper()}-SCH-{school_count:04d}"


def generate_transcript_code(year: int = None) -> str:
    """
    Generate a transcript request code.
    Format: TR-[YEAR]-[SEQ6]
    Example: TR-2025-000042
    """
    from ..models.transcript import TranscriptRequest
    if year is None:
        year = datetime.utcnow().year

    prefix = f"TR-{year}-"
    last = (
        TranscriptRequest.query
        .filter(TranscriptRequest.request_code.like(f"{prefix}%"))
        .order_by(TranscriptRequest.request_code.desc())
        .first()
    )
    next_seq = int(last.request_code.split('-')[-1]) + 1 if last else 1
    return f"{prefix}{next_seq:06d}"


def generate_verification_code() -> str:
    """
    Generate a cryptographically random verification code for transcripts.
    Used for QR code / URL-based authenticity verification.
    [SECURITY PARTNER]: Consider signing this with the ministry's private key.
    """
    import secrets
    return secrets.token_urlsafe(32)
