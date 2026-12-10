import re
from urllib.parse import urlencode

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, send_from_directory, url_for

bp = Blueprint("main", __name__)

URL_RE = re.compile(r"https?://\S+")


@bp.get("/")
def index():
    cfg = current_app.config
    return render_template("index.html", app_name=cfg["APP_NAME"], version=cfg["APP_VERSION"], max_chars=cfg["MAX_CHARS"])


@bp.get("/share")
def share_target():
    """Destino do "Compartilhar" do celular (app instalado). Texto vai para o tradutor; link sozinho, para Sites."""
    shared = " ".join(filter(None, (request.args.get(k, "").strip() for k in ("title", "text"))))
    link = request.args.get("url", "").strip() or next(iter(URL_RE.findall(shared)), "")
    text = URL_RE.sub("", shared).strip()
    if text:
        params = {"text": text[: current_app.config["MAX_CHARS"]]}
    elif link:
        params = {"mode": "site", "url": link}
    else:
        params = {}
    return redirect(url_for("main.index") + ("?" + urlencode(params) if params else ""))


@bp.get("/manifest.webmanifest")
def manifest():
    icon = lambda size: {"src": url_for("static", filename=f"assets/icon-{size}.png"),  # noqa: E731
                         "sizes": f"{size}x{size}", "type": "image/png"}
    resp = jsonify({
        "name": current_app.config["APP_NAME"],
        "short_name": current_app.config["APP_NAME"],
        "description": "Tradução de textos, documentos e páginas.",
        "lang": "pt-BR",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#f6f7f9",
        "theme_color": "#1b3a8c",
        "icons": [icon(192), icon(512)],
        "share_target": {"action": "/share", "method": "GET",
                         "params": {"title": "title", "text": "text", "url": "url"}},
    })
    resp.mimetype = "application/manifest+json"
    return resp


@bp.get("/sw.js")
def service_worker():
    # Servido na raiz para ter escopo sobre o site inteiro.
    resp = send_from_directory(current_app.static_folder, "js/sw.js", max_age=0)
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp
