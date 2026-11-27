/* Garden Together: lógica de la interfaz.
 * Habla con el backend de Python (FastAPI). Si el servidor no responde,
 * entra en "modo demo" con datos simulados para poder probar la interfaz. */

const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

// ---------- Configuración guardada en el navegador ----------
const almacen = {
  leer(clave, defecto) { try { const v = localStorage.getItem(clave); return v === null ? defecto : JSON.parse(v); } catch { return defecto; } },
  escribir(clave, valor) { try { localStorage.setItem(clave, JSON.stringify(valor)); } catch { /* sin almacenamiento */ } },
};

const config = {
  api: almacen.leer("gt.api", location.protocol.startsWith("http") ? "" : "http://localhost:8000"),
  umbral: almacen.leer("gt.umbral", 0.6),
  guardar: almacen.leer("gt.guardar", true),
  ubicacion: almacen.leer("gt.ubicacion", { lat: 19.4326, lon: -99.1332 }), // CDMX por defecto
};

const estado = {
  modo: "demo",          // "api" o "demo"
  plantas: [],
  jardin: [],
  seleccion: null,       // id del elemento del jardín seleccionado
  foto: null,            // URL de la última foto analizada
  stream: null,
};

// ---------- Capa de datos: servidor real o demo ----------
async function pedir(ruta, opciones = {}, espera = 15000) {
  const control = new AbortController();
  const t = setTimeout(() => control.abort(), espera);
  try {
    const r = await fetch(config.api + ruta, { ...opciones, signal: control.signal });
    if (!r.ok) {
      const cuerpo = await r.json().catch(() => ({}));
      throw new Error(cuerpo.detail || `Error ${r.status}`);
    }
    return r.json();
  } finally { clearTimeout(t); }
}

const api = {
  async conectar() {
    try {
      const info = await pedir("/api/estado", {}, 2500);
      estado.modo = "api";
      estado.plantas = await pedir("/api/plantas");
      estado.jardin = await pedir("/api/jardin");
      return info;
    } catch {
      estado.modo = "demo";
      estado.plantas = window.PLANTAS_DEMO || [];
      estado.jardin = almacen.leer("gt.jardin", []);
      return null;
    }
  },

  async identificar(blob) {
    if (estado.modo === "api") {
      const datos = new FormData();
      datos.append("imagen", blob, "foto.jpg");
      datos.append("guardar", config.guardar);
      return pedir("/api/identificar", { method: "POST", body: datos }, 30000);
    }
    await new Promise((r) => setTimeout(r, 1400));
    const mezcla = [...estado.plantas].sort(() => Math.random() - 0.5).slice(0, 3);
    const confs = [0.55 + Math.random() * 0.42, Math.random() * 0.2, Math.random() * 0.08].sort((a, b) => b - a);
    return { modo: "demo", escaneo_id: null,
      resultados: mezcla.map((p, i) => ({ clase: p.id, confianza: confs[i], planta: p })) };
  },

  async retro(escaneoId, correcta, plantaReal) {
    if (estado.modo !== "api" || !escaneoId) return;
    await pedir(`/api/escaneos/${escaneoId}/retro`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ correcta, planta_real: plantaReal }),
    });
  },

  async agregar(plantaId) {
    if (estado.modo === "api") {
      const item = await pedir("/api/jardin", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ planta_id: plantaId }) });
      estado.jardin.push(item);
    } else {
      estado.jardin.push({ id: crypto.randomUUID?.() || String(Date.now()), planta_id: plantaId, ultimo_riego: hoyISO() });
      almacen.escribir("gt.jardin", estado.jardin);
    }
  },

  async regar(itemId) {
    if (estado.modo === "api") await pedir(`/api/jardin/${itemId}/regar`, { method: "POST" });
    const item = estado.jardin.find((j) => j.id === itemId);
    if (item) item.ultimo_riego = hoyISO();
    if (estado.modo === "demo") almacen.escribir("gt.jardin", estado.jardin);
  },

  async quitar(itemId) {
    if (estado.modo === "api") await pedir(`/api/jardin/${itemId}`, { method: "DELETE" });
    estado.jardin = estado.jardin.filter((j) => j.id !== itemId);
    if (estado.modo === "demo") almacen.escribir("gt.jardin", estado.jardin);
  },
};

// ---------- Utilidades ----------
const hoyISO = () => new Date().toLocaleDateString("en-CA"); // AAAA-MM-DD en hora local (igual que el backend)
const plantaPorId = (id) => estado.plantas.find((p) => p.id === id);
const pct = (x) => `${Math.round(x * 100)}%`;
const escapar = (t = "") => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icono = (id) => `<svg><use href="#${id}"/></svg>`;

function diasParaRegar(item) {
  const planta = plantaPorId(item.planta_id);
  if (!planta) return Infinity;
  const pasados = Math.floor((Date.now() - new Date(item.ultimo_riego + "T00:00:00")) / 86400000);
  return (planta.riego_dias || 7) - pasados;
}

let temporizadorToast;
function aviso(texto) {
  const t = $("#toast");
  t.textContent = texto;
  t.hidden = false;
  clearTimeout(temporizadorToast);
  temporizadorToast = setTimeout(() => (t.hidden = true), 2600);
}

// ---------- Barra superior: día, clima y estación ----------
function pintarDia() {
  let inicio = almacen.leer("gt.inicio", null);
  if (!inicio) { inicio = hoyISO(); almacen.escribir("gt.inicio", inicio); }
  const n = Math.floor((new Date(hoyISO()) - new Date(inicio)) / 86400000) + 1;
  $("#dia").textContent = `Día ${n}`;
}

function pintarEstacion() {
  const d = new Date(), md = (d.getMonth() + 1) * 100 + d.getDate(); // hemisferio norte
  const [nombre, ic] = md >= 320 && md < 621 ? ["Primavera", "i-flor"]
    : md >= 621 && md < 923 ? ["Verano", "i-sol"]
    : md >= 923 && md < 1221 ? ["Otoño", "i-hoja"] : ["Invierno", "i-copo"];
  $("#estacion").textContent = nombre;
  $("#icono-estacion").setAttribute("href", `#${ic}`);
}

async function pintarClima() {
  // Open-Meteo: gratuita y sin clave de API
  const { lat, lon } = config.ubicacion;
  try {
    const r = await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}&current=temperature_2m,relative_humidity_2m`);
    const { current } = await r.json();
    $("#temperatura").textContent = `${Math.round(current.temperature_2m)}°C`;
    $("#humedad").textContent = `Humedad: ${Math.round(current.relative_humidity_2m)}%`;
  } catch { /* sin internet: se quedan los guiones */ }
}

// ---------- Navegación ----------
function mostrarVista(nombre) {
  $$(".menu > button[data-vista]").forEach((b) => b.classList.toggle("activo", b.dataset.vista === nombre));
  $$(".vista").forEach((v) => v.classList.toggle("activa", v.id === `vista-${nombre}`));
  if (nombre === "jardin") pintarJardin();
  if (nombre === "mapa") pintarMapa();
  if (nombre === "base") pintarBase();
  if (nombre === "ajustes") pintarAjustes();
  if (nombre !== "explorador") detenerCamara();
}

// ---------- Escaneo: cámara, archivo y arrastrar ----------
const visor = $("#visor");

function mostrarFoto(url) {
  estado.foto = url;
  $("#foto").src = url;
  $("#foto").hidden = false;
  $("#video").hidden = true;
  $("#visor-vacio").hidden = true;
}


function elegirFoto(conCamara = false) {
  const input = $("#archivo");
  if (conCamara) input.setAttribute("capture", "environment");
  else input.removeAttribute("capture");
  input.click();
}

async function iniciarCamara() {
  mostrarVista("explorador");
  if (!navigator.mediaDevices?.getUserMedia) { elegirFoto(true); return; }
  try {
    estado.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } } });
    const v = $("#video");
    v.srcObject = estado.stream;
    await v.play();
    v.hidden = false;
    $("#foto").hidden = true;
    $("#visor-vacio").hidden = true;
    $("#btn-capturar").hidden = false;
    cartel("Modo exploración activado", "Encuadra la planta y presiona E para capturar.");
  } catch {
    aviso("No se pudo abrir la cámara. Sube una foto.");
    elegirFoto(true);
  }
}

function detenerCamara() {
  estado.stream?.getTracks().forEach((t) => t.stop());
  estado.stream = null;
  $("#video").hidden = true;
  $("#btn-capturar").hidden = true;
}

function capturar() {
  const v = $("#video");
  if (!estado.stream || !v.videoWidth) return;
  const lienzo = document.createElement("canvas");
  lienzo.width = v.videoWidth; lienzo.height = v.videoHeight;
  lienzo.getContext("2d").drawImage(v, 0, 0);
  lienzo.toBlob((blob) => { detenerCamara(); analizar(blob); }, "image/jpeg", 0.9);
}

function cartel(titulo, texto) {
  $("#cartel-titulo").textContent = titulo;
  $("#cartel-texto").textContent = texto;
}

async function analizar(blob) {
  if (!blob.type.startsWith("image/")) { aviso("Ese archivo no es una imagen"); return; }
  mostrarVista("explorador");
  mostrarFoto(URL.createObjectURL(blob));
  visor.classList.add("analizando");
  cartel("Analizando...", "El explorador está comparando las hojas con su bitácora.");
  try {
    const r = await api.identificar(blob);
    if (r.es_planta === false) {
      cerrarPanel();
      cartel("Eso no parece una planta", "Apunta a una sola planta, de cerca y con buena luz, e intenta de nuevo.");
      return;
    }
    const [mejor, ...otras] = r.resultados;
    if (!mejor?.planta || mejor.confianza < config.umbral) {
      pintarDudoso(r);
      cartel("Planta incierta", "No la reconozco con seguridad. Elige una opción o intenta otra foto.");
    } else {
      pintarPanel(mejor.planta, { confianza: mejor.confianza, escaneoId: r.escaneo_id, otras });
      cartel("Planta identificada", `Parece ser ${mejor.planta.nombre_comun}.`);
    }
  } catch (e) {
    cartel("Algo salió mal", e.message || "No se pudo analizar la foto.");
  } finally {
    visor.classList.remove("analizando");
  }
}

// ---------- Panel de información ----------
const plantaGenerica = `<svg class="ilustracion" viewBox="0 0 150 150"><rect width="150" height="150" fill="#cdb98f"/><g stroke="#20301a" stroke-width="2.5"><path d="M75 118V60" fill="none"/><path d="M75 80c-22 2-38-10-42-32 22-2 40 10 42 32z" fill="#5c8a3a"/><path d="M75 66c4-22 22-34 44-32-4 22-22 34-44 32z" fill="#6f9b45"/><path d="M75 96c16-8 34-6 44 6-16 10-32 8-44-6z" fill="#4f7a32"/></g><path d="M48 112h54l-6 30H54z" fill="#a0532d" stroke="#2a1c10" stroke-width="2.5"/><path d="M44 106h62v8H44z" fill="#b5653a" stroke="#2a1c10" stroke-width="2.5"/></svg>`;

function pintarPanel(p, { confianza = null, escaneoId = null, otras = [], deFoto = true } = {}) {
  const imagen = deFoto && estado.foto ? `<img class="ilustracion" src="${estado.foto}" alt="Tu foto">`
    : p.imagen_url ? `<img class="ilustracion" src="${escapar(p.imagen_url)}" alt="">` : plantaGenerica;
  const avisos = (p.advertencias || []).map((a) => `<li>${escapar(a)}</li>`).join("");
  const enJardin = estado.jardin.some((j) => j.planta_id === p.id);

  $("#panel-contenido").innerHTML = `
    <h2>${escapar(p.nombre_comun)}</h2>
    <div class="cientifico">${escapar(p.nombre_cientifico)}</div>
    <p class="lema">“${escapar(p.descripcion)}”</p>
    <div class="ficha">
      ${imagen}
      <ul>
        <li>${icono("i-sol")}<span>Luz: ${escapar(p.luz)}</span></li>
        <li>${icono("i-gota")}<span>Agua: ${escapar(p.agua)}${p.riego_dias ? ` (cada ~${p.riego_dias} días)` : ""}</span></li>
        <li>${icono("i-termometro")}<span>Temperatura: ${escapar(p.temperatura)}</span></li>
        <li>${icono("i-nube")}<span>Humedad: ${escapar(p.humedad)}</span></li>
        <li>${icono("i-maceta")}<span>Maceta: ${escapar(p.maceta)}</span></li>
        <li>${icono("i-tierra")}<span>Suelo: ${escapar(p.suelo)}</span></li>
      </ul>
    </div>
    ${confianza !== null ? `
      <div class="confianza">Confianza del modelo: <b>${pct(confianza)}</b>
        <div class="barra-agua"><i style="width:${pct(confianza)}"></i></div>
        ${otras.length ? `<small>También podría ser: ${otras.filter((o) => o.planta).map((o) => `${escapar(o.planta.nombre_comun)} (${pct(o.confianza)})`).join(", ")}</small>` : ""}
      </div>` : ""}
    <hr class="separador">
    <h3>${icono("i-alerta")}Advertencias:</h3>
    <ul class="lista-avisos">${avisos}</ul>
    ${p.toxicidad ? `<p class="toxicidad">${icono(/^no\b/i.test(p.toxicidad) ? "i-brote" : "i-calavera")}${escapar(p.toxicidad)}</p>` : ""}
    <h3>¿Dónde colocarla?</h3>
    <div class="colocar"><svg viewBox="0 0 64 64"><use href="#i-ventana"/></svg><span>Ideal: ${escapar(p.ubicacion)}</span></div>
    <button class="pergamino boton-agregar" id="btn-agregar" ${enJardin ? "disabled" : ""}>${enJardin ? "Ya está en tu jardín" : "Agregar a mi jardín"}</button>
    ${escaneoId ? `<div class="retro" id="retro">¿Acertó? <button class="boton-tinta" data-r="si">Sí</button><button class="boton-tinta" data-r="no">No</button></div>` : ""}
  `;
  $("#panel").hidden = false;

  $("#btn-agregar").onclick = async (ev) => {
    try {
      await api.agregar(p.id);
      ev.target.textContent = "Ya está en tu jardín";
      ev.target.disabled = true;
      aviso(`${p.nombre_comun} se agregó a tu jardín`);
      revisarRiego();
    } catch (e) { aviso(e.message); }
  };
  $("#retro")?.addEventListener("click", async (ev) => {
    const r = ev.target.dataset.r;
    if (!r) return;
    if (r === "si") {
      await api.retro(escaneoId, true, p.id).catch(() => {});
      $("#retro").textContent = "Gracias, esto ayuda a mejorar el modelo.";
    } else {
      pintarDudoso({ escaneo_id: escaneoId, resultados: otras }, true);
    }
  });
}

function pintarDudoso(r, trasError = false) {
  const opciones = r.resultados.filter((o) => o.planta);
  $("#panel-contenido").innerHTML = `
    <h2>${trasError ? "¿Cuál es entonces?" : "No estoy seguro"}</h2>
    <p class="lema">${trasError ? "Elige la planta correcta para corregir al modelo." : "Estas son las opciones más parecidas. Toca la que creas correcta."}</p>
    <div class="alternativas">
      ${opciones.map((o) => `<button class="pergamino" data-id="${escapar(o.planta.id)}"><span>${escapar(o.planta.nombre_comun)}</span><b>${pct(o.confianza)}</b></button>`).join("")}
      <button class="pergamino" data-id="">Ninguna de estas</button>
    </div>
    <p class="cientifico">Consejo: toma la foto de cerca, con buena luz y una sola planta en el cuadro.</p>`;
  $("#panel").hidden = false;
  $(".alternativas").onclick = async (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    const id = b.dataset.id || null;
    // Si elige la primera opción del modelo (y no viene de un "No"), la predicción sí fue correcta
    const correcta = !trasError && !!id && id === r.resultados[0]?.planta?.id;
    await api.retro(r.escaneo_id, correcta, id).catch(() => {});
    if (id) pintarPanel(plantaPorId(id)); else { cerrarPanel(); aviso("Gracias. Intenta con otra foto."); }
  };
}

function cerrarPanel() { $("#panel").hidden = true; }

// ---------- Mi Jardín ----------
function pintarJardin() {
  const lista = $("#lista-jardin");
  if (!estado.jardin.length) {
    lista.innerHTML = `<p class="vacio">Tu jardín está vacío. Escanea una planta o búscala en El semillero.</p>`;
    return;
  }
  lista.innerHTML = estado.jardin.map((item) => {
    const p = plantaPorId(item.planta_id) || { nombre_comun: item.planta_id, riego_dias: 7 };
    const faltan = diasParaRegar(item);
    const nivel = Math.max(0, Math.min(1, faltan / (p.riego_dias || 7)));
    return `<button class="pergamino tarjeta ${estado.seleccion === item.id ? "seleccionada" : ""}" data-id="${item.id}">
      <h3>${escapar(item.apodo || p.nombre_comun)}</h3>
      <span class="cientifico">${escapar(p.nombre_cientifico || "")}</span>
      <span class="dato">${icono("i-gota")}${faltan <= 0 ? "¡Riégala hoy!" : `Regar en ${faltan} día${faltan === 1 ? "" : "s"}`}</span>
      <div class="barra-agua ${faltan <= 1 ? "sed" : ""}"><i style="width:${Math.round(nivel * 100)}%"></i></div>
    </button>`;
  }).join("");
}

$("#lista-jardin").addEventListener("click", (ev) => {
  const t = ev.target.closest(".tarjeta");
  if (!t) return;
  estado.seleccion = estado.seleccion === t.dataset.id ? null : t.dataset.id;
  pintarJardin();
  const item = estado.jardin.find((j) => j.id === estado.seleccion);
  if (item && plantaPorId(item.planta_id)) pintarPanel(plantaPorId(item.planta_id), { deFoto: false });
});

function revisarRiego() {
  const sedientas = estado.jardin.filter((j) => diasParaRegar(j) <= 1);
  const boton = $("#aviso-agua");
  boton.hidden = !sedientas.length;
  if (sedientas.length) {
    const p = plantaPorId(sedientas[0].planta_id);
    $("#aviso-agua-texto").textContent = sedientas.length === 1
      ? `${p?.nombre_comun || "Una planta"} necesita agua pronto...`
      : `${sedientas.length} plantas necesitan agua pronto...`;
  }
}

// ---------- Mapa de Supervivencia ----------
function pintarMapa() {
  const zonas = [
    { id: "sol", titulo: "Ventana soleada", ic: "i-sol", texto: "Sol directo varias horas al día." },
    { id: "indirecta", titulo: "Luz indirecta", ic: "i-ventana", texto: "Cerca de una ventana, con cortina o sin rayos directos." },
    { id: "sombra", titulo: "Rincón con poca luz", ic: "i-maceta", texto: "Pasillos, oficinas o estantes alejados de la ventana." },
  ];
  $("#zonas").innerHTML = zonas.map((z) => {
    const mias = estado.jardin.map((j) => ({ j, p: plantaPorId(j.planta_id) })).filter(({ p }) => p?.zona === z.id);
    const sugeridas = estado.plantas.filter((p) => p.zona === z.id && !mias.some(({ p: m }) => m.id === p.id)).slice(0, 3);
    return `<div class="pergamino zona">
      <h3><svg viewBox="0 0 64 64"><use href="#${z.ic}"/></svg>${z.titulo}</h3>
      <p>${z.texto}</p>
      <ul>
        ${mias.map(({ j, p }) => `<li>${escapar(j.apodo || p.nombre_comun)}</li>`).join("")}
        ${sugeridas.map((p) => `<li class="sugerida">${escapar(p.nombre_comun)} (sugerida)</li>`).join("")}
      </ul>
    </div>`;
  }).join("");
}

// ---------- Base de Datos ----------
function pintarBase() {
  const q = $("#buscar").value.trim().toLowerCase();
  const filtradas = estado.plantas.filter((p) => !q || `${p.nombre_comun} ${p.nombre_cientifico}`.toLowerCase().includes(q));
  $("#lista-base").innerHTML = filtradas.length ? filtradas.map((p) => `
    <button class="pergamino tarjeta" data-id="${escapar(p.id)}">
      <h3>${escapar(p.nombre_comun)}</h3>
      <span class="cientifico">${escapar(p.nombre_cientifico)}</span>
      <span class="dato">${icono("i-sol")}${escapar(p.luz)}</span>
      <span class="dato">${icono("i-gota")}${escapar(p.agua)}</span>
    </button>`).join("") : `<p class="vacio">No hay plantas con ese nombre.</p>`;
}
$("#buscar").addEventListener("input", pintarBase);
$("#lista-base").addEventListener("click", (ev) => {
  const t = ev.target.closest(".tarjeta");
  if (t) pintarPanel(plantaPorId(t.dataset.id), { deFoto: false });
});

// ---------- Ajustes ----------
function pintarAjustes() {
  $("#cfg-api").value = config.api;
  $("#cfg-umbral").value = Math.round(config.umbral * 100);
  $("#cfg-umbral-valor").textContent = pct(config.umbral);
  $("#cfg-guardar").checked = config.guardar;
}
$("#cfg-umbral").addEventListener("input", (e) => ($("#cfg-umbral-valor").textContent = `${e.target.value}%`));
$("#form-ajustes").addEventListener("submit", async (e) => {
  e.preventDefault();
  config.api = $("#cfg-api").value.replace(/\/$/, "");
  config.umbral = Number($("#cfg-umbral").value) / 100;
  config.guardar = $("#cfg-guardar").checked;
  almacen.escribir("gt.api", config.api);
  almacen.escribir("gt.umbral", config.umbral);
  almacen.escribir("gt.guardar", config.guardar);
  await iniciarDatos();
  aviso("Ajustes guardados");
});
$("#cfg-ubicacion").addEventListener("click", () => {
  navigator.geolocation?.getCurrentPosition(
    (pos) => {
      config.ubicacion = { lat: pos.coords.latitude, lon: pos.coords.longitude };
      almacen.escribir("gt.ubicacion", config.ubicacion);
      pintarClima();
      aviso("Ubicación actualizada");
    },
    () => aviso("No se pudo obtener tu ubicación"));
});

// ---------- Inventario ----------
$("#herr-regadera").addEventListener("click", async () => {
  if (!estado.seleccion) { mostrarVista("jardin"); aviso("Selecciona una planta de tu jardín para regarla"); return; }
  await api.regar(estado.seleccion).catch((e) => aviso(e.message));
  pintarJardin(); revisarRiego();
  aviso("Planta regada");
});
$("#herr-semillas").addEventListener("click", () => mostrarVista("base"));
$("#herr-pala").addEventListener("click", async () => {
  if (!estado.seleccion) { mostrarVista("jardin"); aviso("Selecciona la planta que quieres quitar"); return; }
  await api.quitar(estado.seleccion).catch((e) => aviso(e.message));
  estado.seleccion = null;
  cerrarPanel(); pintarJardin(); revisarRiego();
  aviso("Planta retirada del jardín");
});

// ---------- Eventos generales ----------
$$(".menu > button[data-vista]").forEach((b) => b.addEventListener("click", () => mostrarVista(b.dataset.vista)));
$("#aviso-agua").addEventListener("click", () => mostrarVista("jardin"));
$("#cerrar-panel").addEventListener("click", cerrarPanel);

const menuEsc = $("#menu-escanear");
$("#btn-escanear").addEventListener("click", (e) => {
  e.stopPropagation();
  menuEsc.hidden = !menuEsc.hidden;
  $("#btn-escanear").setAttribute("aria-expanded", String(!menuEsc.hidden));
});
menuEsc.addEventListener("click", (e) => {
  const accion = e.target.dataset.accion;
  menuEsc.hidden = true;
  if (accion === "camara") iniciarCamara();
  if (accion === "subir") elegirFoto();
});
document.addEventListener("click", () => (menuEsc.hidden = true));
$("#archivo").addEventListener("change", (e) => { const f = e.target.files[0]; if (f) analizar(f); e.target.value = ""; });
$("#btn-capturar").addEventListener("click", capturar);
visor.addEventListener("click", () => { if (!estado.stream && $("#foto").hidden) elegirFoto(); });

["dragenter", "dragover"].forEach((t) => visor.addEventListener(t, (e) => { e.preventDefault(); visor.classList.add("arrastrando"); }));
["dragleave", "drop"].forEach((t) => visor.addEventListener(t, () => visor.classList.remove("arrastrando")));
visor.addEventListener("drop", (e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) analizar(f); });
document.addEventListener("paste", (e) => { const f = [...(e.clipboardData?.files || [])][0]; if (f) analizar(f); });

document.addEventListener("keydown", (e) => {
  if (e.target.matches("input, textarea")) return;
  if (e.key === "Escape") { cerrarPanel(); menuEsc.hidden = true; if (estado.stream) detenerCamara(), resetVisor(); }
  if (e.key.toLowerCase() === "e") { if (estado.stream) capturar(); else if (!$("#vista-explorador").classList.contains("activa")) mostrarVista("explorador"); else menuEsc.hidden = false; }
});

function resetVisor() {
  if ($("#foto").hidden) $("#visor-vacio").hidden = false;
  cartel("Modo exploración activado", "Apunta tu casco hacia una planta para descubrir sus cuidados.");
}

// ---------- Bosque de fondo (pinos generados) ----------
function dibujarBosque() {
  const svg = $("#bosque");
  const pino = (x, base, alto, color) => {
    const ancho = alto * 0.38, pisos = 6;
    let d = "";
    for (let i = 0; i < pisos; i++) {
      const y = base - (alto / pisos) * i, w = ancho * (1 - i / (pisos + 1));
      d += `M${x - w} ${y} L${x} ${y - alto / pisos * 1.9} L${x + w} ${y} Z `;
    }
    return `<path d="${d}" fill="${color}"/><rect x="${x - 4}" y="${base}" width="8" height="30" fill="${color}"/>`;
  };
  let semilla = 7;
  const azar = () => ((semilla = (semilla * 9301 + 49297) % 233280) / 233280);
  const capas = [["#3a372f", 520, 160, 26], ["#2b2923", 640, 230, 18], ["#1c1a16", 800, 340, 12]];
  let html = "";
  for (const [color, base, alto, n] of capas) {
    for (let i = 0; i < n; i++) {
      const x = (1600 / n) * i + azar() * 80 - 40;
      html += pino(x, base + azar() * 50, alto * (0.75 + azar() * 0.5), color);
    }
  }
  html += `<path d="M0 820 Q400 770 800 800 T1600 790 V900 H0Z" fill="#14110d"/>`;
  svg.innerHTML = html;
}

// ---------- Arranque ----------
async function iniciarDatos() {
  const info = await api.conectar();
  $("#sello-demo").hidden = estado.modo !== "demo";
  $("#estado-servidor").textContent = info
    ? `Conectado. Modelo: ${info.modo_modelo === "modelo" ? `entrenado (${info.clases} clases)` : "modo demo (falta modelo/plantas.keras)"}. Datos: ${info.base_datos}.`
    : "Sin conexión con el servidor. La interfaz funciona con datos simulados.";
  revisarRiego();
}

dibujarBosque();
pintarDia();
pintarEstacion();
pintarClima();
iniciarDatos();
