"""HealthCmd del contenedor: 0 si el bot contesta."""
import sys
import urllib.request

try:
    with urllib.request.urlopen("http://127.0.0.1:8000/whatsapp/salud", timeout=4) as r:
        sys.exit(r.status != 200)
except OSError:
    sys.exit(1)
