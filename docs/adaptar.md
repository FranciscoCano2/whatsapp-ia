# Adaptar el bot a un cliente

1. Copiar `clientes/ventas-ejemplo` (o `soporte-ejemplo`) a `clientes/<nombre>`.
2. Escribir `conocimiento.md`: precios, plazos, políticas, preguntas frecuentes. **Lo que no está ahí, el bot no lo sabe y deriva.** Hasta 40.000 caracteres; va entero en cada consulta, así que cuanto más corto, más barato.
3. Completar `config.json` (abajo).
4. Charlar en el simulador: `python -m herramientas.simulador clientes/<nombre>`. Si falta algo en la configuración, dice qué clave.
5. Instalar una copia por cliente: cada uno con su contenedor, su base y sus claves.

No hace falta tocar el código. Si un repo es público, la carpeta de un cliente real no va ahí: se monta desde afuera y se apunta con `BOT_CLIENTE`.

## config.json

| Clave | Para qué |
|---|---|
| `negocio.nombre`, `negocio.descripcion` | Quién es el negocio |
| `asistente.nombre`, `asistente.tono` | Cómo se presenta y cómo habla |
| `horario.zona`, `horario.dias` | Zona horaria y tramos (`"lun": ["09:00-13:00", "16:00-20:00"]`). Un día que falta está cerrado |
| `mensajes.bienvenida` | Va antes de la primera respuesta a cada contacto nuevo. Opcional |
| `mensajes.no_texto` | Respuesta a audios, fotos sin texto y stickers |
| `mensajes.baja` | Respuesta a «BAJA» (deja de recibir recordatorios) |
| `respuestas_fijas` | Texto exacto si una pregunta corta (hasta 60 letras) contiene alguna frase. No importan mayúsculas ni tildes |
| `datos_a_pedir` | Qué averiguar en la charla: `clave: descripción` |
| `derivacion.palabras` | Frases que pasan a una persona sin consultar a la IA |
| `derivacion.cuando` | Situaciones en las que la IA tiene que derivar |
| `derivacion.en_horario`, `derivacion.fuera_de_horario` | Aviso al cliente al derivar |
| `derivacion.horas_sin_persona` | Si nadie actuó en ese tiempo y el cliente vuelve a escribir, contesta el bot |
| `seguimiento.horas`, `seguimiento.texto` | Recordatorio a quien dejó datos y se calló. Menos de 23 horas; sin la sección, no hay |
| `limites.espera_segundos` | Cuánto espera por si el cliente sigue escribiendo |
| `limites.respuestas_por_dia`, `limites.respuestas_por_dia_total` | Tope por charla y en total; al llegar, deriva |
| `limites.dias_de_retencion` | A los cuántos días sin actividad se borra una charla |

## Lo que edita el negocio

Desde el panel, en «Editar respuestas», el negocio cambia la bienvenida, las respuestas fijas y la información, sin reiniciar nada. **Lo guardado ahí manda sobre los archivos**: si después se cambia `conocimiento.md` o esas claves de `config.json`, no se ve hasta tocar «Volver a la versión original».

## Otro modelo de IA

Sirve cualquier API compatible con `/chat/completions` de OpenAI que admita `response_format: json_object`. En el entorno:

```
IA_PROVEEDORES=otra,groq
IA_OTRA_URL=https://api.ejemplo.com/v1
IA_OTRA_MODELO=nombre-del-modelo
IA_OTRA_PARAMETROS={"temperature": null}
```

La clave va en el secreto `ia_otra`. `PARAMETROS` es opcional: agrega o, con `null`, saca campos del pedido. Se prueban en orden.

## Otra integración

El bot le manda a n8n dos eventos, `derivacion` y `lead`, con `cliente`, `conversacion`, `nombre`, `telefono`, `usuario_id`, `motivo`, `datos`, `resumen` y `panel`. Para sumar un CRM, Telegram o Slack, se agrega un nodo en el flujo; el bot no cambia. `lead` se repite cada vez que aparece un dato nuevo: conviene actualizar por `conversacion`, como hace la planilla.
