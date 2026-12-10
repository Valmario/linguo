"""Leitura de páginas web para tradução em modo leitura.

O servidor baixa URLs enviadas por visitantes, então precisa impedir que elas
apontem para a rede interna (SSRF): só http/https nas portas padrão e só IPs públicos.
"""
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


MAX_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 5
STRIP_TAGS = ["script", "style", "noscript", "nav", "footer", "header", "aside", "form", "iframe",
              "svg", "button", "template", "select", "dialog", "menu"]
READ_TAGS = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "figcaption", "dt", "dd", "td", "th", "pre", "div"]
USER_AGENT = "Mozilla/5.0 (compatible; LinguoReader/1.0; +https://github.com/Valmario)"


class PageError(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.message = message
        self.status = status


def check_url(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PageError("Informe um endereço que comece com http:// ou https://.", 400)
    if parts.username or parts.password:
        raise PageError("Endereços com usuário e senha não são aceitos.", 400)
    if parts.port not in (None, 80, 443):
        raise PageError("Só são aceitos sites nas portas padrão (80 e 443).", 400)
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise PageError("Não encontramos esse site. Confira o endereço.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise PageError("Esse endereço aponta para uma rede interna e não pode ser acessado.", 400)
    # shortcut: o DNS pode mudar entre esta checagem e a conexão (DNS rebinding);
    # em produção, bloqueie também o tráfego de saída para redes privadas no firewall.


def fetch(url, timeout):
    """Baixa a página seguindo redirecionamentos, validando cada destino."""
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"})
        return _follow(session, url, timeout)


def _follow(session, url, timeout):
    for _ in range(MAX_REDIRECTS + 1):
        check_url(url)
        try:
            resp = session.get(url, timeout=timeout, stream=True, allow_redirects=False)
        except requests.Timeout:
            raise PageError("O site demorou demais para responder.", 504)
        except requests.RequestException:
            raise PageError("Não foi possível acessar esse site.", 502)
        with resp:
            if resp.is_redirect:
                url = urljoin(url, resp.headers.get("Location", ""))
                continue
            if resp.status_code in (401, 403):
                raise PageError("Esse site exige login ou bloqueia leitores automáticos.")
            if not resp.ok:
                raise PageError(f"O site respondeu com erro ({resp.status_code}).", 502)
            ctype = resp.headers.get("Content-Type", "")
            if "html" not in ctype:
                raise PageError("Esse endereço não é uma página HTML.")
            body = b""
            for chunk in resp.iter_content(64 * 1024):
                body += chunk
                if len(body) > MAX_BYTES:
                    raise PageError("A página é grande demais.")
            return url, body
    raise PageError("Redirecionamentos demais.")


def extract(html, max_chars):
    soup = BeautifulSoup(html, "lxml")
    title = soup.find("meta", property="og:title")
    title = (title.get("content") if title else None) or (soup.title.get_text(strip=True) if soup.title else "")
    for tag in soup(STRIP_TAGS):
        tag.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup

    blocks, total, seen = [], 0, set()
    for el in root.find_all(READ_TAGS):
        if el.find(READ_TAGS):
            continue
        text = el.get_text() if el.name == "pre" else re.sub(r"\s+", " ", el.get_text(" ")).strip()
        if len(text) < 2 or text in seen:
            continue
        if total + len(text) > max_chars:
            return title, blocks, True
        seen.add(text)
        total += len(text)
        blocks.append({"tag": el.name if el.name != "div" else "p", "text": text})
    return title, blocks, False

