import { initializeApp } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js";
import { getAuth, GoogleAuthProvider, onAuthStateChanged, signInWithPopup, signOut }
  from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { getFirestore, collection, query, orderBy, limit, getDocs, doc, getDoc }
  from "https://www.gstatic.com/firebasejs/13.5.1/firebase-firestore.js";
import { firebaseConfig, puenteUrl } from "./firebase-config.js";

const DEPOSITO = [-38.88966, -68.10383];
const COLORES = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#8c564b", "#e377c2",
  "#7f7f7f", "#bcbd22", "#005f73", "#ae2012", "#3a5a40", "#6a4c93", "#ca6702", "#0a9396", "#9b2226", "#588157",
  "#3d405b", "#e07a5f", "#264653", "#2a9d8f", "#e76f51", "#457b9d", "#8338ec", "#fb5607"];

const app = initializeApp(firebaseConfig);
const auth = getAuth(app);
const db = getFirestore(app);
const $ = (id) => document.getElementById(id);

// Todo lo que viene de las planillas se escribe con textContent / escapado.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (x, d = 1) => Number(x || 0).toLocaleString("es-AR", { maximumFractionDigits: d });

let mapa, capas = [], capaZonas = null, corridaActual = null;

$("entrar").addEventListener("click", () => signInWithPopup(auth, new GoogleAuthProvider()).catch(mostrarError));
$("salir").addEventListener("click", () => signOut(auth));
$("corrida").addEventListener("change", (e) => cargarCorrida(e.target.value));
$("csv").addEventListener("click", descargarCsv);
$("optimizar").addEventListener("click", abrirOptimizar);
$("formOptimizar").addEventListener("submit", lanzarCorrida);
$("verZonas").addEventListener("change", (e) => {
  if (!capaZonas) return;
  if (e.target.checked) capaZonas.addTo(mapa); else capaZonas.remove();
});

onAuthStateChanged(auth, async (u) => {
  $("login").hidden = !!u;
  $("app").hidden = !u;
  $("controles").hidden = !u;
  if (!u) return;
  $("usuario").textContent = u.email;
  if (!mapa) iniciarMapa();
  try {
    await listarCorridas();
  } catch (e) {
    await signOut(auth);
    mostrarError(e.code === "permission-denied"
      ? new Error(`La cuenta ${u.email} no tiene acceso a LoToROS. Pedile a Darian que la habilite.`) : e);
  }
});

function mostrarError(e) {
  $("error").hidden = false;
  $("error").textContent = e.message || String(e);
}

function iniciarMapa() {
  mapa = L.map("mapa", { preferCanvas: true }).setView(DEPOSITO, 11);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "© OpenStreetMap",
  }).addTo(mapa);
  L.marker(DEPOSITO, { zIndexOffset: 1000, icon: L.divIcon({ className: "", html: '<span class="deposito">CD</span>' }) }).addTo(mapa);
}

async function listarCorridas() {
  const q = query(collection(db, "corridas"), orderBy("creada", "desc"), limit(30));
  const snap = await getDocs(q);
  const sel = $("corrida");
  sel.replaceChildren();
  snap.forEach((d) => {
    const x = d.data();
    const creada = x.creada?.toDate?.().toLocaleString("es-AR", { dateStyle: "short", timeStyle: "short" }) ?? "";
    const op = document.createElement("option");
    op.value = d.id;
    op.textContent = `${x.fecha} · ${x.modo === "ocupacion" ? "Ocupación máxima" : "Salen todos"} · ${creada}`;
    sel.append(op);
  });
  if (sel.options.length) cargarCorrida(sel.value);
  else $("totales").textContent = "Todavía no hay corridas.";
}

async function cargarCorrida(id) {
  const d = await getDoc(doc(db, "corridas", id));
  corridaActual = { id, ...d.data() };
  pintar(corridaActual);
}

function pintarZonas(c) {
  if (capaZonas) capaZonas.remove();
  capaZonas = null;
  let geo;
  try { geo = JSON.parse(c.zonas_geo || "null"); } catch { geo = null; }
  if (!geo?.zonas?.length) return;
  capaZonas = L.layerGroup();
  geo.zonas.forEach((z) => {
    const anillos = z.anillos.map((a) => a.map(([lng, lat]) => [lat, lng]));
    L.polygon(anillos, { color: "#344054", weight: 1.5, opacity: .7, fillColor: "#98a2b3", fillOpacity: .08, interactive: false })
      .addTo(capaZonas);
    const centro = L.polygon(anillos).getBounds().getCenter();
    L.marker(centro, { interactive: false, keyboard: false,
      icon: L.divIcon({ className: "", iconSize: null, html: `<span class="etq-zona">${esc(z.nombre)}</span>` }) }).addTo(capaZonas);
  });
  if ($("verZonas").checked) capaZonas.addTo(mapa);
}

function pintar(c) {
  capas.forEach((l) => l.remove());
  capas = [];
  pintarZonas(c);
  const r = c.resumen || {};
  $("totales").innerHTML = [
    [r.viajes, "viajes"], [num(r.pallets_ruteados) + " / " + num(r.flota_pallets, 0), "pallets / flota"],
    [Math.round((r.ocupacion_media || 0) * 100) + "%", "ocupación media"],
    [r.paradas_ruteadas, "paradas ruteadas"], [r.paradas_sin_rutear, "sin rutear"], [num(r.km_total, 0) + " km", "recorrido total"],
    ...(r.fuera_de_frecuencia != null ? [[r.fuera_de_frecuencia, "fuera de frecuencia"], [r.fuera_de_horario ?? 0, "llegan tarde"], [r.zonas || "", "zonas"]] : []),
  ].map(([v, t]) => `<div class="total"><b>${esc(v)}</b><span>${esc(t)}</span></div>`).join("");

  const cont = $("tarjetas");
  cont.replaceChildren();
  const limites = L.latLngBounds([DEPOSITO]);
  const colorDe = {};
  (c.viajes || []).forEach((v, i) => {
    const color = colorDe[v.patente] ??= COLORES[Object.keys(colorDe).length % COLORES.length];
    const puntos = v.geometria ? decodificar(v.geometria) : [DEPOSITO, ...v.paradas.map((p) => [p.lat, p.lng]), DEPOSITO];
    const grupo = L.layerGroup().addTo(mapa);
    L.polyline(puntos, { color, weight: 3, opacity: .8, dashArray: v.vuelta > 1 ? "6 6" : null }).addTo(grupo);
    v.paradas.forEach((p, n) => {
      limites.extend([p.lat, p.lng]);
      L.marker([p.lat, p.lng], { icon: L.divIcon({ className: "", iconSize: [22, 22],
        html: `<span class="num${p.fuera_de_frecuencia ? " frec-num" : ""}" style="--color:${color}">${n + 1}</span>` }) })
        .bindPopup(popup(p, v, n + 1)).addTo(grupo);
    });
    capas.push(grupo);
    cont.append(tarjeta(v, color, grupo));
  });

  if ((c.sin_rutear || []).length) {
    const grupo = L.layerGroup().addTo(mapa);
    c.sin_rutear.forEach((p) => {
      L.marker([p.lat, p.lng], { icon: L.divIcon({ className: "", iconSize: [22, 22], html: '<span class="num x">×</span>' }) })
        .bindPopup(popup(p)).addTo(grupo);
    });
    capas.push(grupo);
    cont.append(tarjetaSinRutear(c.sin_rutear, grupo));
  }
  if (limites.isValid()) mapa.fitBounds(limites, { padding: [20, 20] });
}

// Polyline de Google (precisión 5), como la devuelve OSRM.
function decodificar(str) {
  const out = [];
  let i = 0, lat = 0, lng = 0;
  while (i < str.length) {
    for (const eje of [0, 1]) {
      let res = 0, sh = 0, b;
      do { b = str.charCodeAt(i++) - 63; res |= (b & 0x1f) << sh; sh += 5; } while (b >= 0x20);
      const d = res & 1 ? ~(res >> 1) : res >> 1;
      if (eje === 0) lat += d; else lng += d;
    }
    out.push([lat / 1e5, lng / 1e5]);
  }
  return out;
}

function popup(p, v, n) {
  const cab = v ? `<b>${esc(v.patente)}${v.vuelta > 1 ? " · 2.ª vuelta" : ""} · parada ${n}</b><br>` : "<b>Sin rutear</b><br>";
  return cab + `${esc(p.cliente)} · ${esc(p.nombre)}<br>` +
    (p.llegada ? `Llegada ${esc(p.llegada)}${p.fuera_de_horario ? ' <b style="color:#b42318">fuera de horario</b>' : ""}<br>` : "") +
    (p.horario ? `Horario ${esc(p.horario)}<br>` : "") + (p.nota_horario ? `<i>${esc(p.nota_horario)}</i><br>` : "") +
    `${num(p.pallets, 2)} pallets · ${esc(p.bultos)} bultos · ${num(p.kg, 0)} kg` +
    (p.fuera_de_frecuencia ? `<br><b style="color:#b54708">Fuera de su frecuencia (${esc(p.frecuencia)})</b>` : "") +
    (p.parte ? `<br>Pedido dividido: parte ${esc(p.parte)}` : "") + (p.motivo ? `<br>${esc(p.motivo)}` : "");
}

function tarjeta(v, color, grupo) {
  const t = document.createElement("article");
  t.className = "tarjeta";
  t.style.setProperty("--color", color);
  const ocup = Math.round(v.ocupacion * 100);
  t.innerHTML = `
    <h3>${esc(v.patente)} <span class="etiqueta ${v.vuelta > 1 ? "v2" : ""}">Viaje ${esc(v.vuelta)}</span></h3>
    <div class="zona" title="${esc((v.zonas || []).join(", "))}">Zona: ${esc((v.zonas || []).join(", ") || "—")}</div>
    <div class="barra-ocup"><i style="width:${Math.min(ocup, 100)}%"></i></div>
    <div class="datos">
      <span><b>${num(v.pallets)}</b>/${num(v.capacidad, 0)} pallets</span><span><b>${ocup}%</b> ocup.</span><span><b>${v.paradas.length}</b> clientes</span>
      <span><b>${num(v.bultos, 0)}</b> bultos</span><span><b>${num(v.kg, 0)}</b> kg</span><span><b>${num(v.km)}</b> km</span>
      <span>Sale <b>${esc(v.salida)}</b></span><span>Vuelve <b>${esc(v.regreso)}</b></span>
      <span><b>${v.paradas.filter((p) => p.fuera_de_horario).length}</b> tarde</span>
      ${v.paradas.some((p) => p.fuera_de_frecuencia) ? `<span class="frec" style="grid-column: span 3"><b>${v.paradas.filter((p) => p.fuera_de_frecuencia).length}</b> fuera de frecuencia</span>` : ""}
    </div>
    <ol class="paradas" hidden>${v.paradas.map((p, n) => `
      <li><span>${n + 1}</span><span>${esc(p.nombre || p.cliente)}${p.fuera_de_frecuencia ? ` <span class="frec" title="Frecuencia ${esc(p.frecuencia)}">⚑ ${esc(p.frecuencia)}</span>` : ""}</span>
      <span class="${p.fuera_de_horario ? "tarde" : ""}" title="${esc(p.horario ? "Horario " + p.horario : "Sin ventana horaria")}">${esc(p.llegada)}${p.horario ? `<small> · ${esc(p.horario.replace(/ a /g, "–"))}</small>` : ""}</span></li>`).join("")}</ol>`;
  t.addEventListener("click", () => enfocar(t, grupo));
  return t;
}

function tarjetaSinRutear(lista, grupo) {
  const t = document.createElement("article");
  t.className = "tarjeta sin-rutear";
  const pal = lista.reduce((a, p) => a + p.pallets, 0);
  t.innerHTML = `<h3>Sin rutear <span class="etiqueta">${lista.length}</span></h3>
    <div class="zona">${num(pal)} pallets que no entran en la flota del día</div>
    <ol class="paradas" hidden>${lista.map((p) => `<li><span>×</span><span>${esc(p.nombre || p.cliente)}</span><span>${num(p.pallets, 2)}</span></li>`).join("")}</ol>`;
  t.addEventListener("click", () => enfocar(t, grupo));
  return t;
}

function enfocar(t, grupo) {
  const activa = t.classList.contains("activa");
  document.querySelectorAll(".tarjeta").forEach((x) => { x.classList.remove("activa"); x.querySelector(".paradas").hidden = true; });
  capas.forEach((l) => l.addTo(mapa));
  if (activa) return;
  t.classList.add("activa");
  t.querySelector(".paradas").hidden = false;
  capas.forEach((l) => { if (l !== grupo) l.remove(); });
  const b = L.latLngBounds([DEPOSITO]);
  grupo.eachLayer((l) => l.getLatLng && b.extend(l.getLatLng()));
  mapa.fitBounds(b, { padding: [30, 30] });
}

function descargarCsv() {
  if (!corridaActual?.csv) return;
  const blob = new Blob(["\ufeff" + corridaActual.csv], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `lotoros-${corridaActual.fecha}-${corridaActual.modo}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

// ------------------------------------------------------------ botón "Optimizar rutas"
const REPO = "JorgevichDarian/lotoros";
const PAGINA_WORKFLOW = `https://github.com/${REPO}/actions/workflows/ruteo.yml`;

function abrirOptimizar() {
  const manana = new Date(Date.now() + 86400000);
  const local = new Date(manana.getTime() - manana.getTimezoneOffset() * 60000);
  if (!$("optFecha").value) $("optFecha").value = local.toISOString().slice(0, 10);
  $("optEstado").textContent = puenteUrl ? "" : "Todavía no está conectado el lanzador: se abre GitHub para correrlo desde ahí.";
  $("optLanzar").disabled = false;
  $("dlgOptimizar").showModal();
}

async function lanzarCorrida(ev) {
  if (ev.submitter?.value !== "ok") return;
  ev.preventDefault();
  const fecha = $("optFecha").value, modo = $("optModo").value;
  if (!puenteUrl) {
    window.open(PAGINA_WORKFLOW, "_blank", "noopener");
    $("dlgOptimizar").close();
    return;
  }
  $("optLanzar").disabled = true;
  $("optEstado").textContent = "Enviando…";
  try {
    const idToken = await auth.currentUser.getIdToken();
    // text/plain evita la consulta previa CORS, que Apps Script no responde
    const r = await fetch(puenteUrl, { method: "POST", headers: { "Content-Type": "text/plain" },
      body: JSON.stringify({ idToken, fecha, modo }) });
    const res = await r.json();
    if (!res.ok) throw new Error(res.error || "No se pudo lanzar la corrida");
    $("dlgOptimizar").close();
    esperarCorrida(fecha);
  } catch (e) {
    $("optEstado").textContent = e.message || String(e);
    $("optLanzar").disabled = false;
  }
}

// El cálculo tarda unos 5 minutos. Se mira el estado en la API pública de GitHub (el repo es
// público y la respuesta solo trae el estado) y al terminar se recarga la lista de corridas.
async function esperarCorrida(fecha) {
  const aviso = document.createElement("span");
  aviso.className = "calculando";
  $("controles").prepend(aviso);
  const desde = Date.now() - 60000;
  const textos = { queued: "en cola", in_progress: "calculando", waiting: "en cola", requested: "en cola", pending: "en cola" };
  for (let i = 0; i < 80; i++) {
    try {
      const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/ruteo.yml/runs?per_page=3&event=workflow_dispatch`);
      const run = (await r.json()).workflow_runs?.find((x) => Date.parse(x.created_at) >= desde);
      if (run?.status === "completed") {
        aviso.remove();
        if (run.conclusion === "success") { await listarCorridas(); return; }
        alertar(`La corrida del ${fecha} falló. Revisá el detalle en GitHub.`);
        return;
      }
      aviso.textContent = `Optimizando ${fecha}: ${run ? textos[run.status] || run.status : "en cola"}…`;
    } catch { aviso.textContent = `Optimizando ${fecha}…`; }
    await new Promise((ok) => setTimeout(ok, 15000));
  }
  aviso.textContent = "La corrida sigue en curso: recargá la página en unos minutos.";
}

function alertar(texto) {
  $("totales").prepend(Object.assign(document.createElement("p"), { className: "error", textContent: texto }));
}

// ------------------------------------------------------------ aviso de corrida nueva
// La lista se carga al entrar; si después alguien corre el ruteo, se avisa en la barra.
async function hayNueva() {
  if (!auth.currentUser) return;
  try {
    const snap = await getDocs(query(collection(db, "corridas"), orderBy("creada", "desc"), limit(1)));
    const id = snap.docs[0]?.id;
    const sel = $("corrida");
    if (!id || !sel.options.length || sel.options[0].value === id || $("avisoNueva")) return;
    const b = document.createElement("button");
    b.id = "avisoNueva";
    b.className = "btn";
    b.textContent = "Hay una corrida nueva · Ver";
    b.addEventListener("click", async () => { b.remove(); await listarCorridas(); });
    $("controles").prepend(b);
  } catch { /* sin conexión: se reintenta */ }
}
setInterval(hayNueva, 120000);
window.addEventListener("focus", hayNueva);
