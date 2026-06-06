# Changelog

All notable changes to SNRA Ministry Central are documented here.
Format: [Version] — Date — Description

---

## [1.0.0] — 2025-06

### Initial release

- National student registry with zone-scoped IDs (GQ-[ZONE]-[YEAR]-[SEQ])
- Role-based access control: super_admin, zone_admin, grade_staff, school_viewer
- Spanish grading system: 0–10 numeric, three trimesters, June/September recovery
- Grade entry via single API or bulk Excel upload with Spanish column aliases
- Official transcript PDF generation with QR verification code
- Nightly zone node sync (push model, API key authenticated)
- Student profile photo upload with automatic resize and EXIF stripping
- US GPA homologation mapping on transcripts (for international use)
- Immutable grade audit log — every change recorded with reason and user
- Grade locking by grading period — changes after lock require zone_admin approval
- Architecture-aware setup script (x86_64 Ubuntu 22.04)
- Systemd service with auto-restart
- Makefile with install, test, backup, logs commands
- Smoke test suite
