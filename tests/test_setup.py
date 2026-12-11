"""Inicialização: chave secreta obrigatória e migrações em bancos novos e antigos."""
import sqlite3

import pytest
from sqlalchemy import inspect

from app import create_app, db
from config import Config, TestConfig


def make_config(tmp_path, **attrs):
    return type("Cfg", (Config,), {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'x.db'}", **attrs})


def test_production_requires_secret_key(tmp_path):
    for key in ("", "troque-por-uma-chave-aleatoria"):
        with pytest.raises(RuntimeError, match="SECRET_KEY"):
            create_app(make_config(tmp_path, SECRET_KEY=key))


def test_debug_without_key_still_starts(tmp_path):
    app = create_app(make_config(tmp_path, SECRET_KEY="", DEBUG=True))
    assert len(app.config["SECRET_KEY"]) == 64


def test_new_database_is_migrated(tmp_path):
    app = create_app(make_config(tmp_path, SECRET_KEY="k"))
    with app.app_context():
        tables = set(inspect(db.engine).get_table_names())
    assert {"translations", "favorites", "document_jobs", "alembic_version"} <= tables


def test_legacy_database_is_stamped_without_losing_rows(tmp_path):
    con = sqlite3.connect(tmp_path / "x.db")  # banco antigo, criado com create_all e sem document_jobs
    con.execute("CREATE TABLE translations (id INTEGER PRIMARY KEY, client_id VARCHAR(64), source_text TEXT)")
    con.execute("INSERT INTO translations (client_id, source_text) VALUES ('c', 'olá')")
    con.commit(); con.close()
    app = create_app(make_config(tmp_path, SECRET_KEY="k"))
    with app.app_context():
        assert "document_jobs" in inspect(db.engine).get_table_names()
        assert db.session.execute(db.text("SELECT source_text FROM translations")).scalar() == "olá"
        assert db.session.execute(db.text("SELECT version_num FROM alembic_version")).scalar() == "0001"


def test_trusted_proxy_uses_client_ip(tmp_path):
    app = create_app(make_config(tmp_path, SECRET_KEY="k", TRUSTED_PROXIES=1))
    seen = {}

    @app.get("/_ip")
    def _ip():
        from flask import request
        seen["ip"] = request.remote_addr
        return ""

    app.test_client().get("/_ip", headers={"X-Forwarded-For": "203.0.113.7"}, environ_base={"REMOTE_ADDR": "10.0.0.1"})
    assert seen["ip"] == "203.0.113.7"
