"""Documentos, páginas web e atalhos de compartilhamento."""
import io
import time
import zipfile

import pytest
from docx import Document
from lxml import etree

from app.services import documents, webpage


@pytest.fixture(autouse=True)
def tmp_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(documents, "storage_dir", lambda: tmp_path)


def upload(client, name, data, target="pt"):
    return client.post("/api/documents", data={"file": (io.BytesIO(data), name), "target": target, "source": "auto"},
                       content_type="multipart/form-data")


def wait_done(client, job_id):
    for _ in range(100):
        job = client.get(f"/api/documents/{job_id}").json
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.05)
    raise AssertionError("tarefa não terminou")


def translate_file(client, name, data):
    r = upload(client, name, data)
    assert r.status_code == 202, r.json
    job = wait_done(client, r.json["id"])
    assert job["status"] == "done", job
    out = client.get(f"/api/documents/{job['id']}/download")
    assert out.status_code == 200
    return job, out.data


def make_pdf(lines):
    """PDF mínimo com texto real (sem dependências)."""
    content = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF"
    return out.encode()


def make_epub():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container/>')
        z.writestr("OEBPS/content.opf", '<package><metadata><dc:language>en</dc:language></metadata></package>')
        z.writestr("OEBPS/ch1.xhtml", '<?xml version="1.0" encoding="utf-8"?>\n'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Chapter</title></head><body>'
                   '<h1>One</h1><p>Hello <em>world</em><a id="x"/></p><pre>code()</pre></body></html>')
        z.writestr("OEBPS/style.css", "p{}")
    return buf.getvalue()


def test_txt(client):
    job, data = translate_file(client, "notas.txt", "Primeiro parágrafo.\n\nSegundo.".encode())
    assert data.decode() == "[pt] Primeiro parágrafo.\n\n[pt] Segundo."
    assert job["output_name"] == "notas.pt.txt"


def test_docx_keeps_tables(client):
    doc = Document()
    doc.add_heading("Title", 1)
    doc.add_paragraph("Body text")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Cell"
    buf = io.BytesIO()
    doc.save(buf)
    _, data = translate_file(client, "a.docx", buf.getvalue())
    out = Document(io.BytesIO(data))
    assert [p.text for p in out.paragraphs if p.text] == ["[pt] Title", "[pt] Body text"]
    assert out.tables[0].cell(0, 0).text == "[pt] Cell"


def test_pdf_becomes_docx(client):
    job, data = translate_file(client, "livro.pdf", make_pdf(["First line of text that is long", "ends here."]))
    assert job["output_name"] == "livro.pt.docx"
    texts = [p.text for p in Document(io.BytesIO(data)).paragraphs if p.text]
    assert texts and texts[0].startswith("[pt] First line")


def test_epub_structure(client):
    _, data = translate_file(client, "book.epub", make_epub())
    z = zipfile.ZipFile(io.BytesIO(data))
    first = z.infolist()[0]
    assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
    chapter = z.read("OEBPS/ch1.xhtml")
    etree.fromstring(chapter)  # continua XML válido
    assert b"[pt] Hello <em>world</em>" in chapter and b"<pre>code()</pre>" in chapter
    assert b"<title>[pt] Chapter</title>" in chapter
    assert b"<dc:language>pt</dc:language>" in z.read("OEBPS/content.opf")
    assert z.read("OEBPS/style.css") == b"p{}"


def test_document_errors(client):
    assert upload(client, "x.exe", b"MZ").status_code == 400
    job = wait_done(client, upload(client, "scan.pdf", make_pdf([])).json["id"])
    assert job["status"] == "error" and "digitalizado" in job["error"]
    job = wait_done(client, upload(client, "bad.epub", b"not a zip").json["id"])
    assert job["status"] == "error" and "corrompido" in job["error"]
    assert client.get(f"/api/documents/{job['id']}/download").status_code == 404
    assert client.delete(f"/api/documents/{job['id']}").status_code == 200


def test_document_char_limit(client):
    client.application.config["MAX_DOC_CHARS"] = 10
    job = wait_done(client, upload(client, "big.txt", b"x" * 50).json["id"])
    assert job["status"] == "error" and "limite" in job["error"]


def test_documents_are_private(client):
    job_id = upload(client, "a.txt", b"oi").json["id"]
    wait_done(client, job_id)
    client.delete_cookie("session")
    assert client.get(f"/api/documents/{job_id}").status_code == 404
    assert client.get("/api/documents").json["items"] == []


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://10.0.0.5/", "http://169.254.169.254/latest",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "ftp://example.com/", "http://example.com:8080/",
    "http://user:pass@example.com/",
])
def test_ssrf_blocked(url):
    with pytest.raises(webpage.PageError):
        webpage.check_url(url)


def test_webpage_reader(client, monkeypatch):
    html = b"""<html><head><title>News</title><script>evil()</script></head><body>
      <nav><a>Menu</a></nav><article><h1>Big news</h1><p>First   paragraph.</p>
      <ul><li>Item</li></ul><pre>x = 1</pre></article><footer>Copyright</footer></body></html>"""
    monkeypatch.setattr(webpage, "fetch", lambda url, timeout: (url, html))
    r = client.post("/api/webpage", json={"url": "example.com/a", "target": "pt"})
    assert r.status_code == 200, r.json
    d = r.json
    assert d["url"] == "https://example.com/a" and d["title_translated"] == "[pt] News"
    assert [(b["tag"], b["original"], b["translated"]) for b in d["blocks"]] == [
        ("h1", "Big news", "[pt] Big news"), ("p", "First paragraph.", "[pt] First paragraph."),
        ("li", "Item", "[pt] Item"), ("pre", "x = 1", "x = 1")]


def test_webpage_without_text(client, monkeypatch):
    monkeypatch.setattr(webpage, "fetch", lambda url, timeout: (url, b"<html><body><div id=root></div></body></html>"))
    r = client.post("/api/webpage", json={"url": "https://x.com/post/1", "target": "pt"})
    assert r.status_code == 422 and "Redes sociais" in r.json["error"]


def test_share_target_and_manifest(client):
    r = client.get("/share?title=&text=Hello%20there%20https://x.com/p/1")
    assert r.status_code == 302 and r.location.endswith("/?text=Hello+there")
    assert client.get("/share?url=https://blog.com/a").location.endswith("/?mode=site&url=https%3A%2F%2Fblog.com%2Fa")
    m = client.get("/manifest.webmanifest")
    assert m.mimetype == "application/manifest+json" and m.json["share_target"]["action"] == "/share"
    assert client.get("/sw.js").status_code == 200


def test_security_headers(client):
    csp = client.get("/").headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
