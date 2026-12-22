"use strict";
// Panel de conversaciones. Todo texto de clientes se pinta con textContent, nunca como HTML.

const CADA = 4000;
const AUTORES = { cliente: "Cliente", bot: "Bot", persona: "Persona" };
const ESTADOS = { sent: "enviado", delivered: "entregado", read: "leído", failed: "no se entregó" };
const $ = (id) => document.getElementById(id);

let actual = null;        // id de la conversación abierta
let modo = "bot";
let etiquetas = {};
let huella = "";          // para no redibujar los mensajes si no cambiaron

async function api(ruta, datos) {
  const opciones = datos === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Panel": "1" },
    body: JSON.stringify(datos),
  };
  const r = await fetch("/api/" + ruta, opciones);
  const cuerpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(cuerpo.error || "El servidor respondió con un error (" + r.status + ").");
  return cuerpo;
}

function crear(etiqueta, clase, texto) {
  const e = document.createElement(etiqueta);
  if (clase) e.className = clase;
  if (texto !== undefined) e.textContent = texto;
  return e;
}

const nombreDe = (c) => c.nombre || c.telefono || "Sin nombre";
const cuando = (s) => new Date(s * 1000).toLocaleString("es", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });

function pintarLista(conversaciones) {
  const enfocada = document.activeElement?.dataset?.id;
  $("lista").replaceChildren(...conversaciones.map((c) => {
    const boton = crear("button", c.espera ? "espera" : "");
    boton.type = "button";
    boton.dataset.id = c.id;
    boton.setAttribute("aria-current", String(c.id === actual));
    boton.append(crear("b", "", nombreDe(c)), crear("span", "hora", cuando(c.ultimo_mensaje)),
      crear("span", "ultimo", c.ultimo_texto || "Mensaje sin texto"),
      crear("span", "marca", c.espera ? "Espera respuesta" : c.modo === "persona" ? "Con persona" : ""));
    boton.addEventListener("click", () => { location.hash = c.id; });
    const li = crear("li");
    li.append(boton);
    return li;
  }));
  if (enfocada) $("lista").querySelector(`[data-id="${enfocada}"]`)?.focus();
}

function pintarCharla({ conversacion: c, mensajes }) {
  modo = c.modo;
  $("nombre").textContent = nombreDe(c);
  $("detalle").textContent = [c.telefono && "+" + c.telefono, modo === "persona" ? c.motivo : "Responde el bot"].filter(Boolean).join(" · ");
  $("modo").textContent = modo === "persona" ? "Devolver al bot" : "Tomar conversación";
  $("datos").replaceChildren(...Object.entries(c.datos).map(([clave, valor]) => {
    const div = crear("div");
    div.append(crear("dt", "", (etiquetas[clave] || clave) + ": "), crear("dd", "", valor));
    return div;
  }));
  const nueva = JSON.stringify(mensajes.map((m) => [m.id, m.estado]));
  if (nueva === huella) return;
  huella = nueva;
  const caja = $("mensajes");
  const abajo = caja.scrollHeight - caja.scrollTop - caja.clientHeight < 80;
  caja.replaceChildren(...mensajes.map((m) => {
    const li = crear("li", m.autor);
    li.append(crear("p", "", m.texto || "[" + m.tipo + "]"),
      crear("small", "", [AUTORES[m.autor], cuando(m.creado), ESTADOS[m.estado]].filter(Boolean).join(" · ")));
    return li;
  }));
  if (abajo) caja.scrollTop = caja.scrollHeight;
}

async function actualizar() {
  try {
    if (actual) {
      const id = actual;
      if (!Object.keys(etiquetas).length) etiquetas = (await api("conversaciones")).etiquetas;
      const charla = await api("conversaciones/" + id);
      if (id !== actual) return;
      pintarCharla(charla);
      if (charla.conversacion.sin_leer && !document.hidden) await api(`conversaciones/${id}/leida`, {});
    }
    const todo = await api("conversaciones");
    etiquetas = todo.etiquetas;
    $("negocio").textContent = todo.negocio;
    pintarLista(todo.conversaciones);
    $("aviso").textContent = "";
  } catch (e) {
    $("aviso").textContent = e instanceof TypeError ? "Sin conexión con el servidor. Reintentando…" : e.message;
  }
}

function abrir() {
  const id = Number(location.hash.slice(1)) || null;
  if (id !== actual) $("texto").value = "";
  actual = id;
  huella = "";
  $("mensajes").replaceChildren();
  $("charla").hidden = !id;
  $("vacio").hidden = Boolean(id);
  document.querySelector("main").classList.toggle("abierta", Boolean(id));
  return actualizar();
}

async function accion(boton, ruta, datos) {
  boton.disabled = true;
  try {
    await api(`conversaciones/${actual}/${ruta}`, datos);
    await actualizar();
    return true;
  } catch (e) {
    $("aviso").textContent = e.message;
    return false;
  } finally {
    boton.disabled = false;
  }
}

$("volver").addEventListener("click", () => { location.hash = ""; });
$("modo").addEventListener("click", (e) => accion(e.currentTarget, "modo", { modo: modo === "bot" ? "persona" : "bot" }));
$("escribir").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (await accion(e.submitter, "mensaje", { texto: $("texto").value })) $("texto").value = "";
});
$("texto").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("escribir").requestSubmit($("escribir").querySelector("[type=submit]"));
  }
});
window.addEventListener("hashchange", abrir);
(async function ciclo() {
  await abrir();
  for (;;) {
    await new Promise((r) => setTimeout(r, CADA));
    if (!document.hidden) await actualizar();
  }
})();
