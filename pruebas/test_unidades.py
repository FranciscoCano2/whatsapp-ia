"""Piezas sueltas: configuración, webhook, IA y texto."""
import copy
import json
import os
import tempfile
import unittest
from datetime import datetime

from bot.config import ErrorConfig, cargar_cliente
from bot.ia import armar_instrucciones, interpretar
from bot.texto import contiene_frase
from bot.whatsapp import firma_valida, leer_webhook
from herramientas.falsos import TELEFONO_ID, armar_webhook

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENTES = os.path.join(RAIZ, "clientes")
VENTAS = os.path.join(CLIENTES, "ventas-ejemplo")


class Configuracion(unittest.TestCase):
    def test_todos_los_clientes_cargan(self):
        for nombre in os.listdir(CLIENTES):
            with self.subTest(nombre):
                cliente = cargar_cliente(os.path.join(CLIENTES, nombre))
                self.assertIn(cliente.negocio, armar_instrucciones(cliente, {}, 0))

    def cargar_con(self, cambiar):
        with open(os.path.join(VENTAS, "config.json"), encoding="utf-8") as f:
            datos = json.load(f)
        cambiar(datos)
        with tempfile.TemporaryDirectory() as carpeta:
            with open(os.path.join(carpeta, "config.json"), "w", encoding="utf-8") as f:
                json.dump(datos, f)
            with open(os.path.join(carpeta, "conocimiento.md"), "w", encoding="utf-8") as f:
                f.write("algo")
            return cargar_cliente(carpeta)

    def test_errores_nombran_la_clave(self):
        casos = {
            "negocio.nombre": lambda d: d["negocio"].pop("nombre"),
            "horario.dias.lun": lambda d: d["horario"]["dias"].update(lun=["9 a 18"]),
            "derivacion.palabras": lambda d: d["derivacion"].update(palabras="asesor"),
            "seguimiento.horas": lambda d: d["seguimiento"].update(horas=24),
            "limites.respuestas_por_dia": lambda d: d["limites"].update(respuestas_por_dia=-1),
            "datos_a_pedir": lambda d: d["datos_a_pedir"].update({"Teléfono": "x"}),
        }
        for clave, cambiar in casos.items():
            with self.subTest(clave), self.assertRaisesRegex(ErrorConfig, clave):
                self.cargar_con(cambiar)

    def test_horario(self):
        horario = cargar_cliente(VENTAS).horario
        def abierto(*fecha):
            return horario.abierto(datetime(*fecha, tzinfo=horario.zona).timestamp())
        self.assertTrue(abierto(2026, 12, 21, 9, 0))        # lunes, al abrir
        self.assertFalse(abierto(2026, 12, 21, 18, 0))      # lunes, al cerrar
        self.assertFalse(abierto(2026, 12, 20, 10, 0))      # domingo


class Webhook(unittest.TestCase):
    def leer(self, datos):
        return leer_webhook(datos, TELEFONO_ID)

    def test_texto(self):
        (m,), _ = self.leer(armar_webhook("Hola", telefono="549", usuario_id="AR.1", nombre="Ana"))
        self.assertEqual((m.texto, m.telefono, m.usuario_id, m.nombre), ("Hola", "549", "AR.1", "Ana"))

    def test_sin_telefono(self):
        (m,), _ = self.leer(armar_webhook("Hola", telefono="", usuario_id="AR.1"))
        self.assertEqual((m.telefono, m.usuario_id, m.nombre), ("", "AR.1", "Ana"))

    def test_otros_tipos(self):
        casos = [({"type": "image", "image": {"caption": "esta mesa"}}, "esta mesa"),
                 ({"type": "audio", "audio": {"id": "1"}}, ""),
                 ({"type": "button", "button": {"text": "Sí"}}, "Sí"),
                 ({"type": "interactive", "interactive": {"type": "button_reply", "button_reply": {"title": "Ver"}}}, "Ver")]
        for extra, esperado in casos:
            with self.subTest(extra["type"]):
                self.assertEqual(self.leer(armar_webhook(**extra))[0][0].texto, esperado)

    def test_se_ignora(self):
        otro_numero = armar_webhook("Hola")
        otro_numero["entry"][0]["changes"][0]["value"]["metadata"]["phone_number_id"] = "999"
        for datos in (otro_numero, armar_webhook(type="reaction"), armar_webhook("x", group_id="g"),
                      None, [], {"entry": "x"}, {"entry": [None]}):
            self.assertEqual(self.leer(copy.deepcopy(datos)), ([], []))

    def test_firma(self):
        # Vector calculado aparte: printf '{}' | openssl dgst -sha256 -hmac clave
        firma = "sha256=ecd478c5b5a9cf27acebac95518efa7fdc25a4c97f487e82dbe357f99e789ddc"
        self.assertTrue(firma_valida(b"{}", firma, "clave"))
        for mala in (None, "", "sha256=", firma.upper(), "ñ", firma[:-1]):
            self.assertFalse(firma_valida(b"{}", mala, "clave"))


class RespuestaDeIA(unittest.TestCase):
    def test_valida(self):
        r = interpretar('```json\n{"respuesta":" Hola ","derivar":false,"datos":{"nombre":"Ana","otro":"x","zona":7}}\n```',
                        {"nombre": "", "zona": ""})
        self.assertEqual((r.texto, r.derivar, r.datos), ("Hola", False, {"nombre": "Ana"}))

    def test_invalida(self):
        for contenido in (None, "", "Hola", "{}", '{"respuesta": 3}', '{"derivar": "true"}'):
            with self.subTest(contenido), self.assertRaises(ValueError):
                interpretar(contenido, {})


class Texto(unittest.TestCase):
    def test_frases_por_palabra_entera(self):
        self.assertTrue(contiene_frase("¿Dónde están?", ["donde estan"]))
        self.assertFalse(contiene_frase("el asesoramiento", ["asesor"]))


if __name__ == "__main__":
    unittest.main()
