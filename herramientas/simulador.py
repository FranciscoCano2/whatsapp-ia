"""Charlar con el bot desde la consola, sin cuenta de Meta.

    python -m herramientas.simulador clientes/ventas-ejemplo

Sin claves usa una IA de prueba que repite lo que recibe. Para usar la real, definir antes la
variable IA_GROQ o IA_GEMINI con la clave. El panel queda en http://127.0.0.1:8001 (usuario
«panel», clave «prueba»). La base es temporal: se borra al salir.
"""
import argparse
import os
import tempfile

from bot.app import App
from bot.config import ErrorConfig
from herramientas.falsos import Falsos, armar_webhook, mandar_webhook


def main():
    opciones = argparse.ArgumentParser(description="Simulador del bot de WhatsApp")
    opciones.add_argument("cliente", help="carpeta del cliente, por ejemplo clientes/ventas-ejemplo")
    opciones.add_argument("--panel", type=int, default=8001, help="puerto del panel")
    args = opciones.parse_args()
    proveedores = [p for p in ("groq", "gemini") if os.environ.get("IA_" + p.upper())]
    falsos = Falsos(al_enviar=lambda texto: print("\nBOT > %s\n\nVOS > " % texto, end="", flush=True))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as carpeta:
        variables = falsos.variables(args.cliente, os.path.join(carpeta, "bot.db"), ia_real=bool(proveedores))
        variables["BOT_PUERTO_PRIVADO"] = str(args.panel)
        if proveedores:
            propias = {k: v for k, v in os.environ.items() if k.startswith("IA_")}
            variables.update(propias, IA_PROVEEDORES=",".join(proveedores))
        try:
            app = App(variables)
        except ErrorConfig as e:
            raise SystemExit("Configuración: %s" % e)
        app.iniciar()
        print("Panel: http://127.0.0.1:%d (panel / prueba). Ctrl+C para salir.\n\nVOS > " % args.panel, end="", flush=True)
        try:
            while True:
                texto = input().strip()
                if texto:
                    mandar_webhook(app.publico.server_port, armar_webhook(texto, nombre="Vos"))
        except (KeyboardInterrupt, EOFError):
            print("\nListo.")
        finally:
            app.detener()
            falsos.cerrar()


if __name__ == "__main__":
    main()
