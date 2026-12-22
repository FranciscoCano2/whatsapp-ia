"""Las decisiones del bot: qué contestar, cuándo derivar y cuándo callarse.

`decidir` no envía nada, así que se prueba sola. Lo demás la ejecuta.
"""
import threading
import time

from .ia import Respuesta, SinRespuesta
from .texto import contiene_frase, normalizar, registro
from .whatsapp import VENTANA, ErrorEnvio

TURNOS_DE_HISTORIAL = 16
MAX_PARA_FIJA = 60              # una respuesta fija solo contesta preguntas cortas; las largas van a la IA
MAX_INTENTOS = 4
ESPERA_REINTENTO = 5            # segundos; se triplica en cada intento
PALABRAS_DE_BAJA = ("baja", "stop", "no quiero recibir mensajes")


class VentanaCerrada(Exception):
    """Pasaron 24 h desde el último mensaje del cliente: WhatsApp no deja mandar texto libre."""


# --- Reglas que no necesitan base ni red (también las usa la demo web) ---

def es_baja(texto):
    return normalizar(texto) in PALABRAS_DE_BAJA


def decidir_sin_ia(cliente, texto):
    """Lo que se resuelve sin gastar IA: pasar a una persona o mandar una respuesta fija. None si nada aplica."""
    if contiene_frase(texto, cliente.derivar_palabras):
        return Respuesta("", True, "El cliente pidió hablar con una persona")
    if len(texto) <= MAX_PARA_FIJA:
        for fija in cliente.contenido.respuestas_fijas:
            if contiene_frase(texto, fija.si_contiene):
                return Respuesta(fija.texto)
    return None


def componer(cliente, decision, contacto_nuevo, instante):
    """Bienvenida (si es un contacto nuevo), respuesta y aviso de derivación (si corresponde)."""
    partes = [cliente.contenido.bienvenida if contacto_nuevo else "", decision.texto]
    if decision.derivar:
        abierto = cliente.horario.abierto(instante)
        partes.append(cliente.derivar_en_horario if abierto else cliente.derivar_fuera_de_horario)
    return "\n\n".join(p for p in partes if p)


class Motor:
    def __init__(self, cliente, base, whatsapp, ia, avisar, reloj=time.time):
        self._cliente, self._base, self._whatsapp, self._ia = cliente, base, whatsapp, ia
        self._avisar, self._reloj = avisar, reloj
        self._hay_trabajo = threading.Event()

    # --- Entrada ---

    def recibir(self, mensajes, estados=()):
        for m in mensajes:
            self._base.recibir(m, self._cliente.espera_segundos, self._cliente.horas_sin_persona)
        for wa_id, estado in estados:
            self._base.actualizar_estado(wa_id, estado)
        self._hay_trabajo.set()

    # --- Decisión ---

    def decidir(self, conversacion, pendientes):
        texto = "\n".join(m["texto"] for m in pendientes if m["texto"])
        if not texto:
            return Respuesta(self._cliente.mensaje_no_texto)
        if es_baja(texto):
            self._base.dar_de_baja(conversacion["id"])
            return Respuesta(self._cliente.mensaje_baja)
        if directa := decidir_sin_ia(self._cliente, texto):
            return directa
        if self._cupo_agotado(conversacion["id"]):
            return Respuesta("", True, "Se alcanzó el límite diario de respuestas automáticas")
        historial = [(m["autor"], m["texto"] or "[%s]" % m["tipo"])
                     for m in self._base.mensajes(conversacion["id"], TURNOS_DE_HISTORIAL)]
        try:
            return self._ia.responder(historial, conversacion["datos"])
        except SinRespuesta:
            return Respuesta("", True, "La IA no pudo contestar")

    def _cupo_agotado(self, cid):
        hace_un_dia = self._reloj() - 86400
        return (self._base.respuestas_desde(hace_un_dia, cid) >= self._cliente.respuestas_por_dia
                or self._base.respuestas_desde(hace_un_dia) >= self._cliente.respuestas_por_dia_total)

    # --- Ejecución ---

    def atender_una(self):
        """Contesta la próxima conversación que espera. False si no había ninguna."""
        conversacion = self._base.tomar_turno()
        if not conversacion:
            return False
        cid = conversacion["id"]
        try:
            pendientes = self._base.sin_responder(cid)
            if pendientes and conversacion["modo"] == "bot":
                self._contestar(conversacion, pendientes)
        except Exception as e:      # un error en una charla no puede frenar a las demás
            registro("motor: error (%s)" % type(e).__name__)
            self._fallo(conversacion, "Error interno del bot")
        finally:
            self._base.soltar_turno(cid)
        return True

    def _contestar(self, conversacion, pendientes):
        cid = conversacion["id"]
        self._whatsapp.escribiendo(pendientes[-1]["wa_id"])
        decision = self.decidir(conversacion, pendientes)
        if not self._base.sigue_vigente(cid):
            return
        try:
            self._enviar(conversacion, "bot", componer(self._cliente, decision, self._base.es_contacto_nuevo(cid),
                                                       self._reloj()))
        except ErrorEnvio as e:
            registro("whatsapp: no se envió (%s)" % e)
            self._fallo(conversacion, "WhatsApp rechazó la respuesta del bot", reintentar=e.transitorio)
            return
        if decision.datos and self._base.sumar_datos(cid, decision.datos):
            self._avisar("lead", self._base.conversacion(cid))
        if decision.derivar:
            self._derivar(cid, decision.motivo or "El bot no pudo resolver la consulta")

    def _fallo(self, conversacion, motivo, reintentar=True):
        """Reintenta con esperas crecientes; si no hay caso, que lo vea una persona."""
        if reintentar and conversacion["intentos"] + 1 < MAX_INTENTOS:
            self._base.reintentar(conversacion["id"], ESPERA_REINTENTO * 3 ** conversacion["intentos"])
        else:
            self._derivar(conversacion["id"], motivo)

    def _derivar(self, cid, motivo):
        self._base.cambiar_modo(cid, "persona", motivo)
        self._avisar("derivacion", self._base.conversacion(cid))

    def _enviar(self, conversacion, autor, texto):
        wa_id = self._whatsapp.enviar(conversacion["telefono"], conversacion["usuario_id"], texto)
        self._base.guardar_saliente(conversacion["id"], autor, texto, wa_id)

    # --- Acciones de una persona o de n8n ---

    def escribir_como_persona(self, conversacion, texto):
        """Envía desde el panel. Escribir implica tomar la conversación."""
        if self._reloj() - conversacion["ultimo_cliente"] >= VENTANA:
            raise VentanaCerrada()
        self._base.cambiar_modo(conversacion["id"], "persona", conversacion["motivo"] or "Tomada desde el panel")
        self._enviar(conversacion, "persona", texto)
        self._base.marcar_leida(conversacion["id"])

    def enviar_seguimientos(self):
        """Un recordatorio por silencio del cliente, y solo en horario de atención. Devuelve cuántos envió."""
        if not self._cliente.seguimiento_horas or not self._cliente.horario.abierto(self._reloj()):
            return 0
        enviados = 0
        for conversacion in self._base.tomar_seguimientos(self._cliente.seguimiento_horas):
            try:
                self._enviar(conversacion, "bot", self._cliente.seguimiento_texto)
                enviados += 1
            except ErrorEnvio as e:
                registro("seguimiento: no se envió (%s)" % e)
        return enviados

    # --- Hilos ---

    def trabajar(self, parar):
        while not parar.is_set():
            try:
                if not self.atender_una():
                    self._hay_trabajo.wait(0.5)
                    self._hay_trabajo.clear()
            except Exception as e:      # el hilo no puede morir: sin él, el bot queda mudo
                registro("motor: error (%s)" % type(e).__name__)
                parar.wait(1)
