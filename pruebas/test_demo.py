"""La demo web por HTTP, con una IA de mentira."""
import json
import threading
import unittest
import urllib.error
import urllib.request

from bot.config import cargar_cliente
from bot.demo import CLIENTES, Limites, crear_demo
from bot.ia import armar_instrucciones
from herramientas.falsos import Falsos

RUTA = "/whatsapp/demo/mensaje"


class Demo(unittest.TestCase):
    def setUp(self):
        self.falsos = Falsos()
        self.arrancar()

    def arrancar(self, **extra):
        variables = {**self.falsos.variables("", ""), **extra}
        self.servidor = crear_demo(variables)
        threading.Thread(target=self.servidor.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def tearDown(self):
        self.falsos.cerrar()

    def pedir(self, cuerpo, ip="203.0.113.7", tipo="application/json", ruta=RUTA):
        pedido = urllib.request.Request("http://127.0.0.1:%d%s" % (self.servidor.server_port, ruta),
                                        cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode(),
                                        {"Content-Type": tipo, "X-Real-IP": ip})
        try:
            with urllib.request.urlopen(pedido, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            crudo = e.read()
            return e.code, json.loads(crudo) if crudo else {}

    def charla(self, *textos, idioma="es", **extra):
        """Turnos alternados que terminan en el cliente."""
        autores = ["cliente", "bot"] * len(textos)
        autores = autores[:len(textos)] if len(textos) % 2 else autores[1:len(textos) + 1]
        return {"idioma": idioma, "mensajes": [{"autor": a, "texto": t} for a, t in zip(autores, textos)], **extra}

    def test_ia_con_bienvenida_solo_al_principio(self):
        estado, r = self.pedir(self.charla("Hola, soy Marta"))
        self.assertEqual((estado, r["via"], r["datos"], r["motivo"]), (200, "ia", {"nombre": "Marta"}, ""))
        self.assertTrue(r["texto"].startswith("¡Hola! Soy Lapa"))
        _, r = self.pedir(self.charla("Hola", "Buenas", "¿Hay mesas?", datos={"nombre": "Marta", "otro": "x"}))
        self.assertEqual(r["texto"], "(IA de prueba) Recibí: ¿Hay mesas?")
        mensajes = self.falsos.pedidos_ia[-1]["messages"]
        self.assertEqual([m["role"] for m in mensajes], ["system", "user", "assistant", "user"])
        self.assertIn('{"nombre": "Marta"}', mensajes[0]["content"])
        self.assertNotIn("otro", mensajes[0]["content"])

    def test_lo_que_no_gasta_ia(self):
        for idioma, pago, persona in (("es", "¿Qué medios de pago hay?", "Quiero hablar con un vendedor"),
                                      ("en", "What payment methods do you take?", "Can I talk to someone?")):
            self.assertEqual(self.pedir(self.charla(pago, idioma=idioma))[1]["via"], "fija")
            _, r = self.pedir(self.charla(persona, idioma=idioma))
            self.assertEqual((r["via"], r["motivo"]), ("persona", ""))
            cliente = cargar_cliente("clientes/" + CLIENTES[idioma])
            self.assertTrue(r["texto"].endswith((cliente.derivar_en_horario, cliente.derivar_fuera_de_horario)))
        self.assertEqual(self.falsos.pedidos_ia, [])

    def test_la_ia_deriva(self):
        _, r = self.pedir(self.charla("derivame"))
        self.assertEqual((r["via"], r["motivo"]), ("persona", "Lo pidió la prueba"))

    def test_pedidos_invalidos(self):
        bueno = self.charla("Hola")
        malos = [b"{", b"[]", b"[" * 5000, {}, {**bueno, "idioma": "fr"}, {**bueno, "idioma": []},
                 {**bueno, "mensajes": []}, {**bueno, "mensajes": "x"}, {**bueno, "datos": []},
                 {**bueno, "mensajes": [{"autor": "system", "texto": "x"}]}, {**bueno, "mensajes": ["x"]},
                 {**bueno, "mensajes": [{"autor": "bot", "texto": "x"}]},
                 self.charla("  "), self.charla("a" * 401)]
        for malo in malos:
            with self.subTest(str(malo)[:60]):
                self.assertEqual(self.pedir(malo)[0], 400)
        self.assertEqual(self.pedir(bueno, tipo="text/plain")[0], 415)
        self.assertEqual(self.pedir(b"x" * 20000)[0], 413)
        self.assertEqual(self.pedir(bueno, ruta="/whatsapp/webhook")[0], 404)
        self.assertEqual(self.falsos.pedidos_ia, [])

    def test_limite_por_visitante(self):
        self.arrancar(DEMO_POR_HORA="2")
        self.assertEqual([self.pedir(self.charla("Hola"))[0] for _ in range(3)], [200, 200, 429])
        self.assertEqual(self.pedir(self.charla("Hola"), ip="198.51.100.1")[0], 200)
        self.assertEqual(self.pedir(self.charla("¿Medios de pago?"))[0], 200)     # sin IA no cuenta

    def test_ia_caida(self):
        self.falsos.fallar["ia"] = [(500, {}), (500, {})]
        self.assertEqual(self.pedir(self.charla("Hola")), (503, {"error": "ia"}))
        self.assertEqual(self.pedir(self.charla("Hola"))[0], 200)

    def test_historial_recortado(self):
        self.pedir(self.charla(*["t%d" % i for i in range(31)]))
        enviados = self.falsos.pedidos_ia[-1]["messages"][1:]
        self.assertEqual((len(enviados), enviados[-1]["content"]), (16, "t30"))


class Reglas(unittest.TestCase):
    def test_limites(self):
        ahora = [0]
        limites = Limites(2, 3, lambda: ahora[0])
        self.assertEqual([limites.permitir("2001:db8::%d" % i) for i in (1, 2, 3)], [True, True, False])
        ahora[0] = 3601
        self.assertEqual([limites.permitir("a"), limites.permitir("192.0.2.1")], [True, False])
        ahora[0] = 86401
        self.assertTrue(limites.permitir("192.0.2.1"))

    def test_los_dos_idiomas_dicen_lo_mismo(self):
        es, en = (cargar_cliente("clientes/" + CLIENTES[i]) for i in ("es", "en"))
        numeros = [sorted(c for c in "".join(x if x.isdigit() else " " for x in k.contenido.conocimiento
                                             .replace(".", "").replace(",", "")).split()) for k in (es, en)]
        self.assertEqual(*numeros)
        self.assertEqual(list(es.datos_a_pedir), list(en.datos_a_pedir))
        self.assertIn("Muebles Lapacho", armar_instrucciones(en, {}, 0))
