"""El contenido vigente: el que se guardó desde el panel o, si no hay, el de la carpeta del cliente."""
from dataclasses import asdict

from .config import ErrorConfig, leer_contenido
from .texto import registro

CLAVE = "contenido"


class EditorDeContenido:
    def __init__(self, cliente, base):
        self._cliente, self._base, self._original = cliente, base, cliente.contenido
        guardado = base.ajuste(CLAVE)
        if guardado is not None:
            try:
                cliente.contenido = leer_contenido(guardado)
            except ErrorConfig as e:        # por si cambian las reglas en una versión nueva
                registro("contenido: lo guardado no sirve, se usa el original (%s)" % e)

    def leer(self):
        return {**asdict(self._cliente.contenido), "editado": self._cliente.contenido is not self._original}

    def guardar(self, datos):
        """Valida, guarda y aplica en el acto. Lanza ErrorConfig."""
        nuevo = leer_contenido(datos)
        self._base.guardar_ajuste(CLAVE, asdict(nuevo))
        self._cliente.contenido = nuevo

    def restaurar(self):
        self._base.guardar_ajuste(CLAVE, None)
        self._cliente.contenido = self._original
