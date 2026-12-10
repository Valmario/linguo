"""Testes ponta a ponta da API com o HTTP do provedor simulado (só nos testes)."""
import pytest

from app import create_app
from app.services import translator as tr
from config import TestConfig
from conftest import google_stub


def test_languages(client):
    r = client.get("/api/languages")
    assert r.status_code == 200
    assert {l["code"] for l in r.json["target"]} == {"pt", "en", "ja"}


def test_translate_detect_and_history_merge(client):
    r1 = client.post("/api/translate", json={"text": "Hello", "source": "auto", "target": "pt"})
    assert r1.status_code == 200 and r1.json["translated_text"] == "[pt] Hello"
    assert r1.json["detected"] and r1.json["source_lang"] == "en"
    # Continuação da digitação atualiza o mesmo registro.
    r2 = client.post("/api/translate", json={"text": "Hello world", "source": "auto", "target": "pt"})
    assert r2.json["id"] == r1.json["id"]
    h = client.get("/api/history").json
    assert h["total"] == 1 and h["items"][0]["source_text"] == "Hello world"
    assert client.get("/api/history?q=world").json["total"] == 1
    assert client.get("/api/history?q=%25").json["total"] == 0


def test_validation(client):
    assert client.post("/api/translate", json={"text": "", "target": "pt"}).status_code == 400
    assert client.post("/api/translate", json={"text": "x" * 5001, "target": "pt"}).status_code == 400
    assert client.post("/api/translate", json={"text": "oi", "target": "pt;drop"}).status_code == 400
    assert client.post("/api/translate", json={"text": "oi", "source": "pt", "target": "pt"}).status_code == 400
    assert client.post("/api/translate", data="nope").status_code == 400


def test_provider_error_is_reported_not_faked(client):
    r = client.post("/api/translate", json={"text": "boom", "target": "pt"})
    assert r.status_code == 502 and "inválidas" in r.json["error"]


def test_missing_key_returns_503(monkeypatch):
    tr._instance = None
    tr._languages_cache.update(data=None, at=0)
    app = create_app(TestConfig)
    with app.test_client() as c:
        r = c.post("/api/translate", json={"text": "oi", "target": "en"})
        assert r.status_code == 503 and "não configurado" in r.json["error"]


def test_favorites_flow_and_isolation(client):
    t = client.post("/api/translate", json={"text": "Bom dia", "source": "pt", "target": "ja"}).json
    fav = client.post("/api/favorites", json={"translation_id": t["id"]})
    assert fav.status_code == 201
    data = client.get("/api/favorites").json
    assert data["total"] == 1 and data["languages"] == ["ja", "pt"]
    assert client.get("/api/favorites?lang=en").json["total"] == 0
    # Favorito sobrevive à exclusão do histórico.
    assert client.delete(f"/api/history/{t['id']}").status_code == 200
    assert client.get("/api/favorites").json["total"] == 1
    # Favorito sem histórico salvo.
    direct = client.post("/api/favorites", json={"source_text": "a", "translated_text": "b", "source_lang": "pt", "target_lang": "en"})
    assert direct.status_code == 201
    # Outro navegador não enxerga nada.
    client.delete_cookie("session")
    assert client.get("/api/favorites").json["total"] == 0
    assert client.delete(f"/api/favorites/{fav.json['id']}").status_code == 404


def test_save_false_and_clear(client):
    r = client.post("/api/translate", json={"text": "x", "source": "pt", "target": "en", "save": False}).json
    assert r["id"] is None and client.get("/api/history").json["total"] == 0
    client.post("/api/translate", json={"text": "y", "source": "pt", "target": "en"})
    assert client.delete("/api/history").json["deleted"] == 1


def test_google_provider_parsing(monkeypatch):
    """Exercita o GoogleTranslator real (parse + mapeamento de erros) com HTTP simulado."""
    app = create_app(TestConfig)
    with app.app_context():
        g = tr.GoogleTranslator("k", 5)
        monkeypatch.setattr(g.http, "request", lambda m, u, **kw: google_stub(m, u, **kw))
        assert g.translate("Hi", "pt") == {"text": "[pt] Hi", "detected_source": "en"}
        assert g.detect("Hi")["language"] == "en"
        with pytest.raises(tr.TranslationError):
            g.translate("boom", "pt")
