from datetime import datetime, timezone

from .. import db


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    # SQLite devolve datetime sem fuso; tudo é gravado em UTC.
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


class Translation(db.Model):
    __tablename__ = "translations"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.String(32), nullable=False, index=True)
    source_text = db.Column(db.Text, nullable=False)
    translated_text = db.Column(db.Text, nullable=False)
    source_lang = db.Column(db.String(16), nullable=False)
    target_lang = db.Column(db.String(16), nullable=False)
    detected = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    favorite = db.relationship("Favorite", back_populates="translation", uselist=False)

    def to_dict(self):
        return {
            "id": self.id,
            "source_text": self.source_text,
            "translated_text": self.translated_text,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "detected": self.detected,
            "created_at": iso(self.updated_at),
            "favorite_id": self.favorite.id if self.favorite else None,
        }
