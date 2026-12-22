"""Avisos a n8n. Quedan en la base hasta que n8n los recibe: si está caído, no se pierden."""
import json
import urllib.request

from .texto import registro

TIMEOUT = 10
MAX_INTENTOS = 30           # con esperas de hasta una hora: más de un día insistiendo
MENSAJES_DE_RESUMEN = 6
NOMBRES = {"cliente": "Cliente", "bot": "Bot", "persona": "Persona"}


class Eventos:
    def __init__(self, base, cliente_id, url, token, panel_url=""):
        self._base, self._cliente_id, self._url = base, cliente_id, url
        self._token, self._panel_url = token, panel_url

    def avisar(self, tipo, conversacion):
        """tipo: «derivacion» (la tiene que atender alguien) o «lead» (el cliente dejó datos)."""
        if not self._url:
            return
        ultimos = self._base.mensajes(conversacion["id"], MENSAJES_DE_RESUMEN)
        self._base.agregar_evento({
            "tipo": tipo,
            "cliente": self._cliente_id,
            "conversacion": conversacion["id"],
            "nombre": conversacion["nombre"],
            "telefono": conversacion["telefono"] or "",
            "usuario_id": conversacion["usuario_id"] or "",
            "motivo": conversacion["motivo"],
            "datos": conversacion["datos"],
            "resumen": "\n".join("%s: %s" % (NOMBRES[m["autor"]], m["texto"] or "[%s]" % m["tipo"]) for m in ultimos),
            "panel": "%s/#%d" % (self._panel_url.rstrip("/"), conversacion["id"]) if self._panel_url else "",
        })

    def entregar_uno(self):
        """Manda el próximo evento. False si no había ninguno."""
        evento = self._base.proximo_evento()
        if not evento:
            return False
        pedido = urllib.request.Request(self._url, evento["cuerpo"].encode(),
                                        {"Content-Type": "application/json", "X-Bot-Token": self._token})
        try:
            with urllib.request.urlopen(pedido, timeout=TIMEOUT):
                self._base.borrar_evento(evento["id"])
        except OSError as e:        # incluye HTTPError y URLError
            if evento["intentos"] + 1 >= MAX_INTENTOS:
                registro("n8n: evento %d descartado" % evento["id"])
                self._base.borrar_evento(evento["id"])
            else:
                registro("n8n: no recibió el evento %d (%s)" % (evento["id"], type(e).__name__))
                self._base.postergar_evento(evento["id"], min(3600, 10 * 2 ** evento["intentos"]))
        return True

    def trabajar(self, parar):
        while not parar.is_set():
            try:
                if not self.entregar_uno():
                    parar.wait(1)
            except Exception as e:      # el hilo no puede morir
                registro("n8n: error (%s)" % type(e).__name__)
                parar.wait(1)
