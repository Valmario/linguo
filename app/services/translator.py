"""Camada de provedores de tradução.

Para adicionar um provedor: implemente TranslatorProvider e registre em PROVIDERS.
O resto da aplicação só conhece get_translator() e as exceções abaixo.
"""
import re
import threading
import time
from abc import ABC, abstractmethod

import requests
from flask import current_app


class TranslationError(Exception):
    status = 502

    def __init__(self, message, status=None):
        super().__init__(message)
        self.message = message
        if status:
            self.status = status


class ProviderUnavailable(TranslationError):
    status = 503


SENTENCE_END = re.compile(r"(?<=[.!?。！？])\s+")


class TranslatorProvider(ABC):
    name = "base"
    MAX_SEGMENTS = 50          # segmentos por requisição
    MAX_BATCH_CHARS = 5000     # caracteres por requisição

    def __init__(self, api_key, timeout):
        if not api_key:
            raise ProviderUnavailable("Serviço de tradução não configurado. Defina a chave da API no arquivo .env.")
        self.api_key = api_key
        self.timeout = timeout
        self.http = requests.Session()

    @abstractmethod
    def _translate_batch(self, texts, target, source=None, html=False):
        """Traduz uma lista curta; retorna [{"text": str, "detected_source": str | None}]."""

    def translate(self, text, target, source=None):
        return self._translate_batch([text], target, source)[0]

    def translate_many(self, texts, target, source=None, html=False, on_progress=None, retries=0):
        """Traduz muitos segmentos (documentos, páginas) agrupando dentro dos limites do provedor."""
        pieces, owners = [], []
        for i, text in enumerate(texts):
            parts = [text] if html or len(text) <= self.MAX_BATCH_CHARS else _split_long(text, self.MAX_BATCH_CHARS)
            pieces += parts
            owners += [i] * len(parts)

        out, batch, size = [], [], 0
        for piece in pieces + [None]:
            if piece is None or (batch and (len(batch) >= self.MAX_SEGMENTS or size + len(piece) > self.MAX_BATCH_CHARS)):
                if batch:
                    out += [r["text"] for r in self._batch_with_retry(batch, target, source, html, retries)]
                    if on_progress:
                        on_progress(len(out), len(pieces))
                batch, size = [], 0
            if piece is not None:
                batch.append(piece)
                size += len(piece)

        result = [""] * len(texts)
        for owner, text in zip(owners, out):
            result[owner] = f"{result[owner]} {text}".strip() if result[owner] else text
        return result

    def _batch_with_retry(self, batch, target, source, html, retries):
        for attempt in range(retries + 1):
            try:
                return self._translate_batch(batch, target, source, html)
            except ProviderUnavailable:
                if attempt == retries:
                    raise
                time.sleep(2 ** (attempt + 1))  # cota/instabilidade momentânea: espera e tenta de novo

    @abstractmethod
    def detect(self, text):
        """Retorna {"language": str, "confidence": float | None}."""

    @abstractmethod
    def languages(self):
        """Retorna {"source": [{"code", "name"}], "target": [{"code", "name"}]}."""

    def _request(self, method, url, **kwargs):
        try:
            resp = self.http.request(method, url, timeout=self.timeout, **kwargs)
        except requests.Timeout:
            raise ProviderUnavailable("O serviço de tradução não respondeu a tempo. Tente novamente.")
        except requests.RequestException:
            current_app.logger.warning("%s: falha de conexão", self.name, exc_info=True)
            raise ProviderUnavailable("Não foi possível conectar ao serviço de tradução.")

        if resp.ok:
            return resp.json()

        current_app.logger.warning("%s respondeu %s: %s", self.name, resp.status_code, resp.text[:300])
        if resp.status_code in (401, 403):
            raise TranslationError("Credenciais do serviço de tradução inválidas.")
        if resp.status_code in (429, 456):
            raise ProviderUnavailable("Limite de uso do serviço de tradução atingido. Tente mais tarde.")
        if resp.status_code == 400:
            raise TranslationError("O serviço de tradução recusou a solicitação (idioma ou texto inválido).", 400)
        raise ProviderUnavailable("O serviço de tradução está indisponível no momento.")


class GoogleTranslator(TranslatorProvider):
    """Google Cloud Translation — Basic (v2), autenticado por chave de API."""

    name = "google"
    BASE = "https://translation.googleapis.com/language/translate/v2"

    def _call(self, method, path="", **kwargs):
        return self._request(method, f"{self.BASE}{path}", params={"key": self.api_key, **kwargs.pop("params", {})}, **kwargs)["data"]

    MAX_SEGMENTS = 100

    def _translate_batch(self, texts, target, source=None, html=False):
        body = {"q": texts, "target": target, "format": "html" if html else "text"}
        if source:
            body["source"] = source
        return [{"text": t["translatedText"], "detected_source": t.get("detectedSourceLanguage")}
                for t in self._call("POST", json=body)["translations"]]

    def detect(self, text):
        item = self._call("POST", "/detect", json={"q": text})["detections"][0][0]
        return {"language": item["language"], "confidence": item.get("confidence")}

    def languages(self):
        langs = [{"code": l["language"], "name": l.get("name", l["language"])}
                 for l in self._call("GET", "/languages", params={"target": "pt"})["languages"]]
        return {"source": langs, "target": langs}


class DeepLTranslator(TranslatorProvider):
    name = "deepl"

    def __init__(self, api_key, timeout):
        super().__init__(api_key, timeout)
        host = "api-free.deepl.com" if api_key.endswith(":fx") else "api.deepl.com"
        self.base = f"https://{host}/v2"
        self.http.headers["Authorization"] = f"DeepL-Auth-Key {api_key}"

    MAX_BATCH_CHARS = 30000

    def _translate_batch(self, texts, target, source=None, html=False):
        body = {"text": texts, "target_lang": target.upper()}
        if source:
            body["source_lang"] = source.split("-")[0].upper()
        if html:
            body["tag_handling"] = "html"
        return [{"text": t["text"], "detected_source": t.get("detected_source_language", "").lower() or None}
                for t in self._request("POST", f"{self.base}/translate", json=body)["translations"]]

    def detect(self, text):
        # A DeepL não tem endpoint de detecção: a origem vem de uma tradução curta.
        result = self.translate(text, "EN-US")
        return {"language": result["detected_source"], "confidence": None}

    def languages(self):
        def fetch(kind):
            data = self._request("GET", f"{self.base}/languages", params={"type": kind})
            return [{"code": l["language"].lower(), "name": l["name"]} for l in data]
        return {"source": fetch("source"), "target": fetch("target")}


def _split_long(text, limit):
    """Quebra um parágrafo enorme em frases (ou cortes secos, em último caso) abaixo do limite."""
    parts, cur = [], ""
    for sentence in SENTENCE_END.split(text):
        while len(sentence) > limit:
            parts.append(sentence[:limit])
            sentence = sentence[limit:]
        if cur and len(cur) + len(sentence) + 1 > limit:
            parts.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}" if cur else sentence
    return parts + ([cur] if cur else [])


PROVIDERS = {"google": GoogleTranslator, "deepl": DeepLTranslator}

_instance = None
_instance_lock = threading.Lock()
_languages_cache = {"data": None, "at": 0.0}


def get_translator():
    global _instance
    cfg = current_app.config
    name = cfg["TRANSLATION_PROVIDER"]
    if name not in PROVIDERS:
        raise ProviderUnavailable(f"Provedor de tradução desconhecido: {name}.")
    with _instance_lock:
        if _instance is None or _instance.name != name:
            key = cfg["GOOGLE_API_KEY"] if name == "google" else cfg["DEEPL_API_KEY"]
            _instance = PROVIDERS[name](key, cfg["PROVIDER_TIMEOUT"])
    return _instance


def supported_languages():
    # shortcut: cache por processo; com vários workers, mova para Redis ou para o banco.
    ttl = current_app.config["LANGUAGES_CACHE_TTL"]
    if _languages_cache["data"] is None or time.monotonic() - _languages_cache["at"] > ttl:
        _languages_cache["data"] = get_translator().languages()
        _languages_cache["at"] = time.monotonic()
    return _languages_cache["data"]
