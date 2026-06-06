# config/__init__.py
import os


class BaseConfig:
    SECRET_KEY         = os.environ.get('SECRET_KEY', 'change-this-in-production')
    JWT_SECRET_KEY     = os.environ.get('JWT_SECRET_KEY', 'change-jwt-secret-in-production')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10MB upload limit
    PHOTO_STORAGE_PATH = os.environ.get('PHOTO_STORAGE_PATH', 'static/uploads/photos')
    TRANSCRIPT_STORAGE_PATH = os.environ.get('TRANSCRIPT_STORAGE_PATH', 'static/uploads/transcripts')
    VERIFY_BASE_URL    = os.environ.get('VERIFY_BASE_URL', 'http://192.168.1.10:5000/verify')
    CORS_ORIGINS       = os.environ.get('CORS_ORIGINS', '*')


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL', 'mysql+pymysql://snra_user:snra_pass@localhost/snra_ministry'
    )


class ProductionConfig(BaseConfig):
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL')
    # [SECURITY PARTNER]: enforce HTTPS, set secure cookie flags, enable HSTS


class TestingConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'


CONFIG_MAP = {
    'development': DevelopmentConfig,
    'production':  ProductionConfig,
    'testing':     TestingConfig,
}


def get_config(name: str = 'development'):
    return CONFIG_MAP.get(name, DevelopmentConfig)
