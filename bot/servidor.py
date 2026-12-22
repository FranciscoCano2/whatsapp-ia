"""Los dos servidores HTTP.

- Público (8000): solo el webhook de Meta y la salud. Es el único que se expone a Internet.
- Privado (8001): panel y API. Va en otro puerto para que un error en el proxy no lo publique.
"""
import base64
import binascii
import hmac
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .config import ErrorConfig
from .texto import limpiar, registro
from .whatsapp import ErrorEnvio, firma_valida, leer_webhook
from .motor import VentanaCerrada

MAX_WEBHOOK = 3 * 1024 * 1024       # el máximo que manda Meta
MAX_API = 512 * 1024                # alcanza para el contenido más largo que se acepta
MAX_TEXTO = 4096
FALLOS_MAX, FALLOS_VENTANA = 10, 300
PANEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel")
ESTATICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/contenido": ("contenido.html", "text/html; charset=utf-8"),
    "/contenido.js": ("contenido.js", "text/javascript; charset=utf-8"),
    "/panel.js": ("panel.js", "text/javascript; charset=utf-8"),
    "/panel.css": ("panel.css", "text/css; charset=utf-8"),
}


def iguales(a, b):
    return hmac.compare_digest(a.encode("utf-8", "replace"), b.encode("utf-8", "replace"))


class _Manejador(BaseHTTPRequestHandler):
    timeout = 20
    server_version, sys_version = "bot", ""
    cuerpo_leido = False

    def log_message(self, *args):       # la URL del webhook trae el token de verificación: no se registra
        pass

    def ruta(self):
        return urlsplit(self.path).path

    def contestar(self, estado, cuerpo=b"", tipo="text/plain; charset=utf-8", cabeceras=()):
        self._descartar_cuerpo()
        self.send_response(estado)
        for nombre, valor in (("Content-Type", tipo), ("Content-Length", str(len(cuerpo))),
                              ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), *cabeceras):
            self.send_header(nombre, valor)
        self.end_headers()
        self.wfile.write(cuerpo)

    def json(self, estado, datos):
        self.contestar(estado, json.dumps(datos, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _descartar_cuerpo(self):
        """Cerrar con el cuerpo sin leer corta la conexión, y la respuesta puede no llegar."""
        largo = self.headers.get("Content-Length", "")
        if not self.cuerpo_leido and largo.isdecimal() and int(largo) <= MAX_API:
            self.rfile.read(int(largo))
        self.cuerpo_leido = True

    def cuerpo(self, maximo):
        """El cuerpo, o None si ya se contestó con un error."""
        largo = self.headers.get("Content-Length", "")
        if not largo.isdecimal():
            self.contestar(411)
        elif int(largo) > maximo:
            self.contestar(413)
        else:
            self.cuerpo_leido = True
            return self.rfile.read(int(largo))
        return None


def crear_publico(puerto, motor, telefono_id, app_secret, verificacion):
    class Publico(_Manejador):
        def do_GET(self):
            if self.ruta() == "/whatsapp/salud":
                return self.contestar(200, b"ok")
            if self.ruta() != "/whatsapp/webhook":
                return self.contestar(404)
            q = {c: v[0] for c, v in parse_qs(urlsplit(self.path).query).items()}
            if q.get("hub.mode") == "subscribe" and iguales(q.get("hub.verify_token", ""), verificacion):
                return self.contestar(200, q.get("hub.challenge", "").encode())
            self.contestar(403)

        def do_POST(self):
            if self.ruta() != "/whatsapp/webhook":
                return self.contestar(404)
            cuerpo = self.cuerpo(MAX_WEBHOOK)
            if cuerpo is None:
                return
            if not firma_valida(cuerpo, self.headers.get("X-Hub-Signature-256"), app_secret):
                registro("webhook: firma inválida")
                return self.contestar(403)
            try:
                mensajes, estados = leer_webhook(json.loads(cuerpo), telefono_id)
            except ValueError:
                return self.contestar(400)
            # Se contesta recién con el mensaje guardado: si algo falla, Meta lo vuelve a mandar.
            motor.recibir(mensajes, estados)
            self.contestar(200)

    return ThreadingHTTPServer(("", puerto), Publico)


class Fallos:
    """Freno a quien prueba claves: tras 10 fallos en 5 minutos, esa dirección espera."""

    def __init__(self, reloj=time.monotonic):
        self._reloj, self._cerrojo, self._por_ip = reloj, threading.Lock(), {}

    def bloqueada(self, ip):
        with self._cerrojo:
            limite = self._reloj() - FALLOS_VENTANA
            self._por_ip = {i: r for i, v in self._por_ip.items() if (r := [t for t in v if t > limite])}
            return len(self._por_ip.get(ip, ())) >= FALLOS_MAX

    def anotar(self, ip):
        with self._cerrojo:
            self._por_ip.setdefault(ip, []).append(self._reloj())


def crear_privado(puerto, motor, base, cliente, editor, clave_panel, token_n8n):
    fallos = Fallos()

    class Privado(_Manejador):
        def contestar(self, estado, cuerpo=b"", tipo="text/plain; charset=utf-8", cabeceras=()):
            super().contestar(estado, cuerpo, tipo, (
                ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"),
                ("Referrer-Policy", "no-referrer"), *cabeceras))

        def es_n8n(self):
            return bool(token_n8n) and iguales(self.headers.get("X-Bot-Token", ""), token_n8n)

        def es_persona(self):
            """Usuario «panel» y su clave. Si no, contesta y devuelve False."""
            ip = self.client_address[0]
            if fallos.bloqueada(ip):
                self.contestar(429, cabeceras=(("Retry-After", str(FALLOS_VENTANA)),))
                return False
            cabecera = self.headers.get("Authorization", "")
            if cabecera.startswith("Basic "):
                try:
                    credencial = base64.b64decode(cabecera[6:], validate=True).decode()
                except (binascii.Error, UnicodeDecodeError):
                    credencial = ""
                if iguales(credencial, "panel:" + clave_panel):
                    return True
                fallos.anotar(ip)
            self.contestar(401, cabeceras=(("WWW-Authenticate", 'Basic realm="panel", charset="UTF-8"'),))
            return False

        def conversacion(self, texto):
            c = base.conversacion(int(texto))
            if not c:
                self.json(404, {"error": "no existe"})
            return c

        def do_GET(self):
            if not self.es_persona():
                return
            ruta = self.ruta()
            if ruta in ESTATICOS:
                nombre, tipo = ESTATICOS[ruta]
                with open(os.path.join(PANEL, nombre), "rb") as f:
                    return self.contestar(200, f.read(), tipo)
            if ruta == "/api/contenido":
                return self.json(200, editor.leer())
            if ruta == "/api/conversaciones":
                return self.json(200, {"negocio": cliente.negocio, "etiquetas": cliente.datos_a_pedir,
                                       "conversaciones": base.conversaciones()})
            if m := re.fullmatch(r"/api/conversaciones/(\d{1,12})", ruta):
                if c := self.conversacion(m[1]):
                    self.json(200, {"conversacion": c, "mensajes": base.mensajes(c["id"])})
                return
            self.contestar(404)

        def do_POST(self):
            ruta = self.ruta()
            if ruta == "/api/seguimientos" and self.es_n8n():
                return self.json(200, {"enviados": motor.enviar_seguimientos()})
            if not self.es_persona():
                return
            # Un formulario de otro sitio no puede mandar esta cabecera: evita CSRF.
            if self.headers.get("X-Panel") != "1":
                return self.contestar(403)
            crudo = self.cuerpo(MAX_API)
            if crudo is None:
                return
            m = re.fullmatch(r"/api/conversaciones/(\d{1,12})/(mensaje|modo|leida)", ruta)
            if not m and ruta != "/api/contenido":
                return self.contestar(404)
            try:
                datos = json.loads(crudo or b"{}")
            except ValueError:
                datos = None
            if not isinstance(datos, dict):
                return self.json(400, {"error": "JSON inválido"})
            if not m:
                return self.accion_contenido(datos)
            if c := self.conversacion(m[1]):
                getattr(self, "accion_" + m[2])(c, datos)

        def accion_contenido(self, datos):
            try:
                editor.restaurar() if datos.get("restaurar") is True else editor.guardar(datos)
            except ErrorConfig as e:
                return self.json(400, {"error": str(e)})
            self.json(200, editor.leer())

        def accion_leida(self, c, datos):
            base.marcar_leida(c["id"])
            self.json(200, {})

        def accion_modo(self, c, datos):
            if datos.get("modo") not in ("bot", "persona"):
                return self.json(400, {"error": "modo inválido"})
            base.cambiar_modo(c["id"], datos["modo"], "Tomada desde el panel" if datos["modo"] == "persona" else "")
            self.json(200, {})

        def accion_mensaje(self, c, datos):
            texto = limpiar(datos.get("texto"), MAX_TEXTO)
            if not texto:
                return self.json(400, {"error": "El mensaje está vacío."})
            try:
                motor.escribir_como_persona(c, texto)
            except VentanaCerrada:
                return self.json(409, {"error": "Pasaron más de 24 horas desde el último mensaje del cliente: "
                                                "WhatsApp solo permite escribirle con una plantilla aprobada."})
            except ErrorEnvio as e:
                return self.json(502, {"error": "WhatsApp no aceptó el mensaje: %s." % e})
            self.json(200, {})

    return ThreadingHTTPServer(("", puerto), Privado)
