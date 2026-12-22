# Instalar

En arya, los Quadlets, la ruta de Caddy y los pasos del servidor están en [arya-web](https://github.com/FranciscoCano2/arya-web), sección «Bot de WhatsApp» del README. Acá va lo que vale para cualquier servidor.

## Meta

1. En https://developers.facebook.com crear una app con WhatsApp. Trae un número de prueba para escribirles a unos pocos celulares autorizados.
2. Anotar el **identificador del número** (no es el teléfono) y la **clave secreta de la app**.
3. El token de la pantalla de inicio es temporal. Para dejarlo andando, crear un usuario del sistema y un token con el permiso `whatsapp_business_messaging`.
4. Con el bot ya publicado, en WhatsApp → Configuración: URL `https://SERVIDOR/whatsapp/webhook`, el token de verificación (uno inventado, el mismo del secreto `meta_verificacion`) y suscribirse al campo `messages`.

## El bot

Se arranca con `python3 -I arrancar.py`. Escucha en dos puertos: **8000**, el único que se publica en Internet (solo `/whatsapp/*`), y **8001**, el panel, que va por red privada o VPN y con HTTPS.

| Variable | Valor |
|---|---|
| `BOT_CLIENTE` | Carpeta del cliente |
| `BOT_DB` | Archivo de la base. Por defecto `/datos/bot.db` |
| `META_TELEFONO_ID` | Identificador del número |
| `IA_PROVEEDORES` | Por defecto `groq,gemini`. Ver [adaptar.md](adaptar.md) |
| `N8N_URL` | Webhook de n8n. Sin esto, no manda avisos |
| `PANEL_URL` | Dirección del panel, para el enlace de los avisos |

Los secretos son archivos en `/run/secrets/`: `meta_token`, `meta_app_secret`, `meta_verificacion`, `panel_clave`, `n8n_token` y uno `ia_<proveedor>` por cada IA.

## n8n

1. Importar los flujos de `n8n/`. La nota dentro de cada uno dice qué credenciales crear y qué cambiar.
2. Publicarlos.
3. Escribirle al número «quiero hablar con una persona»: la charla aparece en el panel y llega el correo.

Los flujos todavía no se probaron en un n8n real.
