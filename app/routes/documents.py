from flask import Blueprint, abort, current_app, jsonify, request, send_file

from .. import db, limiter
from ..models import DocumentJob
from ..services import documents
from .api import clean_lang, client_id

bp = Blueprint("documents", __name__, url_prefix="/api/documents")

MAX_ACTIVE_PER_CLIENT = 3


def get_job(job_id):
    return DocumentJob.query.filter_by(id=job_id, client_id=client_id()).first_or_404("Tarefa não encontrada.")


@bp.post("")
@limiter.limit(lambda: current_app.config["RATELIMIT_DOCUMENTS"])
def upload():
    file = request.files.get("file")
    if not file or not file.filename:
        abort(400, "Selecione um arquivo.")
    fmt = documents.detect_format(file.filename)
    if not fmt:
        abort(400, "Formato não suportado. Use TXT, DOCX, PDF, EPUB ou HTML.")
    source = clean_lang(request.form.get("source"), allow_auto=True) or "auto"
    target = clean_lang(request.form.get("target"))
    if source != "auto" and source.split("-")[0] == target.split("-")[0]:
        abort(400, "Escolha idiomas de origem e destino diferentes.")

    cid = client_id()
    active = DocumentJob.query.filter(DocumentJob.client_id == cid,
                                      DocumentJob.status.in_(["queued", "running"])).count()
    if active >= MAX_ACTIVE_PER_CLIENT:
        abort(409, "Aguarde as traduções em andamento terminarem antes de enviar outro arquivo.")

    documents.cleanup_expired()
    name = file.filename.replace("\\", "/").rsplit("/", 1)[-1][:200]
    job = DocumentJob(client_id=cid, filename=name, fmt=fmt, source_lang=source, target_lang=target,
                      output_name=documents.output_name(name, fmt, target))
    db.session.add(job)
    db.session.commit()
    try:
        file.save(documents.job_paths(job.id)[0])
    except OSError:
        current_app.logger.exception("Falha ao gravar upload %s", job.id)
        documents.delete_job(job)
        db.session.commit()
        abort(500)
    documents.submit(job.id)
    return jsonify(job.to_dict()), 202


@bp.get("")
def list_jobs():
    jobs = (DocumentJob.query.filter_by(client_id=client_id())
            .order_by(DocumentJob.created_at.desc()).limit(30).all())
    return jsonify(items=[j.to_dict() for j in jobs], max_mb=current_app.config["MAX_DOC_MB"],
                   max_chars=current_app.config["MAX_DOC_CHARS"])


@bp.get("/<job_id>")
def status(job_id):
    return jsonify(get_job(job_id).to_dict())


@bp.get("/<job_id>/download")
def download(job_id):
    job = get_job(job_id)
    out = documents.job_paths(job.id)[1]
    if job.status != "done" or not out.exists():
        abort(404, "O arquivo traduzido não está disponível.")
    return send_file(out, as_attachment=True, download_name=job.output_name, max_age=0)


@bp.delete("/<job_id>")
def delete(job_id):
    job = get_job(job_id)
    if job.status in ("queued", "running"):
        abort(409, "Aguarde a tradução terminar para excluir.")
    documents.delete_job(job)
    db.session.commit()
    return jsonify(ok=True)
