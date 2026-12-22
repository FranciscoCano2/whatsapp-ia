"""El bot entero por HTTP, contra Meta, la IA y n8n de mentira."""
import base64
import json
import os
import tempfile
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request

from bot.app import App
from bot.base import Base
from bot.config import cargar_cliente
from bot.contenido import EditorDeContenido
from bot.whatsapp import Entrante
from herramientas.falsos import SECRETOS, Falsos, armar_webhook, mandar_webhook
from pruebas.test_unidades import VENTAS

PANEL = {"Authorization": "Basic " + base64.b64encode(b"panel:prueba").decode(), "X-Panel": "1"}


class Flujo(unittest.TestCase):
    def setUp(self):
        self.falsos = Falsos()
        self.carpeta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.app = App(self.falsos.variables(VENTAS, os.path.join(self.carpeta.name, "bot.db")))
        self.app.cliente.espera_segundos = 0.05
        self.app.iniciar()

    def tearDown(self):
        self.app.detener()
        self.falsos.cerrar()
        self.carpeta.cleanup()

    def mandar(self, *args, **kwargs):
        return mandar_webhook(self.app.publico.server_port, armar_webhook(*args, **kwargs))

    def esperar(self, condicion, segundos=8):
        limite = time.time() + segundos
        while time.time() < limite:
            if condicion():
                return
            time.sleep(0.02)
        self.fail("no pasó lo esperado")

    def esperar_envios(self, cantidad):
        self.esperar(lambda: len(self.falsos.enviados) >= cantidad)
        time.sleep(0.3)         # por si saliera uno de más
        self.assertEqual(len(self.falsos.enviados), cantidad)
        return self.falsos.enviados[-1]["text"]["body"]

    def pedir(self, puerto, ruta, datos=None, cabeceras=PANEL):
        cuerpo = None if datos is None else json.dumps(datos).encode()
        pedido = urllib.request.Request("http://127.0.0.1:%d%s" % (puerto, ruta), cuerpo, cabeceras)
        try:
            with urllib.request.urlopen(pedido, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def panel(self, ruta, datos=None, cabeceras=PANEL):
        return self.pedir(self.app.privado.server_port, ruta, datos, cabeceras)

    def test_responde_con_ia_y_avisa_el_lead(self):
        self.mandar("Hola, soy Marta y busco una mesa")
        self.assertIn("busco una mesa", self.esperar_envios(1))
        self.assertEqual(self.falsos.enviados[0]["to"], "5493794000000")
        self.esperar(lambda: self.falsos.eventos)
        token, evento = self.falsos.eventos[0]
        self.assertEqual((token, evento["tipo"], evento["datos"]), (SECRETOS["N8N_TOKEN"], "lead", {"nombre": "Marta"}))

    def test_varios_mensajes_seguidos_una_respuesta(self):
        self.app.cliente.espera_segundos = 0.6
        for texto in ("Hola", "una consulta larga sobre las mesas", "¿hacen envíos?"):
            self.mandar(texto)
        self.esperar_envios(1)
        self.assertEqual(sum(m["role"] == "user" for m in self.falsos.pedidos_ia[0]["messages"]), 3)

    def test_repetido_se_ignora(self):
        for _ in range(3):
            self.assertEqual(self.mandar("Hola", wa_id="wamid.igual"), 200)
        self.esperar_envios(1)

    def test_mensaje_nuevo_mientras_piensa(self):
        def lenta(mensajes):
            time.sleep(0.5 if len(mensajes) == 2 else 0)
            return json.dumps({"respuesta": "respuesta a %d" % (len(mensajes) - 1), "derivar": False})
        self.falsos.ia = lenta
        self.mandar("primero")
        self.esperar(lambda: self.falsos.pedidos_ia)
        self.mandar("segundo")
        self.assertTrue(self.esperar_envios(1).endswith("respuesta a 2"))

    def test_respuesta_fija_no_gasta_ia(self):
        self.mandar("¿Qué medios de pago tienen?")
        self.assertIn("6 cuotas", self.esperar_envios(1))
        self.assertEqual(self.falsos.pedidos_ia, [])

    def test_bienvenida_solo_la_primera_vez(self):
        self.mandar("Hola")
        self.assertTrue(self.esperar_envios(1).startswith("¡Hola! Soy Lapa"))
        self.mandar("Otra cosa")
        self.assertNotIn("Soy Lapa", self.esperar_envios(2))

    def test_editar_el_contenido_se_aplica_y_persiste(self):
        nuevo = {"bienvenida": "", "conocimiento": "Vendemos {sillas} al 50%.", "respuestas_fijas": [
            {"nombre": "wifi", "si_contiene": ["wifi"], "texto": "No tenemos wifi."}]}
        self.assertEqual(self.panel("/api/contenido", nuevo)[0], 200)
        self.mandar("¿Hay WiFi?")
        self.assertEqual(self.esperar_envios(1), "No tenemos wifi.")
        self.mandar("¿Qué venden?")
        self.esperar_envios(2)
        self.assertIn("Vendemos {sillas} al 50%.", self.falsos.pedidos_ia[0]["messages"][0]["content"])

        otra_carga = cargar_cliente(VENTAS)                 # como después de un reinicio
        original = otra_carga.contenido
        EditorDeContenido(otra_carga, self.app.base)
        self.assertEqual(otra_carga.contenido.conocimiento, nuevo["conocimiento"])

        for malo in ({}, {**nuevo, "conocimiento": " "}, {**nuevo, "respuestas_fijas": [{"nombre": "x"}]},
                     {**nuevo, "respuestas_fijas": [{"nombre": "x", "si_contiene": [], "texto": "y"}]}):
            self.assertEqual(self.panel("/api/contenido", malo)[0], 400)
        self.assertEqual(self.app.cliente.contenido.conocimiento, nuevo["conocimiento"])
        self.panel("/api/contenido", {"restaurar": True})
        self.assertEqual(self.app.cliente.contenido, original)

    def test_audio(self):
        self.mandar(type="audio", audio={"id": "1"})
        self.assertIn("por escrito", self.esperar_envios(1))

    def test_sin_telefono_responde_al_identificador(self):
        self.mandar("Hola", telefono="", usuario_id="AR.123")
        self.esperar_envios(1)
        self.assertEqual(self.falsos.enviados[0]["recipient"], "AR.123")
        self.assertNotIn("to", self.falsos.enviados[0])

    def test_derivar_y_responder_desde_el_panel(self):
        self.mandar("Quiero hablar con una persona")
        self.esperar_envios(1)
        self.esperar(lambda: self.falsos.eventos)
        self.assertEqual(self.falsos.eventos[0][1]["tipo"], "derivacion")
        self.mandar("¿Hay alguien?")                        # el bot ya no contesta
        self.esperar_envios(1)
        self.panel("/api/conversaciones/1/leida", {})
        self.assertTrue(self.app.base.conversaciones()[0]["espera"])     # leerla no es contestarla
        estado, _ = self.panel("/api/conversaciones/1/mensaje", {"texto": "Hola, soy Leo"})
        self.assertFalse(self.app.base.conversaciones()[0]["espera"])
        self.assertEqual(estado, 200)
        self.assertEqual(self.esperar_envios(2), "Hola, soy Leo")
        self.panel("/api/conversaciones/1/modo", {"modo": "bot"})
        self.mandar("gracias")                              # devuelta al bot, vuelve a contestar
        self.assertIn("gracias", self.esperar_envios(3))

    def test_ia_caida_pasa_a_la_segunda_y_despues_a_una_persona(self):
        self.falsos.fallar["ia"] = [(500, {})]
        self.mandar("Hola")
        self.assertIn("IA de prueba", self.esperar_envios(1))
        self.falsos.fallar["ia"] = [(500, {}), (429, {})]
        self.mandar("Hola de nuevo")
        self.esperar_envios(2)
        self.esperar(lambda: self.falsos.eventos)
        self.assertEqual(self.falsos.eventos[0][1]["motivo"], "La IA no pudo contestar")

    def test_whatsapp_rechaza_y_se_deriva(self):
        self.falsos.fallar["meta"] = [(400, {"error": {"code": 131047}})]
        self.mandar("Hola")
        self.esperar(lambda: self.falsos.eventos)
        self.assertEqual(self.app.base.conversacion(1)["modo"], "persona")
        self.assertEqual(self.falsos.enviados, [])

    @unittest.mock.patch("bot.motor.ESPERA_REINTENTO", 0.2)
    def test_whatsapp_falla_un_rato_y_se_reintenta(self):
        self.falsos.fallar["meta"] = [(503, {})]
        self.mandar("Hola")
        self.esperar(lambda: self.falsos.enviados)
        self.assertEqual(self.app.base.conversacion(1)["modo"], "bot")

    def test_limite_diario(self):
        self.app.cliente.respuestas_por_dia = 1
        self.mandar("una consulta")
        self.esperar_envios(1)
        self.mandar("otra consulta")
        self.esperar_envios(2)
        self.assertEqual(self.app.base.conversacion(1)["modo"], "persona")

    def test_webhook_seguridad(self):
        puerto = self.app.publico.server_port
        with self.assertRaises(urllib.error.HTTPError) as e:
            mandar_webhook(puerto, armar_webhook("Hola"), secreto="otro")
        self.assertEqual(e.exception.code, 403)
        ruta = "/whatsapp/webhook?hub.mode=subscribe&hub.challenge=77&hub.verify_token="
        self.assertEqual(self.pedir(puerto, ruta + "verificar"), (200, b"77"))
        self.assertEqual(self.pedir(puerto, ruta + "mal")[0], 403)
        for ruta in ("/", "/panel.js", "/api/conversaciones", "/api/seguimientos"):
            self.assertEqual(self.pedir(puerto, ruta)[0], 404)

    def test_panel_seguridad(self):
        self.mandar("Hola")
        self.esperar_envios(1)
        mala = {"Authorization": "Basic " + base64.b64encode(b"panel:mal").decode()}
        sin_cabecera = {"Authorization": PANEL["Authorization"]}
        self.assertEqual(self.panel("/", cabeceras={})[0], 401)
        self.assertEqual(self.panel("/")[0], 200)
        self.assertEqual(self.panel("/api/conversaciones/1/modo", {"modo": "persona"}, sin_cabecera)[0], 403)
        self.assertEqual(self.panel("/api/contenido", {"restaurar": True}, sin_cabecera)[0], 403)
        self.assertEqual(self.panel("/api/contenido", {"restaurar": True}, {"X-Panel": "1"})[0], 401)
        self.assertEqual(self.panel("/api/conversaciones/1/modo", {"modo": "x"})[0], 400)
        self.assertEqual(self.panel("/api/conversaciones/99")[0], 404)
        self.assertEqual(self.panel("/api/seguimientos", {}, {"X-Bot-Token": "mal"})[0], 401)
        for _ in range(10):
            self.assertEqual(self.panel("/", cabeceras=mala)[0], 401)
        self.assertEqual(self.panel("/")[0], 429)

    def test_seguimiento_una_sola_vez(self):
        self.mandar("Hola, soy Marta y busco una mesa")
        self.esperar_envios(1)
        self.esperar(lambda: self.app.base.conversacion(1)["ocupada"] == 0)
        self.app.cliente.seguimiento_horas = 0.00001
        object.__setattr__(self.app.cliente.horario, "abierto", lambda _: True)
        n8n = {"X-Bot-Token": SECRETOS["N8N_TOKEN"]}
        for esperado in (1, 0):
            _, cuerpo = self.panel("/api/seguimientos", {}, n8n)
            self.assertEqual(json.loads(cuerpo), {"enviados": esperado})
        self.assertIn("BAJA", self.esperar_envios(2))
        self.mandar("baja")
        self.esperar_envios(3)
        self.assertEqual(self.app.base.conversacion(1)["baja"], 1)
        self.assertEqual(self.panel("/api/seguimientos", {}, n8n)[1], b'{"enviados": 0}')

    def test_n8n_caido_no_pierde_eventos(self):
        self.falsos.fallar["n8n"] = [(500, {})]
        self.mandar("Quiero hablar con un asesor")
        self.esperar(lambda: self.app.base._leer("SELECT 1 FROM eventos WHERE intentos=1"))
        with self.app.base._tx() as con:
            con.execute("UPDATE eventos SET proximo=0")
        self.esperar(lambda: self.falsos.eventos)


class BaseDeDatos(unittest.TestCase):
    def setUp(self):
        self.ahora = 1_000_000.0
        self.carpeta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.ruta = os.path.join(self.carpeta.name, "b.db")
        self.base = Base(self.ruta, lambda: self.ahora)

    def tearDown(self):
        self.base.cerrar()
        self.carpeta.cleanup()

    def llega(self, wa_id, telefono="549", usuario="", creado=None):
        return self.base.recibir(Entrante(wa_id, telefono, usuario, "", "text", "x", creado or self.ahora), 0, 12)

    def test_telefono_e_identificador_son_la_misma_persona(self):
        self.llega("a", telefono="549")
        self.llega("b", telefono="549", usuario="AR.1")
        self.llega("c", telefono="", usuario="AR.1")
        self.assertEqual(len(self.base.conversaciones()), 1)

    def test_un_reinicio_no_pierde_el_turno(self):
        self.llega("a")
        self.assertTrue(self.base.tomar_turno())
        self.assertIsNone(self.base.tomar_turno())
        self.base.cerrar()
        self.base = Base(self.ruta, lambda: self.ahora)
        self.assertTrue(self.base.tomar_turno())

    def test_vuelve_al_bot_si_nadie_atiende(self):
        self.llega("a")
        self.base.cambiar_modo(1, "persona")
        self.ahora += 11 * 3600
        self.llega("b")
        self.assertEqual(self.base.conversacion(1)["modo"], "persona")
        self.ahora += 2 * 3600
        self.llega("c")
        self.assertEqual(self.base.conversacion(1)["modo"], "bot")

    def test_mensaje_viejo_no_se_contesta(self):
        self.llega("a", creado=self.ahora - 25 * 3600)
        self.assertIsNone(self.base.tomar_turno())

    def test_estado_no_retrocede(self):
        self.llega("a")
        self.base.guardar_saliente(1, "bot", "hola", "s1")
        for estado in ("read", "sent"):
            self.base.actualizar_estado("s1", estado)
        self.assertEqual(self.base.mensajes(1)[-1]["estado"], "read")

    def test_limpieza(self):
        self.llega("a")
        self.ahora += 91 * 86400
        self.assertEqual(self.base.limpiar(90), 1)
        self.assertEqual(self.base.mensajes(1), [])


if __name__ == "__main__":
    unittest.main()
