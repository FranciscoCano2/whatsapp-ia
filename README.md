# whatsapp-ia

Bot de WhatsApp Business que contesta con IA usando la información de cada negocio, junta los datos del interesado y le pasa la charla a una persona cuando hace falta. Un mismo código para soporte y para ventas: lo que cambia por cliente es una carpeta.

## Cómo funciona

```
Cliente ─▶ WhatsApp (Meta) ─▶ Caddy /whatsapp/* ─▶ bot:8000 ─▶ SQLite ─▶ motor ─▶ IA (Groq ▸ Gemini ▸ otra)
   ◀──────────── respuesta ◀──────────────────────────────────────────────┤
                                                                          ├─▶ n8n ─▶ correo, Google Sheets, CRM…
Persona ─▶ panel bot:8001 (red privada) ──────────────────────────────────┘
```

- **El bot (Python)** recibe, decide, contesta y guarda. No tiene dependencias.
- **n8n** conecta con lo de cada cliente: a quién avisar, dónde guardar los leads. Si se cae, el bot sigue atendiendo y los avisos quedan en cola.
- **El panel** es donde una persona lee las charlas, responde y edita lo que contesta el bot: bienvenida, respuestas fijas e información del negocio. n8n y el panel no se exponen a Internet.

En cada turno el bot prueba, en orden: pedido de baja, pedido de una persona, respuesta fija (no gasta IA) e IA. Si la IA falla o no sabe, deriva a una persona.

## Probar en la computadora

Hace falta Python 3.10 o más nuevo. En Windows, una vez: `python -m pip install -r requirements-dev.txt`.

```
python -m herramientas.simulador clientes/ventas-ejemplo
```

Se charla por consola, sin cuenta de Meta; el panel queda en http://127.0.0.1:8001 (`panel` / `prueba`). Sin claves usa una IA de prueba que repite lo que recibe. Para la IA real, definir antes `IA_GROQ` o `IA_GEMINI` con la clave.

Pruebas: `python -m unittest discover -s pruebas -t .`

**Demo web.** `arrancar_demo.py` deja charlar con los clientes de ejemplo desde una página, con la IA de verdad y sin WhatsApp ni base (`bot/demo.py`). Es lo que usa la página `/whatsapp/` del portfolio. No guarda las charlas y tiene límites por visitante (`DEMO_POR_HORA`) y por día (`DEMO_POR_DIA`).

**Examen.** `python -m herramientas.examen` le hace preguntas difíciles a la IA de verdad y marca las respuestas con precios inventados o que tenían que derivar y no lo hicieron. Necesita `IA_GROQ` o `IA_GEMINI`; con `en` lo hace en inglés.

## Estructura

| Carpeta | Qué hay |
|---|---|
| `bot/` | `motor.py` (decisiones), `ia.py`, `whatsapp.py`, `base.py` (SQLite y cola), `eventos.py` (n8n), `contenido.py` (lo que se edita desde el panel), `servidor.py`, `config.py`, `panel/` |
| `clientes/` | Una carpeta por negocio: `config.json` y `conocimiento.md`. Hay dos de ejemplo, ficticios |
| `n8n/` | Flujos para importar |
| `herramientas/` | Simulador y servicios de mentira |
| `pruebas/` | Pruebas unitarias y del flujo entero |
| `docs/` | [Etapas](docs/etapas.md), [cómo adaptarlo a un cliente](docs/adaptar.md) e [instalación](docs/instalar.md) |

## Reglas de WhatsApp a tener en cuenta

- El texto libre solo se puede enviar dentro de las **24 horas** del último mensaje del cliente. Después hace falta una plantilla aprobada (etapa 5). El bot y el panel respetan ese límite.
- Un usuario puede ocultar su número: llega solo un identificador. El bot lo contempla, pero en esos leads no hay teléfono.
- Las condiciones de WhatsApp prohíben ofrecer asistentes de IA de uso general. Un bot que atiende a los clientes de un negocio está permitido; por eso las instrucciones lo limitan a los temas del negocio.
- Meta cobra las respuestas desde el 1/10/2026, también dentro de las 24 horas: los primeros 1.000 mensajes por mes de cada número son gratis y después se paga cada uno, según el país. Hay que cargar un medio de pago en Meta ([precios](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)).
- Las charlas pasan por el proveedor de IA. **Con clientes reales, no usar la capa gratuita de Gemini**: Google puede usar lo que se le manda para mejorar sus modelos.
