# app/services/photo_service.py
"""
Student profile photo management.
[SECURITY PARTNER]:
  - Photos stored outside web root — served via /api/students/<id>/photo (authenticated)
  - Never serve directly from static/
  - In production: move to S3-compatible storage (MinIO for on-prem)
  - Strip EXIF metadata before storing
  - Validate file headers (magic bytes), not just extension
"""
import os
import hashlib
import imghdr
from datetime import datetime
from PIL import Image
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}
MAX_FILE_SIZE_MB   = 5
PHOTO_DIR          = os.environ.get('PHOTO_STORAGE_PATH', 'static/uploads/photos')
THUMBNAIL_SIZE     = (200, 200)   # For ID card / list view
FULLSIZE_MAX       = (800, 800)   # Cap full-size storage


def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def validate_image_bytes(file_stream) -> bool:
    """Validate file is actually an image by checking magic bytes."""
    header = file_stream.read(512)
    file_stream.seek(0)
    img_type = imghdr.what(None, header)
    return img_type in ['jpeg', 'png', 'webp']


def save_student_photo(file_stream, national_id: str, filename: str) -> dict:
    """
    Save a student profile photo.
    Resizes to max dimensions, strips metadata, saves thumbnail.
    Returns {'photo_path': str, 'thumb_path': str, 'hash': str}
    Raises ValueError on invalid file.
    """
    if not allowed_file(filename):
        raise ValueError(f"File type not allowed. Use: {', '.join(ALLOWED_EXTENSIONS)}")

    if not validate_image_bytes(file_stream):
        raise ValueError("File content does not match a valid image format.")

    os.makedirs(PHOTO_DIR, exist_ok=True)
    os.makedirs(os.path.join(PHOTO_DIR, 'thumbs'), exist_ok=True)

    # Sanitize filename: use national ID as base
    safe_base  = secure_filename(national_id.replace('-', '_'))
    ext        = filename.rsplit('.', 1)[1].lower()
    photo_name = f"{safe_base}.{ext}"
    thumb_name = f"{safe_base}_thumb.{ext}"

    photo_path = os.path.join(PHOTO_DIR, photo_name)
    thumb_path = os.path.join(PHOTO_DIR, 'thumbs', thumb_name)

    # Open, strip EXIF, resize
    img = Image.open(file_stream)
    img = img.convert('RGB')  # Normalize to RGB (handles RGBA PNG, CMYK, etc.)

    # Strip EXIF by re-saving without metadata
    # Save full-size (capped)
    img.thumbnail(FULLSIZE_MAX, Image.LANCZOS)
    img.save(photo_path, optimize=True, quality=85)

    # Save thumbnail
    thumb = img.copy()
    thumb.thumbnail(THUMBNAIL_SIZE, Image.LANCZOS)
    thumb.save(thumb_path, optimize=True, quality=80)

    # Compute SHA-256 of stored photo for integrity verification
    with open(photo_path, 'rb') as f:
        file_hash = hashlib.sha256(f.read()).hexdigest()

    return {
        'photo_path': photo_path,
        'thumb_path': thumb_path,
        'hash':       file_hash,
    }


def get_photo_path(national_id: str, thumb: bool = False) -> str:
    """Return the filesystem path for a student's photo."""
    safe_base = secure_filename(national_id.replace('-', '_'))

    # Try common extensions in order
    for ext in ['jpg', 'jpeg', 'png', 'webp']:
        if thumb:
            path = os.path.join(PHOTO_DIR, 'thumbs', f"{safe_base}_thumb.{ext}")
        else:
            path = os.path.join(PHOTO_DIR, f"{safe_base}.{ext}")
        if os.path.exists(path):
            return path

    return None


def delete_student_photo(national_id: str) -> bool:
    """Delete a student's photo and thumbnail."""
    deleted = False
    for ext in ['jpg', 'jpeg', 'png', 'webp']:
        safe_base = secure_filename(national_id.replace('-', '_'))
        for path in [
            os.path.join(PHOTO_DIR, f"{safe_base}.{ext}"),
            os.path.join(PHOTO_DIR, 'thumbs', f"{safe_base}_thumb.{ext}"),
        ]:
            if os.path.exists(path):
                os.remove(path)
                deleted = True
    return deleted
