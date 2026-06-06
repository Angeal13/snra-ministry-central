# app/models/sync.py
from datetime import datetime
from .database import db


class SyncLog(db.Model):
    """
    Records every sync event between a zone node and the ministry central.
    Used for audit, troubleshooting, and detecting data divergence.
    [NETWORK ENGINEER]: sync frequency, retry logic, and conflict resolution
    strategy should be configured per zone based on connectivity reliability.
    """
    __tablename__ = 'sync_logs'

    id             = db.Column(db.Integer, primary_key=True)
    zone_id        = db.Column(db.Integer, db.ForeignKey('zones.id'), nullable=False)
    direction      = db.Column(db.String(20))   # push (zone→central) / pull (central→zone)
    status         = db.Column(db.String(20))   # success / partial / failed
    records_sent   = db.Column(db.Integer, default=0)
    records_received = db.Column(db.Integer, default=0)
    conflicts      = db.Column(db.Integer, default=0)
    error_message  = db.Column(db.Text)
    duration_ms    = db.Column(db.Integer)
    synced_at      = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id':               self.id,
            'zone_id':          self.zone_id,
            'direction':        self.direction,
            'status':           self.status,
            'records_sent':     self.records_sent,
            'records_received': self.records_received,
            'conflicts':        self.conflicts,
            'error_message':    self.error_message,
            'duration_ms':      self.duration_ms,
            'synced_at':        self.synced_at.isoformat() if self.synced_at else None,
        }
