from .translator import get_translator

# Os primeiros caracteres bastam para identificar o idioma e economizam cota do provedor.
SAMPLE_CHARS = 500


def detect_language(text):
    return get_translator().detect(text[:SAMPLE_CHARS])
