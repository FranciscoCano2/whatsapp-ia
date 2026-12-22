"use strict";
// Edición de lo que contesta el bot. Al guardar se aplica en el acto.

const $ = (id) => document.getElementById(id);
let sinGuardar = false;

async function api(datos) {
  const opciones = datos && {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Panel": "1" },
    body: JSON.stringify(datos),
  };
  const r = await fetch("/api/contenido", opciones);
  const cuerpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(cuerpo.error || "El servidor respondió con un error (" + r.status + ").");
  return cuerpo;
}

function agregarFija({ nombre = "", si_contiene = [], texto = "" } = {}) {
  const caja = $("fija").content.firstElementChild.cloneNode(true);
  caja.querySelector("[name=nombre]").value = nombre;
  caja.querySelector("[name=frases]").value = si_contiene.join("\n");
  caja.querySelector("[name=texto]").value = texto;
  caja.querySelector("button").addEventListener("click", () => {
    caja.remove();
    sinGuardar = true;
    $("agregar").focus();
  });
  $("fijas").append(caja);
  return caja;
}

function pintar(contenido) {
  $("bienvenida").value = contenido.bienvenida;
  $("conocimiento").value = contenido.conocimiento;
  $("fijas").replaceChildren();
  contenido.respuestas_fijas.forEach(agregarFija);
  $("restaurar").hidden = !contenido.editado;
  sinGuardar = false;
}

function leerFormulario() {
  return {
    bienvenida: $("bienvenida").value,
    conocimiento: $("conocimiento").value,
    respuestas_fijas: [...$("fijas").children].map((caja) => ({
      nombre: caja.querySelector("[name=nombre]").value,
      si_contiene: caja.querySelector("[name=frases]").value.split("\n").map((f) => f.trim()).filter(Boolean),
      texto: caja.querySelector("[name=texto]").value,
    })),
  };
}

async function intentar(accion, exito) {
  const botones = document.querySelectorAll("button");
  botones.forEach((b) => { b.disabled = true; });
  try {
    pintar(await accion());
    $("aviso").textContent = exito;
  } catch (e) {
    $("aviso").textContent = e instanceof TypeError ? "Sin conexión con el servidor. No se guardó nada." : e.message;
  } finally {
    botones.forEach((b) => { b.disabled = false; });
  }
}

$("contenido").addEventListener("input", () => { sinGuardar = true; $("aviso").textContent = "Hay cambios sin guardar."; });
$("contenido").addEventListener("submit", (e) => {
  e.preventDefault();
  intentar(() => api(leerFormulario()), "Cambios guardados. El bot ya los usa.");
});
$("agregar").addEventListener("click", () => {
  sinGuardar = true;
  agregarFija().querySelector("input").focus();
});
$("restaurar").addEventListener("click", () => {
  if (confirm("Se pierden todos los cambios hechos desde esta página. ¿Volver a la versión original?")) {
    intentar(() => api({ restaurar: true }), "Se restauró la versión original.");
  }
});
window.addEventListener("beforeunload", (e) => { if (sinGuardar) e.preventDefault(); });
$("contenido").querySelector("[type=submit]").disabled = true;    // hasta que cargue, para no guardar vacío
intentar(() => api(), "").then(() => { $("contenido").querySelector("[type=submit]").disabled = !$("conocimiento").value; });
