# app/__init__.py
from flask import Flask
from flask_cors import CORS
from .models.database import db
from .config import get_config


def create_app(config_name: str = 'development') -> Flask:
    app = Flask(__name__, static_folder='../static')
    app.config.from_object(get_config(config_name))

    # Extensions
    db.init_app(app)
    CORS(app, origins=app.config.get('CORS_ORIGINS', '*'))
    # [SECURITY PARTNER]: restrict CORS_ORIGINS in production to known zone node IPs

    # Register blueprints
    from .routes.auth        import auth_bp
    from .routes.students    import students_bp
    from .routes.grades      import grades_bp
    from .routes.transcripts import transcripts_bp
    from .routes.sync        import sync_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(grades_bp)
    app.register_blueprint(transcripts_bp)
    app.register_blueprint(sync_bp)

    # Health check
    @app.route('/health')
    def health():
        return {'status': 'ok', 'service': 'SNRA Ministry Central'}, 200

    # Create tables on first run
    with app.app_context():
        db.create_all()
        _seed_defaults()

    return app


def _seed_defaults():
    """Seed essential default data if not present."""
    from .models.zone import Zone
    from .models.academic import AcademicYear, GradingPeriod
    from datetime import date

    # Zones
    zones_data = [
        {'code': 'BIO', 'name': 'Bioko',     'capital': 'Malabo', 'is_ministry': True},
        {'code': 'RMU', 'name': 'Río Muni',  'capital': 'Bata',   'is_ministry': False},
        {'code': 'ANN', 'name': 'Annobón',   'capital': 'Palé',   'is_ministry': False},
    ]
    for z in zones_data:
        if not Zone.query.filter_by(code=z['code']).first():
            zone = Zone(**z)
            db.session.add(zone)

    # Current academic year
    current_year = '2024-2025'
    if not AcademicYear.query.filter_by(label=current_year).first():
        ay = AcademicYear(
            label      = current_year,
            start_date = date(2024, 9, 1),
            end_date   = date(2025, 6, 30),
            is_current = True,
        )
        db.session.add(ay)
        db.session.flush()

        # Grading periods
        periods = [
            {'label': '1st Semester',        'period_type': 'semester',      'sequence': 1, 'weight': 0.333,
             'start_date': date(2024,9,1),   'end_date': date(2024,12,20)},
            {'label': '2nd Semester',        'period_type': 'semester',      'sequence': 2, 'weight': 0.333,
             'start_date': date(2025,1,8),   'end_date': date(2025,3,28)},
            {'label': '3rd Semester',        'period_type': 'semester',      'sequence': 3, 'weight': 0.334,
             'start_date': date(2025,4,7),   'end_date': date(2025,6,13)},
            {'label': 'June Recovery',       'period_type': 'recovery_june', 'sequence': 4, 'weight': 0.0,
             'start_date': date(2025,6,16),  'end_date': date(2025,6,27),  'is_recovery': True},
            {'label': 'September Recovery',  'period_type': 'recovery_sept', 'sequence': 5, 'weight': 0.0,
             'start_date': date(2025,9,1),   'end_date': date(2025,9,12),  'is_recovery': True},
            {'label': 'Final',               'period_type': 'final',         'sequence': 6, 'weight': 0.0},
        ]
        for p in periods:
            period = GradingPeriod(academic_year_id=ay.id, **p)
            db.session.add(period)

    db.session.commit()
