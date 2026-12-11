import logging
import os
import secrets
from logging.handlers import RotatingFileHandler

from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate, stamp, upgrade
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import event, inspect
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.exceptions import HTTPException

from config import Config

db = SQLAlchemy()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address)
migrate = Migrate()
MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "migrations")


def create_app(config=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config)
    _check_secret_key(app)
    if app.config["TRUSTED_PROXIES"]:
        # Sem isso, atrás de um proxy todos os visitantes teriam o IP do proxy e dividiriam o mesmo limite.
        n = app.config["TRUSTED_PROXIES"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=n)

    os.makedirs(app.instance_path, exist_ok=True)
    _setup_logging(app)

    db.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR)

    from .routes.api import bp as api_bp
    from .routes.documents import bp as documents_bp
    from .routes.main import bp as main_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(documents_bp)
    _register_errors(app)

    with app.app_context():
        if db.engine.dialect.name == "sqlite":
            event.listen(db.engine, "connect", _sqlite_pragmas)
        from . import models  # noqa: F401
        from .services.documents import fail_interrupted
        _migrate_db()
        fail_interrupted()

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Content-Security-Policy", CSP)
        return resp

    return app


# Tudo é servido pelo próprio Linguo: nada de scripts de terceiros nem inline.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")


PLACEHOLDER_KEYS = {"", "troque-por-uma-chave-aleatoria"}


def _check_secret_key(app):
    if app.config.get("SECRET_KEY") not in PLACEHOLDER_KEYS:
        return
    if app.debug or app.testing:
        app.config["SECRET_KEY"] = secrets.token_hex(32)  # só para desenvolvimento
        return
    raise RuntimeError(
        "Defina SECRET_KEY no .env antes de rodar em produção. "
        'Gere uma com: python -c "import secrets; print(secrets.token_hex(32))"'
    )


def _migrate_db():
    # Bancos criados antes das migrações (com create_all) são marcados como já atualizados.
    tables = set(inspect(db.engine).get_table_names())
    if "alembic_version" not in tables and "translations" in tables:
        db.create_all()
        stamp(directory=MIGRATIONS_DIR)
    # shortcut: aplica as migrações ao iniciar; com vários servidores, rode "flask db upgrade" no deploy.
    upgrade(directory=MIGRATIONS_DIR)


def _sqlite_pragmas(conn, _record):
    # WAL deixa a tradução de livros (thread em segundo plano) escrever sem travar quem está lendo.
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


def _setup_logging(app):
    handler = RotatingFileHandler(f"{app.instance_path}/linguo.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.setLevel(logging.WARNING)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def _register_errors(app):
    def wants_json():
        return request.path.startswith("/api/")

    @app.errorhandler(CSRFError)
    def csrf_error(e):
        return jsonify(error="Sessão expirada. Recarregue a página e tente novamente."), 400

    @app.errorhandler(413)
    def too_large(e):
        return jsonify(error=f"Arquivo grande demais. O limite é {app.config['MAX_DOC_MB']} MB."), 413

    @app.errorhandler(429)
    def too_many(e):
        return jsonify(error="Muitas requisições em pouco tempo. Aguarde alguns segundos."), 429

    @app.errorhandler(HTTPException)
    def http_error(e):
        if wants_json():
            return jsonify(error=e.description if e.code < 500 else "Erro interno."), e.code
        return e

    @app.errorhandler(Exception)
    def unhandled(e):
        app.logger.exception("Erro não tratado em %s", request.path)
        if wants_json():
            return jsonify(error="Erro interno. Tente novamente em instantes."), 500
        return "Erro interno", 500
