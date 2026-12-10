import re
import threading
import uuid
from datetime import timedelta

from flask import Blueprint, abort, current_app, jsonify, request, session
from sqlalchemy import func, or_

from .. import db, limiter
from ..models import Favorite, Translation
from ..models.translation import utcnow
from ..services.language_detector import detect_language
from ..services import webpage
from ..services.translator import TranslationError, get_translator, supported_languages

bp = Blueprint("api", __name__, url_prefix="/api")

LANG_RE = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{2,4})?$")
MERGE_WINDOW = timedelta(minutes=2)
_slots_lock = threading.Lock()


# ---------- utilitários ----------

def client_id():
    """Visitante anônimo identificado por cookie assinado: cada navegador vê só o próprio histórico."""
    if "cid" not in session:
        session["cid"] = uuid.uuid4().hex
        session.permanent = True
    return session["cid"]


def payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Corpo da requisição deve ser um JSON válido.")
    return data


def clean_text(data):
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        abort(400, "Informe o texto.")
    max_chars = current_app.config["MAX_CHARS"]
    if len(text) > max_chars:
        abort(400, f"O texto excede o limite de {max_chars} caracteres.")
    return text


def clean_lang(value, allow_auto=False):
    value = (value or "").strip().lower()
    if allow_auto and value in ("", "auto"):
        return None
    if not LANG_RE.match(value):
        abort(400, "Código de idioma inválido.")
    return value


def provider_slot():
    """Limita chamadas simultâneas ao provedor para não estourar cota nem segurar workers."""
    ext = current_app.extensions
    with _slots_lock:
        if "linguo_slots" not in ext:
            ext["linguo_slots"] = threading.BoundedSemaphore(current_app.config["MAX_CONCURRENT_REQUESTS"])
    return ext["linguo_slots"]


def call_provider(fn, *args):
    slots = provider_slot()
    if not slots.acquire(timeout=current_app.config["PROVIDER_TIMEOUT"]):
        abort(503, "Servidor ocupado. Tente novamente em instantes.")
    try:
        return fn(*args)
    finally:
        slots.release()


def search_filter(query, *columns):
    q = (request.args.get("q") or "").strip()[:200]
    if not q:
        return query
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    return query.filter(or_(*[c.ilike(like, escape="\\") for c in columns]))


def page_args():
    limit = min(max(request.args.get("limit", 30, type=int), 1), 100)
    offset = max(request.args.get("offset", 0, type=int), 0)
    return limit, offset


@bp.errorhandler(TranslationError)
@bp.errorhandler(webpage.PageError)
def translation_error(e):
    return jsonify(error=e.message), e.status


# ---------- tradução ----------

@bp.post("/translate")
@limiter.limit(lambda: current_app.config["RATELIMIT_TRANSLATE"])
def translate():
    data = payload()
    text = clean_text(data)
    source = clean_lang(data.get("source"), allow_auto=True)
    target = clean_lang(data.get("target"))
    if source and source.split("-")[0] == target.split("-")[0]:
        abort(400, "Escolha idiomas de origem e destino diferentes.")

    result = call_provider(get_translator().translate, text, target, source)
    source_lang = source or (result["detected_source"] or "und").lower()

    response = {
        "id": None,
        "favorite_id": None,
        "translated_text": result["text"],
        "source_lang": source_lang,
        "target_lang": target,
        "detected": source is None,
    }
    if data.get("save", True) is not False:
        entry = save_history(text, result["text"], source_lang, target, source is None)
        response["id"] = entry.id
    return jsonify(response)


def save_history(text, translated, source_lang, target, detected):
    """Digitação contínua gera várias traduções parciais; elas viram um único registro."""
    cid = client_id()
    last = (Translation.query.filter_by(client_id=cid, target_lang=target)
            .order_by(Translation.updated_at.desc()).first())
    if last and not last.favorite and _recent(last) and (
            text.startswith(last.source_text) or last.source_text.startswith(text)):
        entry = last
    else:
        entry = Translation(client_id=cid)
        db.session.add(entry)
    entry.source_text, entry.translated_text = text, translated
    entry.source_lang, entry.target_lang, entry.detected = source_lang, target, detected
    entry.updated_at = utcnow()
    db.session.commit()
    return entry


def _recent(entry):
    updated = entry.updated_at if entry.updated_at.tzinfo else entry.updated_at.replace(tzinfo=utcnow().tzinfo)
    return utcnow() - updated < MERGE_WINDOW


@bp.post("/detect")
@limiter.limit(lambda: current_app.config["RATELIMIT_TRANSLATE"])
def detect():
    text = clean_text(payload())
    return jsonify(call_provider(detect_language, text))


@bp.get("/languages")
def languages():
    data = call_provider(supported_languages)
    return jsonify(provider=current_app.config["TRANSLATION_PROVIDER"], max_chars=current_app.config["MAX_CHARS"], **data)


@bp.post("/webpage")
@limiter.limit(lambda: current_app.config["RATELIMIT_WEBPAGE"])
def translate_webpage():
    data = payload()
    url = data.get("url")
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        abort(400, "Informe o endereço da página.")
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    source = clean_lang(data.get("source"), allow_auto=True)
    target = clean_lang(data.get("target"))

    final_url, html = webpage.fetch(url, current_app.config["PROVIDER_TIMEOUT"])
    title, blocks, truncated = webpage.extract(html, current_app.config["MAX_PAGE_CHARS"])
    if not blocks:
        raise webpage.PageError("Não encontramos texto legível nesta página. Redes sociais e sites que exigem "
                                "login ou JavaScript não podem ser lidos; copie o texto e cole no tradutor.")

    to_translate = [b for b in blocks if b["tag"] != "pre"]  # blocos de código ficam como estão
    texts = ([title] if title else []) + [b["text"] for b in to_translate]
    result = call_provider(get_translator().translate_many, texts, target, source)
    if title:
        title_translated, result = result[0], result[1:]
    for block, translated in zip(to_translate, result):
        block["translated"] = translated
    for block in blocks:
        block.setdefault("translated", block["text"])

    return jsonify(url=final_url, title=title, title_translated=title_translated if title else "",
                   blocks=[{"tag": b["tag"], "original": b["text"], "translated": b["translated"]} for b in blocks],
                   truncated=truncated, target_lang=target)


# ---------- histórico ----------

@bp.get("/history")
def history():
    limit, offset = page_args()
    query = search_filter(Translation.query.filter_by(client_id=client_id()),
                          Translation.source_text, Translation.translated_text)
    total = query.count()
    items = query.order_by(Translation.updated_at.desc()).offset(offset).limit(limit).all()
    return jsonify(items=[t.to_dict() for t in items], total=total)


@bp.delete("/history/<int:item_id>")
def delete_history(item_id):
    entry = Translation.query.filter_by(id=item_id, client_id=client_id()).first_or_404("Registro não encontrado.")
    if entry.favorite:
        entry.favorite.translation_id = None
    db.session.delete(entry)
    db.session.commit()
    return jsonify(ok=True)


@bp.delete("/history")
def clear_history():
    cid = client_id()
    Favorite.query.filter_by(client_id=cid).update({"translation_id": None})
    deleted = Translation.query.filter_by(client_id=cid).delete()
    db.session.commit()
    return jsonify(ok=True, deleted=deleted)


# ---------- favoritos ----------

@bp.get("/favorites")
def favorites():
    limit, offset = page_args()
    cid = client_id()
    query = search_filter(Favorite.query.filter_by(client_id=cid), Favorite.source_text, Favorite.translated_text)
    lang = (request.args.get("lang") or "").strip().lower()
    if lang:
        query = query.filter(or_(Favorite.source_lang == lang, Favorite.target_lang == lang))
    total = query.count()
    items = query.order_by(Favorite.created_at.desc()).offset(offset).limit(limit).all()

    used = db.session.query(Favorite.source_lang, Favorite.target_lang).filter_by(client_id=cid).distinct()
    langs = sorted({code for pair in used for code in pair if code != "und"})
    counts = dict(db.session.query(Favorite.target_lang, func.count()).filter_by(client_id=cid).group_by(Favorite.target_lang))
    return jsonify(items=[f.to_dict() for f in items], total=total, languages=langs, by_target=counts)


@bp.post("/favorites")
def add_favorite():
    """Aceita {translation_id} ou, com o histórico desativado, a própria tradução."""
    data = payload()
    cid = client_id()
    translation_id = data.get("translation_id")

    if translation_id is None:
        fields = {
            "source_text": clean_text({"text": data.get("source_text")}),
            "translated_text": data.get("translated_text"),
            "source_lang": clean_lang(data.get("source_lang")) if data.get("source_lang") != "und" else "und",
            "target_lang": clean_lang(data.get("target_lang")),
        }
        if not isinstance(fields["translated_text"], str) or not fields["translated_text"].strip() \
                or len(fields["translated_text"]) > current_app.config["MAX_CHARS"] * 4:
            abort(400, "Tradução inválida.")
        fav = Favorite(client_id=cid, **fields)
    else:
        if not isinstance(translation_id, int):
            abort(400, "Informe a tradução a favoritar.")
        entry = Translation.query.filter_by(id=translation_id, client_id=cid).first_or_404("Tradução não encontrada.")
        if entry.favorite:
            return jsonify(entry.favorite.to_dict())
        fav = Favorite(client_id=cid, translation_id=entry.id, source_text=entry.source_text,
                       translated_text=entry.translated_text, source_lang=entry.source_lang, target_lang=entry.target_lang)
    db.session.add(fav)
    db.session.commit()
    return jsonify(fav.to_dict()), 201


@bp.delete("/favorites/<int:fav_id>")
def delete_favorite(fav_id):
    fav = Favorite.query.filter_by(id=fav_id, client_id=client_id()).first_or_404("Favorito não encontrado.")
    db.session.delete(fav)
    db.session.commit()
    return jsonify(ok=True)
