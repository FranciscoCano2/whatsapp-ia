"""Meta, la IA y n8n de mentira, para probar el bot entero sin cuentas ni claves."""
import hashlib
import hmac
import itertools
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TELEFONO_ID = "100200300"
SECRETOS = {"META_TOKEN": "token-falso", "META_APP_SECRET": "secreto-falso", "META_VERIFICACION": "verificar",
            "PANEL_CLAVE": "prueba", "N8N_TOKEN": "token-n8n"}


def ia_de_prueba(mensajes):
    """Una «IA» mínima: deriva si le dicen «derivame» y toma el nombre de «soy Fulano»."""
    texto = mensajes[-1]["content"]
    datos = {"nombre": texto.split("soy ", 1)[1].split()[0]} if "soy " in texto else {}
    derivar = "derivame" in texto
    return json.dumps({"respuesta": "(IA de prueba) Recibí: " + texto, "derivar": derivar,
                       "motivo": "Lo pidió la prueba" if derivar else "", "datos": datos})


class Falsos:
    """Un servidor que hace de los tres servicios. Guarda lo que recibe."""

    def __init__(self, ia=ia_de_prueba, al_enviar=None):
        self.enviados, self.eventos, self.pedidos_ia = [], [], []
        self.ia, self.al_enviar = ia, al_enviar
        self.fallar = {}            # {"meta" | "ia" | "n8n": [(estado, cuerpo), ...]} para los próximos pedidos
        self._ids = itertools.count(1)
        falsos = self

        class Manejador(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                datos = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                servicio = self.path.split("/")[1]
                pendientes = falsos.fallar.get(servicio)
                if pendientes and "typing_indicator" not in datos:
                    estado, cuerpo = pendientes.pop(0)
                else:
                    estado, cuerpo = 200, getattr(falsos, "_" + servicio)(datos, self.headers)
                crudo = json.dumps(cuerpo).encode()
                self.send_response(estado)
                self.send_header("Content-Length", str(len(crudo)))
                self.end_headers()
                self.wfile.write(crudo)

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.url = "http://127.0.0.1:%d" % self.servidor.server_port
        threading.Thread(target=self.servidor.serve_forever, args=(0.02,), daemon=True).start()

    def _meta(self, datos, cabeceras):
        if "typing_indicator" in datos:
            return {"success": True}
        self.enviados.append(datos)
        if self.al_enviar:
            self.al_enviar(datos["text"]["body"])
        return {"messages": [{"id": "wamid.saliente%d" % next(self._ids)}]}

    def _ia(self, datos, cabeceras):
        self.pedidos_ia.append(datos)
        return {"choices": [{"message": {"content": self.ia(datos["messages"])}}]}

    def _n8n(self, datos, cabeceras):
        self.eventos.append((cabeceras.get("X-Bot-Token"), datos))
        return {}

    def variables(self, cliente, base_datos, ia_real=False):
        v = {**SECRETOS, "BOT_CLIENTE": cliente, "BOT_DB": base_datos, "BOT_SECRETOS": "/no-existe",
             "META_TELEFONO_ID": TELEFONO_ID, "META_URL": self.url + "/meta",
             "BOT_PUERTO_PUBLICO": "0", "BOT_PUERTO_PRIVADO": "0", "N8N_URL": self.url + "/n8n"}
        if not ia_real:
            v.update(IA_PROVEEDORES="uno,dos", IA_UNO_URL=self.url + "/ia/uno", IA_UNO_MODELO="m1", IA_UNO="k",
                     IA_DOS_URL=self.url + "/ia/dos", IA_DOS_MODELO="m2", IA_DOS="k")
        return v

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


def armar_webhook(texto=None, wa_id=None, telefono="5493794000000", usuario_id="", nombre="Ana", **mensaje):
    """El cuerpo que manda Meta por un mensaje entrante."""
    m = {"id": wa_id or "wamid.%d" % time.time_ns(), "timestamp": str(int(time.time())), "type": "text"}
    contacto = {"profile": {"name": nombre}}
    if telefono:
        m["from"] = contacto["wa_id"] = telefono
    if usuario_id:
        m["from_user_id"] = contacto["user_id"] = usuario_id
    if texto is not None:
        m["text"] = {"body": texto}
    m.update(mensaje)
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": TELEFONO_ID},
        "contacts": [contacto], "messages": [m]}}]}]}


def mandar_webhook(puerto, datos, secreto=SECRETOS["META_APP_SECRET"]):
    cuerpo = json.dumps(datos).encode()
    firma = "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    pedido = urllib.request.Request("http://127.0.0.1:%d/whatsapp/webhook" % puerto, cuerpo,
                                    {"Content-Type": "application/json", "X-Hub-Signature-256": firma})
    with urllib.request.urlopen(pedido, timeout=5) as r:
        return r.status
