import uuid

from .. import db
from .translation import iso, utcnow


class DocumentJob(db.Model):
    """Tradução de arquivo (livro, documento) processada em segundo plano."""

    __tablename__ = "document_jobs"

    id = db.Column(db.String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    client_id = db.Column(db.String(32), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    fmt = db.Column(db.String(8), nullable=False)
    source_lang = db.Column(db.String(16), nullable=False)
    target_lang = db.Column(db.String(16), nullable=False)
    status = db.Column(db.String(12), nullable=False, default="queued")  # queued | running | done | error
    progress = db.Column(db.Integer, nullable=False, default=0)
    chars = db.Column(db.Integer, nullable=False, default=0)
    error = db.Column(db.Text)
    output_name = db.Column(db.String(255))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    finished_at = db.Column(db.DateTime(timezone=True))

    def to_dict(self):
        return {
            "id": self.id,
            "filename": self.filename,
            "format": self.fmt,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "status": self.status,
            "progress": self.progress,
            "chars": self.chars,
            "error": self.error,
            "output_name": self.output_name,
            "created_at": iso(self.created_at),
        }
