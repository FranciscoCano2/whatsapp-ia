"""API de WhatsApp Business (Cloud API de Meta): leer el webhook y enviar mensajes.

Desde 2026 un usuario puede ocultar su número. En ese caso el webhook trae solo su
identificador (BSUID, `from_user_id`) y se le responde con `recipient` en lugar de `to`.
"""
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from .texto import limpiar

VENTANA = 24 * 3600         # texto libre solo dentro de las 24 h del último mensaje del cliente
MAX_ENTRANTE = 4096
_CODIGOS_TRANSITORIOS = {1, 2, 4, 80007, 130429, 131000, 131016, 131048, 131056}


@dataclass(frozen=True)
class Entrante:
    wa_id: str              # id del mensaje: sirve para descartar repetidos
    telefono: str           # "" si el usuario lo oculta
    usuario_id: str         # "" en cuentas sin BSUID
    nombre: str
    tipo: str
    texto: str              # "" si no trae texto (audio, sticker...)
    creado: float


class ErrorEnvio(Exception):
    def __init__(self, detalle, transitorio):
        super().__init__(detalle)
        self.transitorio = transitorio


def firma_valida(cuerpo, cabecera, app_secret):
    esperada = "sha256=" + hmac.new(app_secret.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada.encode(), (cabecera or "").encode("utf-8", "replace"))


def _dict(valor):
    return valor if isinstance(valor, dict) else {}


def _lista(valor):
    return [v for v in valor if isinstance(v, dict)] if isinstance(valor, list) else []


def _texto_de(mensaje, tipo):
    contenido = _dict(mensaje.get(tipo))
    if tipo == "text":
        return contenido.get("body")
    if tipo == "button":
        return contenido.get("text")
    if tipo == "interactive":
        return _dict(contenido.get(contenido.get("type"))).get("title")
    return contenido.get("caption")


def leer_webhook(datos, telefono_id):
    """Devuelve (mensajes, estados) de este número; `estados` es [(wa_id, estado)]."""
    mensajes, estados = [], []
    for entrada in _lista(_dict(datos).get("entry")):
        for cambio in _lista(entrada.get("changes")):
            valor = _dict(cambio.get("value"))
            if cambio.get("field") != "messages" or _dict(valor.get("metadata")).get("phone_number_id") != telefono_id:
                continue
            nombres = {}
            for c in _lista(valor.get("contacts")):
                nombre = limpiar(_dict(c.get("profile")).get("name"), 80)
                nombres.update({c[k]: nombre for k in ("wa_id", "user_id") if isinstance(c.get(k), str)})
            for m in _lista(valor.get("messages")):
                mensaje = _leer_mensaje(m, nombres)
                if mensaje:
                    mensajes.append(mensaje)
            for e in _lista(valor.get("statuses")):
                if isinstance(e.get("id"), str) and isinstance(e.get("status"), str):
                    estados.append((e["id"], limpiar(e["status"], 20)))
    return mensajes, estados


def _leer_mensaje(m, nombres):
    telefono, usuario = limpiar(m.get("from"), 40), limpiar(m.get("from_user_id"), 160)
    wa_id, tipo = limpiar(m.get("id"), 200), limpiar(m.get("type"), 30)
    if not wa_id or not (telefono or usuario) or tipo in ("system", "reaction") or m.get("group_id"):
        return None
    try:
        creado = min(float(m.get("timestamp")), time.time())
    except (TypeError, ValueError):
        creado = time.time()
    nombre = nombres.get(telefono) or nombres.get(usuario) or ""
    return Entrante(wa_id, telefono, usuario, nombre, tipo, limpiar(_texto_de(m, tipo), MAX_ENTRANTE), creado)


class WhatsApp:
    def __init__(self, url, telefono_id, token, timeout=15):
        self._url = "%s/%s/messages" % (url, telefono_id)
        self._token, self._timeout = token, timeout

    def enviar(self, telefono, usuario_id, texto):
        """Envía texto y devuelve el id del mensaje. Lanza ErrorEnvio."""
        destino = {"to": telefono} if telefono else {"recipient": usuario_id}
        respuesta = self._pedir({"recipient_type": "individual", **destino, "type": "text",
                                 "text": {"body": texto, "preview_url": False}})
        ids = _lista(respuesta.get("messages"))
        return limpiar(ids[0].get("id"), 200) if ids else ""

    def escribiendo(self, wa_id):
        """Marca el mensaje como leído y muestra «escribiendo…». Es un detalle: si falla, no importa."""
        try:
            self._pedir({"status": "read", "message_id": wa_id, "typing_indicator": {"type": "text"}})
        except ErrorEnvio:
            pass

    def _pedir(self, cuerpo):
        pedido = urllib.request.Request(
            self._url, json.dumps({"messaging_product": "whatsapp", **cuerpo}).encode(),
            {"Content-Type": "application/json", "Authorization": "Bearer " + self._token})
        try:
            with urllib.request.urlopen(pedido, timeout=self._timeout) as r:
                return _dict(json.loads(r.read()))
        except urllib.error.HTTPError as e:
            try:
                codigo = _dict(_dict(json.loads(e.read())).get("error")).get("code")
            except (ValueError, OSError):
                codigo = None
            transitorio = e.code == 429 or e.code >= 500 or codigo in _CODIGOS_TRANSITORIOS
            raise ErrorEnvio("HTTP %d, código %s" % (e.code, codigo), transitorio) from None
        except (OSError, ValueError) as e:
            raise ErrorEnvio("red (%s)" % type(e).__name__, True) from None
