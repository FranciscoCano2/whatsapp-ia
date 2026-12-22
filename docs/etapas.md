# Etapas

| Etapa | Qué incluye | Terminada cuando | Estado |
|---|---|---|---|
| 1. Núcleo | Webhook, IA con respaldo, bienvenida, respuestas fijas, paso a una persona, panel con edición de contenido, datos del interesado, seguimiento, simulador | Las pruebas pasan y se puede charlar en el simulador | Hecha |
| 2. WhatsApp de prueba | App en Meta con número de prueba, claves de IA reales, ajuste de las instrucciones con charlas reales | Un celular real conversa con el bot y es derivado | Falta |
| 3. Servidor | Repo en GitHub, integración en `arya-web` (Caddy, `desplegar.sh`), n8n con correo y Google Sheets | Una derivación llega por correo y un lead aparece en la planilla | Rama `feat/whatsapp-ia` de `arya-web`, sin instalar |
| 4. Portfolio | Página `/whatsapp` en `arya-web` (ES y EN) con el caso, capturas y una demo | Se puede mandar el enlace en una propuesta | Página con demo guiada en la rama `feat/pagina-whatsapp` y con IA en `feat/demo-ia`, sin publicar. Falta el examen con la IA real |
| 5. Según el cliente | Plantillas aprobadas, audios transcriptos, fotos, turnos en Google Calendar, CRM, stock en vivo, métricas | Cada una se cotiza aparte | Falta |

## Qué cubre de cada pedido

Según el texto de los pedidos, leído el 22/12/2026. Todos piden ejemplos de trabajos anteriores en la propuesta: para eso es la etapa 4.

| Pedido | Lo que pide | Con qué se resuelve | Aparte del código |
|---|---|---|---|
| [WhatsApp Business con IA](https://www.workana.com/job/automatizacion-de-whatsapp-business-con-inteligencia-artificial) (medio) | API de WhatsApp, IA para consultas frecuentes, flujos básicos, paso a un operador, pruebas | Etapas 1 a 3 | Proponer plataforma y plazos |
| [Chatbot con IA](https://www.workana.com/job/desarrollo-e-integracion-de-chatbot-con-inteligencia-artificial-para-whatsapp-business) (medio) | Atención 24/7, preguntas frecuentes, bienvenida, paso a una persona con alerta cuando quiere comprar, panel para editar respuestas | Etapas 1 a 3; `mensajes.bienvenida`, «Editar respuestas» y aviso por n8n | Capacitación breve |
| [Respuestas automáticas](https://www.workana.com/job/redaccion-y-configuracion-de-respuestas-automaticas-con-ia-en-whatsapp) (chico) | Redactar un flujo de atención completo, con tono empático y persuasivo, y configurarlo | `asistente.tono`, `respuestas_fijas`, `conocimiento.md` | Casi todo es redacción |
| [Respuestas para ventas](https://www.workana.com/job/automatizacion-de-respuestas-en-whatsapp-con-inteligencia-artificial-para-ventas) (chico) | Agente con OpenAI u otro modelo, consultas frecuentes, calificar interesados, guiar a la compra | `clientes/ventas-ejemplo`: `datos_a_pedir`, planilla de leads, seguimiento | Ajuste con charlas reales |

La disponibilidad de productos sale de lo escrito en la información del negocio. Leer el stock en vivo de un sistema es etapa 5.
