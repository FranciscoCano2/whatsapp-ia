"""Arma las piezas y las pone a correr."""
import signal
import sys
import threading

from .base import Base
from .config import ErrorConfig, cargar_cliente, cargar_entorno
from .contenido import EditorDeContenido
from .eventos import Eventos
from .ia import IA, crear_proveedores
from .motor import Motor
from .servidor import crear_privado, crear_publico
from .texto import registro
from .whatsapp import WhatsApp

HILOS_DEL_MOTOR = 3         # conversaciones que se contestan a la vez
CADA_LIMPIEZA = 3600


class App:
    def __init__(self, variables=None):
        entorno = cargar_entorno(variables)
        self.cliente = cargar_cliente(entorno.carpeta_cliente)
        token_n8n = entorno.secreto("n8n_token", obligatorio=bool(entorno.n8n_url))
        whatsapp = WhatsApp(entorno.meta_url, entorno.telefono_id, entorno.secreto("meta_token"))
        ia = IA(self.cliente, crear_proveedores(entorno.variables))
        app_secret, verificacion = entorno.secreto("meta_app_secret"), entorno.secreto("meta_verificacion")
        clave_panel = entorno.secreto("panel_clave")
        self.base = Base(entorno.base_datos)
        self.eventos = Eventos(self.base, self.cliente.id, entorno.n8n_url, token_n8n, entorno.panel_url)
        self.motor = Motor(self.cliente, self.base, whatsapp, ia, self.eventos.avisar)
        self.publico = crear_publico(entorno.puerto_publico, self.motor, entorno.telefono_id, app_secret, verificacion)
        self.privado = crear_privado(entorno.puerto_privado, self.motor, self.base, self.cliente,
                                     EditorDeContenido(self.cliente, self.base), clave_panel, token_n8n)
        self._parar, self._hilos = threading.Event(), []

    def iniciar(self):
        tareas = [(self.motor.trabajar, (self._parar,))] * HILOS_DEL_MOTOR
        tareas += [(self.eventos.trabajar, (self._parar,)), (self._limpiar, ()),
                   (self.publico.serve_forever, (0.1,)), (self.privado.serve_forever, (0.1,))]
        for tarea, argumentos in tareas:
            hilo = threading.Thread(target=tarea, args=argumentos, daemon=True)
            hilo.start()
            self._hilos.append(hilo)
        registro("bot: %s, webhook en :%d y panel en :%d"
                 % (self.cliente.id, self.publico.server_port, self.privado.server_port))

    def _limpiar(self):
        while True:
            borradas = self.base.limpiar(self.cliente.dias_de_retencion)
            if borradas:
                registro("limpieza: %d conversaciones viejas" % borradas)
            if self._parar.wait(CADA_LIMPIEZA):
                return

    def detener(self):
        self._parar.set()
        for servidor in (self.publico, self.privado):
            servidor.shutdown()
            servidor.server_close()
        for hilo in self._hilos:
            hilo.join(5)
        self.base.cerrar()


def main():
    try:
        app = App()
    except ErrorConfig as e:
        sys.exit("Configuración: %s" % e)
    terminar = threading.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(senal, lambda *_: terminar.set())
    app.iniciar()
    while not terminar.wait(1):     # con tope, para que Ctrl+C también ande en Windows
        pass
    app.detener()
