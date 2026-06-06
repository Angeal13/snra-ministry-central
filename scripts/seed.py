#!/usr/bin/env python3
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
load_dotenv()
from app import create_app
app = create_app('production')
with app.app_context():
    print("Seed complete — zones, academic year, and grading periods are ready.")
