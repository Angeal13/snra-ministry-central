#!/usr/bin/env python3
# ministry_central/scripts/create_superadmin.py
# Run once after setup: python scripts/create_superadmin.py
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.models.database import db
from app.models.user import User
from app.models.zone import Zone

app = create_app('production')

with app.app_context():
    print("=== SNRA — Create Super Admin ===")
    username  = input("Username: ").strip()
    email     = input("Email: ").strip()
    full_name = input("Full Name: ").strip()
    password  = input("Password (min 8 chars): ").strip()

    if len(password) < 8:
        print("Password too short."); sys.exit(1)

    if User.query.filter_by(username=username).first():
        print("Username already exists."); sys.exit(1)

    bio_zone = Zone.query.filter_by(code='BIO').first()

    user = User(
        username  = username,
        email     = email,
        full_name = full_name,
        role      = 'super_admin',
        zone_id   = bio_zone.id if bio_zone else None,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    print(f"\nSuper admin '{username}' created successfully.")
    print("Login at: http://192.168.1.10/api/auth/login")
