from .. import db
from .translation import iso, utcnow


class Favorite(db.Model):
    """Cópia independente da tradução: o favorito sobrevive à exclusão do histórico."""

    __tablename__ = "favorites"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.String(32), nullable=False, index=True)
    translation_id = db.Column(db.Integer, db.ForeignKey("translations.id", ondelete="SET NULL"), unique=True)
    source_text = db.Column(db.Text, nullable=False)
    translated_text = db.Column(db.Text, nullable=False)
    source_lang = db.Column(db.String(16), nullable=False)
    target_lang = db.Column(db.String(16), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    translation = db.relationship("Translation", back_populates="favorite")

    def to_dict(self):
        return {
            "id": self.id,
            "translation_id": self.translation_id,
            "source_text": self.source_text,
            "translated_text": self.translated_text,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "created_at": iso(self.created_at),
            "favorite_id": self.id,
        }
