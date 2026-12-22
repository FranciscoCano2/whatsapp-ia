"""Base SQLite: conversaciones, mensajes y eventos para n8n.

También hace de cola: `responder_en` dice cuándo le toca contestar al bot, así un reinicio no
pierde mensajes. Una sola conexión, protegida por un cerrojo.
"""
import json
import sqlite3
import threading
import time
from contextlib import contextmanager

from .whatsapp import VENTANA

ESQUEMA = """
CREATE TABLE IF NOT EXISTS conversaciones(
    id INTEGER PRIMARY KEY,
    telefono TEXT UNIQUE,                     -- NULL si el usuario oculta su número
    usuario_id TEXT UNIQUE,                   -- BSUID de Meta; NULL si no vino
    nombre TEXT NOT NULL DEFAULT '',
    modo TEXT NOT NULL DEFAULT 'bot' CHECK(modo IN ('bot', 'persona')),
    modo_desde REAL NOT NULL,                 -- en modo persona, última actividad de la persona
    motivo TEXT NOT NULL DEFAULT '',
    datos TEXT NOT NULL DEFAULT '{}',
    baja INTEGER NOT NULL DEFAULT 0,
    sin_leer INTEGER NOT NULL DEFAULT 0,
    ultimo_cliente REAL NOT NULL DEFAULT 0,
    ultimo_mensaje REAL NOT NULL DEFAULT 0,
    seguido INTEGER NOT NULL DEFAULT 0,       -- ya recibió el seguimiento; se reinicia cuando escribe
    responder_en REAL,
    ocupada INTEGER NOT NULL DEFAULT 0,
    intentos INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS conversaciones_turno ON conversaciones(responder_en);
CREATE TABLE IF NOT EXISTS mensajes(
    id INTEGER PRIMARY KEY,
    conversacion INTEGER NOT NULL REFERENCES conversaciones(id) ON DELETE CASCADE,
    wa_id TEXT UNIQUE,
    autor TEXT NOT NULL CHECK(autor IN ('cliente', 'bot', 'persona')),
    tipo TEXT NOT NULL,
    texto TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT '',
    creado REAL NOT NULL);
CREATE INDEX IF NOT EXISTS mensajes_conversacion ON mensajes(conversacion, id);
CREATE TABLE IF NOT EXISTS eventos(
    id INTEGER PRIMARY KEY,
    cuerpo TEXT NOT NULL,
    proximo REAL NOT NULL,
    intentos INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
"""
ORDEN_ESTADOS = {"sent": 1, "delivered": 2, "read": 3, "failed": 4}


class Base:
    def __init__(self, ruta, reloj=time.time):
        self._reloj, self._cerrojo = reloj, threading.RLock()
        self._con = sqlite3.connect(ruta, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA foreign_keys=ON")
        self._con.executescript(ESQUEMA)
        # Lo que quedó a medias en un reinicio vuelve a la cola.
        self._con.execute("UPDATE conversaciones SET ocupada=0, responder_en=? WHERE ocupada=1", (reloj(),))

    def cerrar(self):
        with self._cerrojo:
            self._con.close()

    @contextmanager
    def _tx(self):
        with self._cerrojo:
            self._con.execute("BEGIN IMMEDIATE")
            try:
                yield self._con
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
            self._con.execute("COMMIT")

    def _leer(self, sql, valores=()):
        with self._cerrojo:
            return self._con.execute(sql, valores).fetchall()

    # --- Mensajes entrantes ---

    def recibir(self, m, espera, horas_sin_persona):
        """Guarda un mensaje del cliente y agenda la respuesta. False si ya se había recibido."""
        ahora = self._reloj()
        with self._tx() as con:
            if con.execute("SELECT 1 FROM mensajes WHERE wa_id=?", (m.wa_id,)).fetchone():
                return False
            c = self._ubicar(con, m, ahora)
            con.execute("INSERT INTO mensajes(conversacion, wa_id, autor, tipo, texto, creado) VALUES(?,?,?,?,?,?)",
                        (c["id"], m.wa_id, "cliente", m.tipo, m.texto, m.creado))
            con.execute("UPDATE conversaciones SET sin_leer=sin_leer+1, seguido=0, nombre=COALESCE(NULLIF(?,''), nombre),"
                        " ultimo_cliente=MAX(ultimo_cliente, ?), ultimo_mensaje=MAX(ultimo_mensaje, ?) WHERE id=?",
                        (m.nombre, m.creado, m.creado, c["id"]))
            modo = c["modo"]
            if modo == "persona" and ahora - c["modo_desde"] > horas_sin_persona * 3600:
                modo = "bot"
                con.execute("UPDATE conversaciones SET modo='bot', modo_desde=?, motivo='' WHERE id=?", (ahora, c["id"]))
            if modo == "bot" and ahora - m.creado < VENTANA:
                con.execute("UPDATE conversaciones SET responder_en=?, intentos=0 WHERE id=?", (ahora + espera, c["id"]))
            return True

    @staticmethod
    def _ubicar(con, m, ahora):
        """Busca la conversación por BSUID o por teléfono, y completa el dato que faltaba."""
        telefono, usuario = m.telefono or None, m.usuario_id or None
        c = (con.execute("SELECT * FROM conversaciones WHERE usuario_id=?", (usuario,)).fetchone()
             or con.execute("SELECT * FROM conversaciones WHERE telefono=?", (telefono,)).fetchone())
        if not c:
            nuevo = con.execute("INSERT INTO conversaciones(telefono, usuario_id, modo_desde) VALUES(?,?,?)",
                                (telefono, usuario, ahora)).lastrowid
            return con.execute("SELECT * FROM conversaciones WHERE id=?", (nuevo,)).fetchone()
        # Un dato que ya es de otra conversación no se pisa: OR IGNORE deja esta como está.
        con.execute("UPDATE OR IGNORE conversaciones SET telefono=COALESCE(?, telefono) WHERE id=?", (telefono, c["id"]))
        con.execute("UPDATE OR IGNORE conversaciones SET usuario_id=COALESCE(?, usuario_id) WHERE id=?", (usuario, c["id"]))
        return c

    def actualizar_estado(self, wa_id, estado):
        """sent → delivered → read. Meta los puede mandar desordenados: nunca se retrocede."""
        with self._tx() as con:
            m = con.execute("SELECT id, estado FROM mensajes WHERE wa_id=? AND autor<>'cliente'", (wa_id,)).fetchone()
            if m and ORDEN_ESTADOS.get(estado, 0) > ORDEN_ESTADOS.get(m["estado"], 0):
                con.execute("UPDATE mensajes SET estado=? WHERE id=?", (estado, m["id"]))

    # --- Turnos del bot ---

    def tomar_turno(self):
        """La próxima conversación a contestar, reservada para quien llama; o None."""
        with self._tx() as con:
            c = con.execute("SELECT id FROM conversaciones WHERE responder_en<=? AND ocupada=0"
                            " ORDER BY responder_en LIMIT 1", (self._reloj(),)).fetchone()
            if not c:
                return None
            con.execute("UPDATE conversaciones SET ocupada=1, responder_en=NULL WHERE id=?", (c["id"],))
            return self.conversacion(c["id"])

    def soltar_turno(self, cid):
        with self._tx() as con:
            con.execute("UPDATE conversaciones SET ocupada=0 WHERE id=?", (cid,))

    def reintentar(self, cid, espera):
        with self._tx() as con:
            con.execute("UPDATE conversaciones SET responder_en=COALESCE(responder_en, ?), intentos=intentos+1 WHERE id=?",
                        (self._reloj() + espera, cid))

    def sigue_vigente(self, cid):
        """False si mientras el bot pensaba llegó otro mensaje o tomó la charla una persona."""
        return bool(self._leer("SELECT 1 FROM conversaciones WHERE id=? AND modo='bot' AND responder_en IS NULL", (cid,)))

    def sin_responder(self, cid):
        """Mensajes del cliente posteriores a la última respuesta."""
        return self._leer("SELECT * FROM mensajes WHERE conversacion=? AND autor='cliente' AND id>"
                          " (SELECT COALESCE(MAX(id), 0) FROM mensajes WHERE conversacion=? AND autor<>'cliente')"
                          " ORDER BY id", (cid, cid))

    def es_contacto_nuevo(self, cid):
        """True si todavía no se le contestó nunca."""
        return not self._leer("SELECT 1 FROM mensajes WHERE conversacion=? AND autor<>'cliente' LIMIT 1", (cid,))

    def respuestas_desde(self, instante, cid=None):
        return self._leer("SELECT COUNT(*) AS n FROM mensajes WHERE autor='bot' AND creado>=?"
                          " AND (? IS NULL OR conversacion=?)", (instante, cid, cid))[0]["n"]

    # --- Conversaciones ---

    def conversacion(self, cid):
        filas = self._leer("SELECT * FROM conversaciones WHERE id=?", (cid,))
        return dict(filas[0], datos=json.loads(filas[0]["datos"])) if filas else None

    def conversaciones(self, limite=200):
        """Primero las que esperan a una persona; después, por actividad."""
        filas = self._leer(
            "SELECT c.*, m.texto AS ultimo_texto, c.modo='persona' AND (m.autor='cliente' OR c.sin_leer>0) AS espera"
            " FROM conversaciones c JOIN mensajes m ON m.id=(SELECT MAX(id) FROM mensajes WHERE conversacion=c.id)"
            " ORDER BY espera DESC, c.ultimo_mensaje DESC LIMIT ?", (limite,))
        return [dict(f, datos=json.loads(f["datos"])) for f in filas]

    def mensajes(self, cid, limite=100):
        filas = self._leer("SELECT * FROM mensajes WHERE conversacion=? ORDER BY id DESC LIMIT ?", (cid, limite))
        return [dict(f) for f in reversed(filas)]

    def guardar_saliente(self, cid, autor, texto, wa_id):
        ahora = self._reloj()
        with self._tx() as con:
            con.execute("INSERT INTO mensajes(conversacion, wa_id, autor, tipo, texto, creado) VALUES(?,?,?,?,?,?)",
                        (cid, wa_id or None, autor, "text", texto, ahora))
            con.execute("UPDATE conversaciones SET ultimo_mensaje=?, intentos=0 WHERE id=?", (ahora, cid))

    def cambiar_modo(self, cid, modo, motivo=""):
        with self._tx() as con:
            con.execute("UPDATE conversaciones SET modo=?, modo_desde=?, motivo=?, responder_en=NULL WHERE id=?",
                        (modo, self._reloj(), motivo, cid))

    def marcar_leida(self, cid):
        with self._tx() as con:
            con.execute("UPDATE conversaciones SET sin_leer=0 WHERE id=?", (cid,))

    def dar_de_baja(self, cid):
        with self._tx() as con:
            con.execute("UPDATE conversaciones SET baja=1 WHERE id=?", (cid,))

    def sumar_datos(self, cid, datos):
        """Agrega los datos nuevos. Devuelve True si cambió algo."""
        with self._tx() as con:
            antes = json.loads(con.execute("SELECT datos FROM conversaciones WHERE id=?", (cid,)).fetchone()["datos"])
            despues = {**antes, **datos}
            con.execute("UPDATE conversaciones SET datos=? WHERE id=?", (json.dumps(despues, ensure_ascii=False), cid))
            return antes != despues

    def tomar_seguimientos(self, horas, margen=3600):
        """Charlas con datos del cliente, en manos del bot, calladas hace `horas` y con la ventana
        abierta. Las marca antes de devolverlas: no se repite hasta que el cliente vuelve a escribir."""
        ahora = self._reloj()
        with self._tx() as con:
            filas = con.execute(
                "UPDATE conversaciones SET seguido=1 WHERE modo='bot' AND baja=0 AND seguido=0 AND datos<>'{}'"
                " AND ocupada=0 AND responder_en IS NULL AND ultimo_mensaje<=? AND ultimo_cliente>? RETURNING id",
                (ahora - horas * 3600, ahora - VENTANA + margen)).fetchall()
        return [self.conversacion(f["id"]) for f in filas]

    # --- Eventos para n8n ---

    def agregar_evento(self, cuerpo):
        with self._tx() as con:
            con.execute("INSERT INTO eventos(cuerpo, proximo) VALUES(?,?)",
                        (json.dumps(cuerpo, ensure_ascii=False), self._reloj()))

    def proximo_evento(self):
        filas = self._leer("SELECT * FROM eventos WHERE proximo<=? ORDER BY id LIMIT 1", (self._reloj(),))
        return dict(filas[0]) if filas else None

    def borrar_evento(self, eid):
        with self._tx() as con:
            con.execute("DELETE FROM eventos WHERE id=?", (eid,))

    def postergar_evento(self, eid, espera):
        with self._tx() as con:
            con.execute("UPDATE eventos SET proximo=?, intentos=intentos+1 WHERE id=?", (self._reloj() + espera, eid))

    # --- Ajustes hechos desde el panel ---

    def ajuste(self, clave):
        filas = self._leer("SELECT valor FROM ajustes WHERE clave=?", (clave,))
        return json.loads(filas[0]["valor"]) if filas else None

    def guardar_ajuste(self, clave, valor):
        """Con valor None, lo borra."""
        with self._tx() as con:
            con.execute("DELETE FROM ajustes WHERE clave=?", (clave,))
            if valor is not None:
                con.execute("INSERT INTO ajustes VALUES(?,?)", (clave, json.dumps(valor, ensure_ascii=False)))

    # --- Limpieza ---

    def limpiar(self, dias):
        """Borra las conversaciones enteras sin actividad hace más de `dias`."""
        with self._tx() as con:
            return con.execute("DELETE FROM conversaciones WHERE ultimo_mensaje<? AND ocupada=0",
                               (self._reloj() - dias * 86400,)).rowcount
