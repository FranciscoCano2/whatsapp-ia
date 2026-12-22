"""Utilidades de texto y registro."""
import re
import unicodedata

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def limpiar(valor, maximo):
    """Texto sin caracteres de control, recortado. Lo que no es texto queda vacío."""
    if not isinstance(valor, str):
        return ""
    return _CONTROL.sub("", valor).strip()[:maximo]


def normalizar(valor):
    """Minúsculas, sin tildes ni signos: para comparar lo que escribe la gente."""
    sin_tildes = unicodedata.normalize("NFKD", valor.lower())
    letras = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", letras).split())


def contiene_frase(texto, frases):
    """True si alguna frase aparece entera (por palabras) en el texto."""
    normal = " %s " % normalizar(texto)
    return any(" %s " % f in normal for f in map(normalizar, frases) if f)


def registro(evento):
    """Una línea en la salida. Nunca pasarle mensajes, teléfonos ni claves."""
    print(evento, flush=True)
