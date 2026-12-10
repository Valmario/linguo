"""Fixtures compartilhadas: só o HTTP do provedor é simulado."""
import pytest

from app import create_app, db
from app.services import translator as tr
from config import TestConfig


class FakeResponse:
    def __init__(self, status, data):
        self.status_code, self._data, self.text = status, data, str(data)
        self.ok = status < 400

    def json(self):
        return self._data


def google_stub(method, url, **kw):
    """Imita as respostas documentadas da Google Cloud Translation v2."""
    body = kw.get("json") or {}
    if url.endswith("/languages"):
        return FakeResponse(200, {"data": {"languages": [
            {"language": "pt", "name": "Português"}, {"language": "en", "name": "Inglês"},
            {"language": "ja", "name": "Japonês"}]}})
    if url.endswith("/detect"):
        return FakeResponse(200, {"data": {"detections": [[{"language": "en", "confidence": 0.98}]]}})
    qs = body["q"] if isinstance(body["q"], list) else [body["q"]]
    if "boom" in qs:
        return FakeResponse(403, {"error": "bad key"})
    out = [{"translatedText": f"[{body['target']}] {q}",
            **({} if "source" in body else {"detectedSourceLanguage": "en"})} for q in qs]
    return FakeResponse(200, {"data": {"translations": out}})


@pytest.fixture
def client(monkeypatch, tmp_path):
    class Cfg(TestConfig):
        GOOGLE_API_KEY = "test-key"
        # Arquivo real: com :memory: as threads de documentos dividiriam uma única conexão.
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'test.db'}"
    tr._instance = None
    tr._languages_cache.update(data=None, at=0)
    app = create_app(Cfg)
    monkeypatch.setattr(tr.GoogleTranslator, "_request", _fake_request)
    with app.test_client() as c:
        yield c
    with app.app_context():
        db.drop_all()


def _fake_request(self, method, url, **kw):
    resp = google_stub(method, url, **kw)
    if resp.ok:
        return resp.json()
    raise tr.TranslationError("Credenciais do serviço de tradução inválidas.")
