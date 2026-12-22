"""Configuración. Lo del negocio sale de la carpeta del cliente; lo del servidor, del entorno.

Los errores se detectan al arrancar, con un mensaje que dice qué corregir.
"""
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, time
from zoneinfo import ZoneInfo

DIAS = ("lun", "mar", "mie", "jue", "vie", "sab", "dom")
MAX_CONOCIMIENTO = 40000
MAX_RESPUESTA = 1500
MAX_BIENVENIDA = 1000
MAX_FIJAS = 50


class ErrorConfig(Exception):
    pass


# --- Cliente (carpeta clientes/<nombre>/) -------------------------------------------------------

@dataclass(frozen=True)
class RespuestaFija:
    nombre: str
    si_contiene: tuple
    texto: str


@dataclass(frozen=True)
class Contenido:
    """Lo que el negocio puede cambiar desde el panel, sin tocar archivos ni reiniciar."""
    bienvenida: str             # "" si no hay
    conocimiento: str
    respuestas_fijas: tuple


@dataclass(frozen=True)
class Horario:
    zona: ZoneInfo
    tramos: dict        # {0: ((time, time), ...), ...}; 0 es lunes
    como_texto: str

    def abierto(self, instante):
        """instante: segundos desde 1970."""
        local = datetime.fromtimestamp(instante, self.zona)
        return any(desde <= local.time() < hasta for desde, hasta in self.tramos.get(local.weekday(), ()))


@dataclass
class Cliente:
    id: str
    negocio: str
    descripcion: str
    asistente: str
    tono: str
    contenido: Contenido         # se reemplaza entero al guardar desde el panel
    horario: Horario
    mensaje_no_texto: str
    mensaje_baja: str
    datos_a_pedir: dict          # {clave: descripción}
    derivar_palabras: tuple
    derivar_cuando: tuple
    derivar_en_horario: str
    derivar_fuera_de_horario: str
    horas_sin_persona: float
    seguimiento_horas: float     # 0: sin seguimiento
    seguimiento_texto: str
    espera_segundos: float
    respuestas_por_dia: int
    respuestas_por_dia_total: int
    dias_de_retencion: int


class _Lector:
    """Lee claves de un dict anidado y falla nombrando la ruta exacta."""

    def __init__(self, datos, archivo):
        self.datos, self.archivo = datos, archivo

    def __call__(self, ruta, tipo, defecto=None):
        valor = self.datos
        for parte in ruta.split("."):
            valor = valor.get(parte) if isinstance(valor, dict) else None
        if valor is None and defecto is not None:
            return defecto
        if tipo is float and isinstance(valor, int) and not isinstance(valor, bool):
            valor = float(valor)
        if not isinstance(valor, tipo) or isinstance(valor, bool) or (tipo is str and not valor.strip()):
            raise ErrorConfig("%s: falta o es inválido «%s»" % (self.archivo, ruta))
        if tipo in (int, float) and valor < 0:
            raise ErrorConfig("%s: «%s» no puede ser negativo" % (self.archivo, ruta))
        return valor

    def textos(self, ruta, defecto=None):
        lista = self(ruta, list, defecto)
        if not all(isinstance(t, str) and t.strip() for t in lista):
            raise ErrorConfig("%s: «%s» tiene que ser una lista de textos" % (self.archivo, ruta))
        return tuple(lista)


def _leer_horario(leer):
    try:
        zona = ZoneInfo(leer("horario.zona", str))
    except (KeyError, ValueError):   # ZoneInfoNotFoundError es un KeyError
        raise ErrorConfig("horario.zona desconocida (en Windows: pip install tzdata)") from None
    dias, tramos, texto = leer("horario.dias", dict), {}, []
    for dia, lista in dias.items():
        if dia not in DIAS or not isinstance(lista, list):
            raise ErrorConfig("horario.dias: «%s» no es uno de %s" % (dia, ", ".join(DIAS)))
        try:
            pares = tuple(tuple(time.fromisoformat(h) for h in tramo.split("-")) for tramo in lista)
            correcto = all(len(p) == 2 and p[0] < p[1] for p in pares)
        except (ValueError, AttributeError):
            correcto = False
        if not correcto:
            raise ErrorConfig("horario.dias.%s: cada tramo va como «09:00-13:00»" % dia)
        tramos[DIAS.index(dia)] = pares
    for i, dia in enumerate(DIAS):
        texto.append("%s: %s" % (dia, " y ".join(dias.get(dia) or []) or "cerrado"))
    return Horario(zona, tramos, "; ".join(texto))


def leer_contenido(datos, origen="Contenido"):
    """Valida {bienvenida, conocimiento, respuestas_fijas}, vengan del archivo o del panel."""
    leer = _Lector(datos, origen)
    bienvenida = datos.get("bienvenida") or ""
    if not isinstance(bienvenida, str) or len(bienvenida) > MAX_BIENVENIDA:
        raise ErrorConfig("%s: la bienvenida es un texto de hasta %d caracteres" % (origen, MAX_BIENVENIDA))
    conocimiento = leer("conocimiento", str).strip()
    if len(conocimiento) > MAX_CONOCIMIENTO:
        raise ErrorConfig("%s: el conocimiento puede tener hasta %d caracteres" % (origen, MAX_CONOCIMIENTO))
    crudas = leer("respuestas_fijas", list, [])
    if len(crudas) > MAX_FIJAS:
        raise ErrorConfig("%s: puede haber hasta %d respuestas fijas" % (origen, MAX_FIJAS))
    fijas = []
    for i, cruda in enumerate(crudas, 1):
        leer_una = _Lector(cruda, "%s, respuesta fija %d" % (origen, i))
        fija = RespuestaFija(leer_una("nombre", str), leer_una.textos("si_contiene"), leer_una("texto", str))
        if not fija.si_contiene or len(fija.texto) > MAX_RESPUESTA:
            raise ErrorConfig("%s, respuesta fija %d: necesita al menos una frase y hasta %d caracteres de texto"
                              % (origen, i, MAX_RESPUESTA))
        fijas.append(fija)
    return Contenido(bienvenida.strip(), conocimiento, tuple(fijas))


def cargar_cliente(carpeta):
    archivo = os.path.join(carpeta, "config.json")
    try:
        with open(archivo, encoding="utf-8") as f:
            crudo = json.load(f)
        leer = _Lector(crudo, archivo)
        with open(os.path.join(carpeta, "conocimiento.md"), encoding="utf-8") as f:
            conocimiento = f.read().strip()
    except OSError as e:
        raise ErrorConfig("no se puede leer %s" % e.filename) from None
    except ValueError as e:
        raise ErrorConfig("%s: JSON inválido (%s)" % (archivo, e)) from None
    datos = leer("datos_a_pedir", dict, {})
    if not all(re.fullmatch(r"[a-z][a-z0-9_]{0,29}", c) and isinstance(d, str) for c, d in datos.items()):
        raise ErrorConfig("datos_a_pedir: las claves van en minúsculas, sin espacios ni tildes")
    horas = leer("seguimiento.horas", float, 0.0)
    if horas >= 23:
        raise ErrorConfig("seguimiento.horas tiene que ser menor que 23 (WhatsApp cierra la ventana a las 24)")
    return Cliente(
        id=os.path.basename(os.path.normpath(carpeta)),
        negocio=leer("negocio.nombre", str),
        descripcion=leer("negocio.descripcion", str),
        asistente=leer("asistente.nombre", str),
        tono=leer("asistente.tono", str),
        contenido=leer_contenido({"bienvenida": leer("mensajes.bienvenida", str, " ").strip(), "conocimiento": conocimiento,
                                  "respuestas_fijas": leer("respuestas_fijas", list, [])}, archivo),
        horario=_leer_horario(leer),
        mensaje_no_texto=leer("mensajes.no_texto", str),
        mensaje_baja=leer("mensajes.baja", str),
        datos_a_pedir=datos,
        derivar_palabras=leer.textos("derivacion.palabras"),
        derivar_cuando=leer.textos("derivacion.cuando", []),
        derivar_en_horario=leer("derivacion.en_horario", str),
        derivar_fuera_de_horario=leer("derivacion.fuera_de_horario", str),
        horas_sin_persona=leer("derivacion.horas_sin_persona", float, 12.0),
        seguimiento_horas=horas,
        seguimiento_texto=leer("seguimiento.texto", str) if horas else "",
        espera_segundos=leer("limites.espera_segundos", float, 4.0),
        respuestas_por_dia=leer("limites.respuestas_por_dia", int, 40),
        respuestas_por_dia_total=leer("limites.respuestas_por_dia_total", int, 800),
        dias_de_retencion=leer("limites.dias_de_retencion", int, 90),
    )


# --- Servidor (variables de entorno y secretos) -------------------------------------------------

@dataclass(frozen=True)
class Entorno:
    carpeta_cliente: str
    base_datos: str
    telefono_id: str
    meta_url: str
    puerto_publico: int
    puerto_privado: int
    n8n_url: str
    panel_url: str
    variables: dict = field(repr=False)

    def secreto(self, nombre, obligatorio=True):
        return leer_secreto(self.variables, nombre, obligatorio)


def leer_proveedores(variables):
    return tuple(p.strip().lower() for p in variables.get("IA_PROVEEDORES", "groq,gemini").split(",") if p.strip())


def leer_secreto(variables, nombre, obligatorio=True):
    """Archivo <BOT_SECRETOS>/<nombre> (secretos de Podman) o la variable NOMBRE (desarrollo)."""
    try:
        with open(os.path.join(variables.get("BOT_SECRETOS", "/run/secrets"), nombre), encoding="utf-8") as f:
            valor = f.read().strip()
    except OSError:
        valor = variables.get(nombre.upper(), "").strip()
    if not valor and obligatorio:
        raise ErrorConfig("falta el secreto «%s»" % nombre)
    return valor


def cargar_entorno(variables=None):
    v = dict(os.environ if variables is None else variables)

    def requerida(nombre):
        if not v.get(nombre, "").strip():
            raise ErrorConfig("falta la variable %s" % nombre)
        return v[nombre].strip()

    try:
        publico, privado = int(v.get("BOT_PUERTO_PUBLICO", 8000)), int(v.get("BOT_PUERTO_PRIVADO", 8001))
    except ValueError:
        raise ErrorConfig("BOT_PUERTO_PUBLICO y BOT_PUERTO_PRIVADO son números") from None
    return Entorno(
        carpeta_cliente=requerida("BOT_CLIENTE"),
        base_datos=v.get("BOT_DB", "/datos/bot.db"),
        telefono_id=requerida("META_TELEFONO_ID"),
        meta_url=v.get("META_URL", "https://graph.facebook.com/v27.0").rstrip("/"),
        puerto_publico=publico,
        puerto_privado=privado,
        n8n_url=v.get("N8N_URL", "").strip(),
        panel_url=v.get("PANEL_URL", "").strip(),
        variables=v,
    )
