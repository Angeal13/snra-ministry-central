# app/models/zone.py
from datetime import datetime
from .database import db


class Zone(db.Model):
    """
    Geographic administrative zone within Equatorial Guinea.
    Current zones: Bioko (BIO), Río Muni (RMU), Annobón (ANN).
    Each zone operates a local node that syncs to this central registry.
    """
    __tablename__ = 'zones'

    id            = db.Column(db.Integer, primary_key=True)
    code          = db.Column(db.String(10), unique=True, nullable=False)   # e.g. BIO, RMU, ANN
    name          = db.Column(db.String(100), nullable=False)               # e.g. Bioko, Río Muni
    capital       = db.Column(db.String(100))                               # e.g. Malabo, Bata
    is_ministry   = db.Column(db.Boolean, default=False)                    # True = Malabo/HQ zone
    sync_endpoint = db.Column(db.String(255))                               # URL of zone node API
    api_key_hash  = db.Column(db.String(255))                               # Hashed API key for sync auth
                                                                            # [SECURITY PARTNER]: replace with
                                                                            # proper key management (vault/HSM)
    last_sync_at  = db.Column(db.DateTime)
    is_active     = db.Column(db.Boolean, default=True)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    schools  = db.relationship('School', back_populates='zone', lazy='dynamic')
    users    = db.relationship('User', back_populates='zone', lazy='dynamic')
    students = db.relationship('Student', back_populates='zone', lazy='dynamic')

    def __repr__(self):
        return f'<Zone {self.code}: {self.name}>'

    def to_dict(self):
        return {
            'id':           self.id,
            'code':         self.code,
            'name':         self.name,
            'capital':      self.capital,
            'is_ministry':  self.is_ministry,
            'last_sync_at': self.last_sync_at.isoformat() if self.last_sync_at else None,
            'is_active':    self.is_active,
        }
