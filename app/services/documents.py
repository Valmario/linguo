"""Tradução de arquivos: TXT, DOCX, PDF, EPUB e HTML.

Cada formato extrai os segmentos de texto, chama tr(segmentos) uma única vez
(para o limite de caracteres valer para o arquivo inteiro) e grava o resultado.
"""
import re
import statistics
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from bs4 import BeautifulSoup
from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from flask import current_app
from pypdf import PdfReader

from .. import db
from ..models import DocumentJob
from ..models.translation import utcnow
from .translator import TranslationError, get_translator

BLOCK_TAGS = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "figcaption",
              "td", "th", "dt", "dd", "caption", "summary", "pre", "div", "title"]
SKIP_TAGS = ["script", "style", "noscript", "svg", "math"]
OUTPUT_EXT ={"txt": "txt", "docx": "docx", "pdf": "docx", "epub": "epub", "html": "html"}
EPUB_MAX_UNCOMPRESSED = 200 * 1024 * 1024
EPUB_MAX_ENTRIES = 10000

# shortcut: threads no próprio processo; tarefas não sobrevivem a reinício. Use RQ/Celery com vários servidores.
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="linguo-doc")


class DocumentError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def detect_format(filename):
    ext = Path(filename).suffix.lower().lstrip(".")
    return "html" if ext == "htm" else ext if ext in OUTPUT_EXT else None


def leaf_blocks(root, include=BLOCK_TAGS):
    """Elementos de bloco que não contêm outros blocos: cada um vira um segmento de tradução."""
    return [el for el in root.find_all(include)
            if el.get_text(strip=True) and not el.find(include)
            and el.name != "pre" and not el.find(SKIP_TAGS)]  # código e scripts não se traduzem


# ---------------- Formatos ----------------

def translate_txt(src, out, tr):
    raw = src.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    parts = re.split(r"(\n\s*\n)", text)  # índices pares: parágrafos; ímpares: separadores
    idx = [i for i in range(0, len(parts), 2) if parts[i].strip()]
    for i, t in zip(idx, tr([parts[i] for i in idx])):
        parts[i] = t
    out.write_text("".join(parts), encoding="utf-8")


def _docx_paragraphs(doc):
    seen = set()
    roots = [doc.element.body]
    for section in doc.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer,
                     section.even_page_header, section.even_page_footer):
            if not part.is_linked_to_previous:
                roots.append(part._element)
    for root in roots:
        for p in root.iter(qn("w:p")):
            if id(p) not in seen:
                seen.add(id(p))
                yield Paragraph(p, doc)


def translate_docx(src, out, tr):
    doc = Document(src)
    paras = [p for p in _docx_paragraphs(doc) if p.text.strip() and p._p.xpath(".//w:t")]
    for p, t in zip(paras, tr([p.text for p in paras])):
        # shortcut: o parágrafo herda o estilo do primeiro trecho; negrito/itálico no meio da frase se perde.
        nodes = p._p.xpath(".//w:t")
        nodes[0].text = t
        nodes[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        for node in nodes[1:]:
            node.text = ""
    doc.save(out)


def _pdf_paragraphs(text):
    lines = [l.strip() for l in text.splitlines()]
    lengths = [len(l) for l in lines if l]
    typical = statistics.median(lengths) if lengths else 0
    paras, cur = [], ""
    for line in lines:
        if not line:
            if cur:
                paras.append(cur)
            cur = ""
            continue
        cur = cur[:-1] + line if cur.endswith("-") and line[:1].islower() else f"{cur} {line}".strip()
        # Linha curta terminada em pontuação costuma ser o fim do parágrafo.
        if re.search(r"[.!?:…\"”»)]$", line) and len(line) < typical * 0.8:
            paras.append(cur)
            cur = ""
    return paras + ([cur] if cur else [])


def translate_pdf(src, out, tr):
    reader = PdfReader(src)
    if reader.is_encrypted and not reader.decrypt(""):
        raise DocumentError("O PDF está protegido por senha.")
    pages = [_pdf_paragraphs(page.extract_text() or "") for page in reader.pages]
    flat = [p for page in pages for p in page]
    if not flat:
        raise DocumentError("O PDF não tem texto selecionável (provavelmente é digitalizado).")
    translated = iter(tr(flat))

    # shortcut: o layout do PDF não é reconstruído; o resultado sai em DOCX, página por página.
    doc = Document()
    for n, page in enumerate(pages):
        if n:
            doc.add_page_break()
        for _ in page:
            doc.add_paragraph(next(translated))
    doc.save(out)


def translate_html(src, out, tr, target):
    soup = BeautifulSoup(src.read_bytes(), "lxml")
    blocks = leaf_blocks(soup)
    _replace_blocks(blocks, tr([b.decode_contents() for b in blocks], html=True))
    if soup.html:
        soup.html["lang"] = target
    out.write_text(str(soup), encoding="utf-8")


def translate_epub(src, out, tr, target):
    try:
        zin = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise DocumentError("O arquivo EPUB está corrompido.")
    with zin:
        infos = zin.infolist()
        if len(infos) > EPUB_MAX_ENTRIES or sum(i.file_size for i in infos) > EPUB_MAX_UNCOMPRESSED:
            raise DocumentError("O EPUB é grande demais para ser processado.")
        chapters = {i.filename: BeautifulSoup(zin.read(i), "xml") for i in infos
                    if i.filename.lower().endswith((".xhtml", ".html", ".htm"))}
        if not chapters:
            raise DocumentError("Nenhum capítulo encontrado no EPUB.")
        blocks = [b for soup in chapters.values() for b in leaf_blocks(soup)]
        _replace_blocks(blocks, tr([b.decode_contents() for b in blocks], html=True))

        with zipfile.ZipFile(out, "w") as zout:
            # O EPUB exige "mimetype" como primeiro item, sem compressão.
            zout.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            for info in infos:
                if info.filename == "mimetype" or info.is_dir():
                    continue
                if info.filename in chapters:
                    data = str(chapters[info.filename]).encode("utf-8")
                elif info.filename.lower().endswith(".opf"):
                    data = re.sub(rb"(<dc:language[^>]*>)[^<]*(</dc:language>)",
                                  rb"\g<1>" + target.encode() + rb"\g<2>", zin.read(info))
                else:
                    data = zin.read(info)
                zout.writestr(info.filename, data, compress_type=zipfile.ZIP_DEFLATED)


def _replace_blocks(blocks, translated):
    for block, html in zip(blocks, translated):
        nodes = list(BeautifulSoup(html, "html.parser").contents)
        block.clear()
        for node in nodes:
            block.append(node)


HANDLERS = {
    "txt": lambda s, o, tr, t: translate_txt(s, o, tr),
    "docx": lambda s, o, tr, t: translate_docx(s, o, tr),
    "pdf": lambda s, o, tr, t: translate_pdf(s, o, tr),
    "html": translate_html,
    "epub": translate_epub,
}


# ---------------- Tarefas ----------------

def storage_dir():
    path = Path(current_app.instance_path) / "documents"
    path.mkdir(exist_ok=True)
    return path


def job_paths(job_id):
    base = storage_dir()
    return base / f"{job_id}.in", base / f"{job_id}.out"


def output_name(filename, fmt, target):
    return f"{Path(filename).stem}.{target}.{OUTPUT_EXT[fmt]}"


def submit(job_id):
    _executor.submit(_run, current_app._get_current_object(), job_id)


def _run(app, job_id):
    with app.app_context():
        job = db.session.get(DocumentJob, job_id)
        if job is None:
            return
        src, out = job_paths(job_id)
        job.status = "running"
        db.session.commit()
        try:
            translator = get_translator()
            limit = app.config["MAX_DOC_CHARS"]

            def progress(done, total):
                job.progress = min(99, int(done * 100 / total))
                db.session.commit()

            def tr(texts, html=False):
                if not texts:
                    raise DocumentError("Nenhum texto encontrado no arquivo.")
                job.chars = sum(map(len, texts))
                if job.chars > limit:
                    raise DocumentError(f"O arquivo tem {job.chars:,} caracteres; o limite é {limit:,}.".replace(",", "."))
                db.session.commit()
                source = None if job.source_lang == "auto" else job.source_lang
                return translator.translate_many(texts, job.target_lang, source, html, progress, retries=3)

            HANDLERS[job.fmt](src, out, tr, job.target_lang)
            job.status, job.progress = "done", 100
        except (DocumentError, TranslationError) as e:
            job.status, job.error = "error", e.message
        except Exception:
            app.logger.exception("Falha ao traduzir documento %s", job_id)
            job.status, job.error = "error", "Não foi possível ler este arquivo. Verifique se ele não está corrompido."
        finally:
            src.unlink(missing_ok=True)  # o original não fica guardado
            if job.status != "done":
                out.unlink(missing_ok=True)
            job.finished_at = utcnow()
            db.session.commit()
            db.session.remove()


def delete_job(job):
    for path in job_paths(job.id):
        path.unlink(missing_ok=True)
    db.session.delete(job)


def cleanup_expired():
    cutoff = utcnow() - timedelta(days=current_app.config["DOC_RETENTION_DAYS"])
    for job in DocumentJob.query.filter(DocumentJob.created_at < cutoff, DocumentJob.status.in_(["done", "error"])):
        delete_job(job)
    db.session.commit()


def fail_interrupted():
    """Ao iniciar, tarefas que estavam em andamento morreram com o processo anterior."""
    DocumentJob.query.filter(DocumentJob.status.in_(["queued", "running"])).update(
        {"status": "error", "error": "Interrompido pelo reinício do servidor. Envie o arquivo de novo."})
    db.session.commit()
