"""Demo web: el mismo criterio del bot, para charlar desde una página. Sin WhatsApp y sin base.

No guarda nada: el navegador manda la charla entera en cada pedido. Como cualquiera puede usarla,
tiene límites por visitante y por día; al pasarlos, o si la IA falla, la página sigue con su
versión guiada.
"""
import collections
import hashlib
import ipaddress
import json
import os
import signal
import sys
import threading
import time
from http.server import ThreadingHTTPServer

from .config import ErrorConfig, cargar_cliente
from .ia import IA, Respuesta, SinRespuesta, crear_proveedores
from .motor import componer, decidir_sin_ia, es_baja
from .servidor import Manejador
from .texto import limpiar, registro

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENTES = {"es": "ventas-ejemplo", "en": "ventas-ejemplo-en"}
MAX_CUERPO = 16 * 1024
MAX_MENSAJE, MAX_TURNO, MAX_TURNOS = 400, 1500, 16
SIMULTANEAS = 3
HORA, DIA = 3600, 86400


class PedidoInvalido(Exception):
    pass


class Limites:
    """Pedidos a la IA por visitante (por hora) y en total (por día). En memoria, sin guardar la IP."""

    def __init__(self, por_hora, por_dia, reloj=time.monotonic):
        self._por_hora, self._por_dia, self._reloj = por_hora, por_dia, reloj
        self._sal, self._cerrojo = os.urandom(16), threading.Lock()
        self._pedidos = collections.deque()     # (instante, huella), del más viejo al más nuevo

    def _huella(self, ip):
        try:
            direccion = ipaddress.ip_address(ip)
            if direccion.version == 6:          # una casa recibe un /64 entero
                ip = str(ipaddress.ip_network((direccion, 64), strict=False))
        except ValueError:
            ip = ""
        return hashlib.sha256(self._sal + ip.encode()).digest()

    def permitir(self, ip):
        huella = self._huella(ip)
        with self._cerrojo:
            ahora = self._reloj()
            while self._pedidos and self._pedidos[0][0] <= ahora - DIA:
                self._pedidos.popleft()
            propios = sum(1 for instante, h in self._pedidos if h == huella and instante > ahora - HORA)
            if propios >= self._por_hora or len(self._pedidos) >= self._por_dia:
                return False
            self._pedidos.append((ahora, huella))
            return True


def leer_pedido(datos, clientes):
    """Valida el JSON de la página. Devuelve (cliente, ia, historial, conocidos)."""
    if not isinstance(datos, dict) or not isinstance(datos.get("idioma"), str) or datos["idioma"] not in clientes:
        raise PedidoInvalido()
    cliente, ia = clientes[datos["idioma"]]
    crudos, conocidos = datos.get("mensajes"), datos.get("datos", {})
    if not isinstance(crudos, list) or not isinstance(conocidos, dict):
        raise PedidoInvalido()
    historial = []
    for crudo in crudos[-MAX_TURNOS:]:
        if not isinstance(crudo, dict) or crudo.get("autor") not in ("cliente", "bot"):
            raise PedidoInvalido()
        historial.append((crudo["autor"], limpiar(crudo.get("texto"), MAX_TURNO)))
    if not historial or historial[-1][0] != "cliente" or not 0 < len(historial[-1][1]) <= MAX_MENSAJE:
        raise PedidoInvalido()
    limpios = {c: limpiar(conocidos.get(c), 200) for c in cliente.datos_a_pedir}
    return cliente, ia, historial, {c: v for c, v in limpios.items() if v}


def crear_servidor(puerto, clientes, limites, reloj=time.time):
    """clientes: {idioma: (Cliente, IA)}."""
    turnos = threading.BoundedSemaphore(SIMULTANEAS)

    class Demo(Manejador):
        def do_GET(self):
            if self.ruta() == "/whatsapp/demo/salud":
                return self.contestar(200, b"ok")
            self.contestar(404)

        def do_POST(self):
            if self.ruta() != "/whatsapp/demo/mensaje":
                return self.contestar(404)
            # Con este tipo, el navegador no deja que la use otro sitio (haría falta CORS).
            if self.headers.get_content_type() != "application/json":
                return self.contestar(415)
            crudo = self.cuerpo(MAX_CUERPO)
            if crudo is None:
                return
            try:
                cliente, ia, historial, conocidos = leer_pedido(json.loads(crudo), clientes)
            except (ValueError, PedidoInvalido, RecursionError):
                return self.json(400, {"error": "pedido"})
            texto, via = historial[-1][1], "fija"
            decision = Respuesta(cliente.mensaje_baja) if es_baja(texto) else decidir_sin_ia(cliente, texto)
            if not decision:
                if not turnos.acquire(blocking=False):
                    return self.json(503, {"error": "ocupado"})
                try:
                    if not limites.permitir(self.headers.get("X-Real-IP", "")):
                        registro("demo: límite")
                        return self.json(429, {"error": "limite"})
                    decision, via = ia.responder(historial, conocidos), "ia"
                except SinRespuesta:
                    return self.json(503, {"error": "ia"})
                finally:
                    turnos.release()
            self.json(200, {
                "texto": componer(cliente, decision, len(historial) == 1, reloj()),
                "via": "persona" if decision.derivar else via,
                "motivo": decision.motivo if via == "ia" else "",     # sin IA, lo dice la página en su idioma
                "datos": decision.datos,
            })

    return ThreadingHTTPServer(("", puerto), Demo)


def crear_demo(variables=None):
    v = dict(os.environ if variables is None else variables)
    try:
        puerto, por_hora, por_dia = (int(v.get(n) or d) for n, d in
                                     (("BOT_PUERTO_PUBLICO", 8000), ("DEMO_POR_HORA", 20), ("DEMO_POR_DIA", 100)))
    except ValueError:
        raise ErrorConfig("BOT_PUERTO_PUBLICO, DEMO_POR_HORA y DEMO_POR_DIA son números") from None
    proveedores = crear_proveedores(v)
    clientes = {}
    for idioma, carpeta in CLIENTES.items():
        cliente = cargar_cliente(os.path.join(RAIZ, "clientes", carpeta))
        clientes[idioma] = (cliente, IA(cliente, proveedores))
    return crear_servidor(puerto, clientes, Limites(por_hora, por_dia))


def main():
    try:
        servidor = crear_demo()
    except ErrorConfig as e:
        sys.exit("Configuración: %s" % e)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=servidor.shutdown).start())
    registro("demo: escuchando en :%d" % servidor.server_port)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
