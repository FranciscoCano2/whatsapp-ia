"""HealthCmd de los contenedores: 0 si contesta la ruta de salud (por defecto, la del bot)."""
import sys
import urllib.request

ruta = sys.argv[1] if len(sys.argv) > 1 else "/whatsapp/salud"
try:
    with urllib.request.urlopen("http://127.0.0.1:8000" + ruta, timeout=4) as r:
        sys.exit(r.status != 200)
except OSError:
    sys.exit(1)
