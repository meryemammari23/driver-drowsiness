"use strict";
// Page web de l'application. Tout texte venant de la base est insere avec textContent
// (jamais innerHTML) : un nom de conducteur ne peut pas injecter de code.

const $ = (id) => document.getElementById(id);
const COLORS = ["#1F7A4A", "#F2B705", "#E8731A", "#C62828"];          // un indice = un niveau (0 a 3)
const STATES = ["Normal", "Attention", "Fatigue", "Somnolence"];
const VERDICTS = ["Vigilance bonne", "Vigilance moyenne", "Fatigue détectée", "Somnolence détectée"];
const TIPS = ["Vigilance normale. Bonne route.", "Gardez les yeux sur la route.",
              "Prévoyez une pause dès que possible.", "Arrêtez-vous dans un endroit sûr dès que possible."];
const PHASES = { starting: ["Démarrage de la caméra", "Un instant, le modèle se charge."],
                 calibration: ["Calibration", "Regardez devant vous, yeux ouverts, bouche fermée."],
                 running: ["Trajet en cours", "Premières mesures…"],
                 saving: ["Enregistrement du trajet", "Le résumé arrive."] };
const SCORE_MEDIUM = 30, SCORE_HIGH = 60;                               // memes seuils que config.py
const TRACE_S = 120;

const st = { drivers: [], driverId: null, driverName: "", trips: [], running: false, stopping: false,
             sessionNo: null, trace: [], fails: 0, dark: false, nightSent: false };

// --------------------------------------------------------------- mode nuit
// Le mode nuit regle deux choses ensemble : l'image de la camera (night.py) et la page en sombre.
const NIGHT_LABEL = { auto: "auto", on: "activé", off: "désactivé" };
function setDark(on) {
  st.dark = on;
  document.documentElement.dataset.theme = on ? "dark" : "light";
  $("theme-btn").textContent = on ? "Mode jour" : "Mode nuit";
  try { localStorage.setItem("nuit", on ? "1" : "0"); } catch (_) { /* stockage indisponible */ }
}
function syncNight(mode) {
  if (mode === "on") { st.nightSent = true; if (!st.dark) setDark(true); }
  else if (mode === "off") { st.nightSent = true; if (st.dark) setDark(false); }
  else if (st.dark && !st.nightSent) {            // page deja sombre au depart : la camera suit
    st.nightSent = true;
    api("/api/trip/command", { cmd: "night" }).catch(() => { st.nightSent = false; });
  }
  $("night-mode").textContent = `(${NIGHT_LABEL[mode] || mode})`;
}
{
  let saved = null;
  try { saved = localStorage.getItem("nuit"); } catch (_) { /* stockage indisponible */ }
  setDark(saved === "1");
}
$("theme-btn").addEventListener("click", () => setDark(!st.dark));

// ------------------------------------------------------------------ outils
function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids.map((k) => (k instanceof Node ? k : String(k))));
  return e;
}
function svg(tag, attrs, text) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  return e;
}
function csvLink(cls, text, trip) {
  const a = el("a", "btn " + cls, text);
  a.href = `/api/trips/${trip.id}/export.csv`;
  a.setAttribute("aria-label", "Exporter en CSV le trajet du " + fmtDate(trip.started));
  return a;
}
function button(cls, text, onClick) {
  const b = el("button", "btn " + cls, text);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}
async function api(path, body) {
  const opts = body === undefined ? {} :
    { method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify(body) };
  let r;
  try { r = await fetch(path, opts); }
  catch (_) { throw new Error("Le programme ne répond pas. Vérifiez que web_app.py tourne dans le terminal."); }
  let data = {};
  try { data = await r.json(); } catch (_) { /* reponse vide */ }
  if (!r.ok) throw new Error(data.error || ("Erreur " + r.status));
  return data;
}
function fmtDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso || "");
  return m ? `${m[3]}/${m[2]}/${m[1]} à ${m[4]}:${m[5]}` : String(iso || "");
}
function fmtDur(sec) {
  sec = Math.round(sec || 0);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h) return `${h} h ${String(m).padStart(2, "0")}`;
  if (m) return `${m} min ${String(s).padStart(2, "0")}`;
  return `${s} s`;
}
const n0 = (v) => Math.round(v || 0);
const dec = (v) => Number(v || 0).toFixed(1).replace(".", ",");
const level = (verdict) => Math.max(0, VERDICTS.indexOf(verdict));
const scoreColor = (v) => COLORS[v >= SCORE_HIGH ? 3 : v >= SCORE_MEDIUM ? 1 : 0];
const trips = (n) => (n ? `${n} trajet${n > 1 ? "s" : ""}` : "Aucun trajet");

// La detection ecrit ses raisons sans accents (police OpenCV) : on les remet pour la page.
const ACCENTS = [[/\bfermes\b/g, "fermés"], [/\bbaillement/g, "bâillement"], [/\bBaillement/g, "Bâillement"],
                 [/\bTete\b/g, "Tête"], [/\bdetecte\b/g, "détecté"]];
const accents = (s) => ACCENTS.reduce((t, [a, b]) => t.replace(a, b), String(s)).replace(/(\d)\.(\d)/g, "$1,$2");

function setMsg(text, kind) {
  for (const id of ["msg", "file-msg", "live-msg"]) {
    $(id).textContent = text;
    $(id).className = "msg " + (kind || "");
  }
}
function kpiGrid(rows) {
  return rows.map(([v, l]) => el("div", "", el("b", "", v), el("span", "", l)));
}

// -------------------------------------------------------------- navigation
function render() {
  const drivers = location.hash === "#conducteurs";
  $("v-drivers").hidden = !drivers;
  $("v-start").hidden = drivers || st.running;
  $("v-live").hidden = drivers || !st.running;
  $("trip-pill").hidden = !(drivers && st.running);
  $("theme-btn").hidden = st.running;            // pendant un trajet : bouton « Mode nuit » du trajet
  $("nav-conduire").toggleAttribute("aria-current", !drivers);
  $("nav-conducteurs").toggleAttribute("aria-current", drivers);
  if (drivers) drawChart(); else drawTrace();
}
window.addEventListener("hashchange", () => { setMsg(""); render(); });

// ------------------------------------------------------------ conducteurs
async function loadDrivers() {
  st.drivers = await api("/api/drivers");
  $("names").replaceChildren(...st.drivers.map((d) => { const o = el("option"); o.value = d.name; return o; }));
  const recent = st.drivers.slice().sort((a, b) => (b.last_trip || "").localeCompare(a.last_trip || "")).slice(0, 5);
  $("recent").replaceChildren(...recent.map((d) => {
    const b = el("button", "", d.name);
    b.type = "button";
    b.addEventListener("click", () => { $("name").value = d.name; $("name").removeAttribute("aria-invalid"); setMsg(""); markRecent(); $("start-btn").focus(); });
    return b;
  }));
  markRecent();
  if (!st.drivers.some((d) => d.id === st.driverId)) st.driverId = recent.length ? recent[0].id : null;
  await openFile(st.driverId);
}
function markRecent() {
  for (const b of $("recent").children) b.setAttribute("aria-pressed", b.textContent === $("name").value.trim());
}
function renderDriverList() {
  const q = $("search").value.trim().toLocaleLowerCase("fr");
  const list = st.drivers.filter((d) => d.name.toLocaleLowerCase("fr").includes(q));
  $("drivers").replaceChildren(...list.map((d) => {
    const b = el("button", "", el("b", "", d.name), el("span", "", trips(d.n_trips)));
    b.type = "button";
    b.toggleAttribute("aria-current", d.id === st.driverId);
    b.addEventListener("click", () => { setMsg(""); openFile(d.id).catch((e) => setMsg(e.message, "err")); });
    return el("li", "", b);
  }));
  if (!list.length && q) $("drivers").append(el("li", "hint", "Aucun conducteur ne correspond."));
}

async function openFile(id) {
  st.driverId = id;
  renderDriverList();
  if (id === null) {
    st.trips = [];
    $("file").hidden = true;
    $("file-empty").hidden = false;
    $("file-empty-text").textContent = "La fiche d'un conducteur se crée à son premier trajet.";
    return;
  }
  const d = await api("/api/drivers/" + id);
  if (st.driverId !== id) return;                 // un autre conducteur a ete choisi entre-temps
  st.trips = d.trips;
  const s = d.summary, has = s.n > 0;
  $("file-empty").hidden = true;
  $("file").hidden = false;
  $("file-title").textContent = d.name;
  $("act-csv").disabled = !has;
  $("act-start").disabled = st.running;
  $("file-trips").hidden = !has;
  $("kpis").replaceChildren(...kpiGrid(has
    ? [[s.n, s.n > 1 ? "Trajets" : "Trajet"], [fmtDur(s.total_s), "Durée totale"], [n0(s.score_mean), "Score moyen"],
       [n0(s.score_max), "Score maximum"], [s.microsleeps, "Micro-sommeils"]]
    : [["0", "Aucun trajet enregistré"]]));
  renderTrips();
  drawChart();
}

function renderTrips() {
  $("trips").tBodies[0].replaceChildren(...st.trips.slice().reverse().map((t) => {
    const tr = el("tr", "", el("td", "", fmtDate(t.started).replace(" à", "")),
                  el("td", "", el("span", "v v" + level(t.verdict), t.verdict)));
    for (const v of [fmtDur(t.duration_s), n0(t.score_mean), n0(t.score_max), t.microsleeps, t.yawns]) {
      tr.append(el("td", "n", v));
    }
    const del = button("text-red", "Supprimer", () => deleteTrip(t));
    del.setAttribute("aria-label", "Supprimer le trajet du " + fmtDate(t.started));
    tr.append(el("td", "", button("", "Résumé", () => openSummary(t.id)), csvLink("", "CSV", t), del));
    return tr;
  }));
}

function drawChart() {
  const c = $("chart"), W = c.clientWidth, H = c.clientHeight;
  c.replaceChildren();
  if (!W || !st.trips.length) return;
  const l = 34, r = 56, t = 12, b = 26, pw = W - l - r, ph = H - t - b;
  const Y = (v) => t + ph * (1 - v / 100);
  for (const [v, lab] of [[0], [SCORE_MEDIUM, "modéré"], [SCORE_HIGH, "élevé"], [100]]) {
    c.append(svg("line", { x1: l, x2: W - r, y1: Y(v), y2: Y(v), stroke: lab ? "var(--edge)" : "var(--line)", "stroke-dasharray": lab ? "4 4" : "0" }),
             svg("text", { x: l - 8, y: Y(v) + 4, "text-anchor": "end" }, v));
    if (lab) c.append(svg("text", { x: W - r + 8, y: Y(v) + 4 }, lab));
  }
  const shown = st.trips.slice(-Math.max(5, Math.min(20, Math.floor(pw / 34)))), offset = st.trips.length - shown.length;
  const slot = Math.min(pw / shown.length, 110), bw = Math.min(44, slot * 0.6);
  shown.forEach((tr, i) => {
    const x = l + slot * (i + 0.5), h = Math.max(ph * tr.score_mean / 100, 2);
    c.append(svg("rect", { x: x - bw / 2, y: Y(0) - h, width: bw, height: h, rx: Math.min(4, h / 2), fill: COLORS[level(tr.verdict)] }),
             svg("circle", { cx: x, cy: Y(tr.score_max), r: 5, fill: "var(--ink)", stroke: "var(--page)", "stroke-width": 2 }),
             svg("text", { x, y: H - 6, "text-anchor": "middle" }, offset + i + 1));
    const hit = svg("rect", { x: x - slot / 2, y: t, width: slot, height: ph + b, class: "hit" });
    hit.append(svg("title", {}, `${fmtDate(tr.started)}, ${tr.verdict}, moyen ${n0(tr.score_mean)}, max ${n0(tr.score_max)}`));
    hit.addEventListener("click", () => openSummary(tr.id));
    c.append(hit);
  });
}

// ---------------------------------------------------------------- fenetres
function showModal(...content) {
  const m = $("modal");
  m.replaceChildren(...content);
  if (!m.open) m.showModal();
}
function ask(title, text, action) {
  return new Promise((resolve) => {
    const m = $("modal");
    let ok = false;
    const body = el("div", "d-body", el("h2", "", title), el("p", "", text));
    const foot = el("div", "d-foot", button("line", "Annuler", () => m.close()),
                    button("red", action, () => { ok = true; m.close(); }));
    m.addEventListener("close", () => resolve(ok), { once: true });
    showModal(body, foot);
  });
}
async function openSummary(tripId) {
  let d;
  try { d = await api("/api/trips/" + tripId); } catch (e) { setMsg(e.message, "err"); return; }
  const t = d.trip, sm = d.summary;
  const head = el("div", "d-head v" + level(t.verdict), el("h2", "", t.verdict),
                  el("p", "", `${d.driver.name}, ${fmtDate(t.started)}, ${fmtDur(t.duration_s)}`));
  const grid = el("div", "kpis", ...kpiGrid([
    [n0(t.score_max), "Score maximum"], [n0(t.score_mean), "Score moyen"], [dec(t.closed_max_s) + " s", "Plus longue fermeture des yeux"],
    [t.microsleeps, "Micro-sommeils"], [t.yawns, "Bâillements"], [t.slow_blinks, `Clignements lents (${t.blinks} normaux)`]]));
  const pct = [t.pct_normal, t.pct_attention, t.pct_fatigue, t.pct_somnolence];
  const bar = el("div", "share", ...pct.map((p, i) => { const s = el("div", "k" + i); s.style.width = (p || 0) + "%"; return s; }));
  const legend = el("div", "share-l", ...pct.map((p, i) => el("span", "v v" + i, `${STATES[i]} ${n0(p)} %`)));
  const history = sm.n > 1
    ? `Moyenne de ${d.driver.name} sur ${sm.n} trajets : score moyen ${n0(sm.score_mean)}, maximum ${n0(sm.score_max)}.`
    : `Premier trajet de ${d.driver.name}.`;
  const body = el("div", "d-body", grid, el("div", "", bar, legend),
                  el("p", "hint", `${history} Visage détecté ${n0(t.face_pct)} % du temps.`));
  const foot = el("div", "d-foot");
  if (t.has_report) {
    const a = el("a", "btn line", "Ouvrir le rapport détaillé");
    a.href = "/report/" + t.id + (st.dark ? "?nuit=1" : "");
    a.target = "_blank";
    a.rel = "noopener";
    foot.append(a);
  }
  foot.append(csvLink("line", "Exporter en CSV", t));
  const close = button("stop", "Fermer", () => $("modal").close());
  foot.append(close);
  showModal(head, body, foot);
  close.focus();
}
$("modal").addEventListener("click", (e) => { if (e.target === $("modal")) $("modal").close(); });

// ------------------------------------------------------------- trajet en direct
function setRunning(on, name) {
  if (on === st.running) return;
  st.running = on;
  st.stopping = false;
  $("start-btn").disabled = on;
  $("act-start").disabled = on;
  if (on) {
    st.driverName = name;
    st.trace = [];
    st.nightSent = false;
    $("live-name").textContent = name;
    $("trip-pill-text").textContent = "Trajet de " + name;
    $("score-val").textContent = "–";
    $("g-val").style.strokeDasharray = "0 200";
    $("reasons").textContent = "";
    $("tech").replaceChildren();
    renderCounters({});
    $("video").src = "/video.mjpg?t=" + Date.now();
  } else {
    $("video").removeAttribute("src");
  }
  $("stop-btn").disabled = false;
  render();
}
function renderCounters(i) {
  const v = (x) => (x === undefined ? "–" : x);
  $("counters").replaceChildren(...[["Micro-sommeils", v(i.micro)], ["Bâillements", v(i.yawns)],
    ["Clignements lents", v(i.slow)], ["Clignements", v(i.blinks)]]
    .map(([k, x]) => el("div", "", el("dt", "", k), el("dd", "", x))));
}
function setBand(cls, label, tip) {
  $("band").className = "band " + cls;
  if ($("state-label").textContent !== label) $("state-label").textContent = label;
  if ($("state-tip").textContent !== tip) $("state-tip").textContent = tip;
}
function renderLive(s) {
  const i = s.info || {};
  $("live-time").textContent = fmtDur(s.elapsed);
  for (const b of document.querySelectorAll("[data-cmd]")) b.disabled = s.phase !== "running" || st.stopping;
  if (st.stopping) setBand("wait", ...PHASES.saving);
  else if (s.phase !== "running" || i.label === undefined) setBand("wait", ...(PHASES[s.phase] || PHASES.starting));
  else setBand("s" + i.state, i.label, TIPS[i.state] || "");
  if (i.label === undefined || s.phase !== "running") return;

  $("score-val").textContent = i.score;
  $("g-val").style.strokeDasharray = Math.min(i.score, 100) + " 200";
  $("g-val").style.stroke = scoreColor(i.score);
  renderCounters(i);
  $("reasons").textContent = (i.reasons || []).map(accents).join(", ");
  syncNight(i.night);
  st.trace.push([s.elapsed, i.score]);
  while (st.trace[0][0] < s.elapsed - TRACE_S) st.trace.shift();
  drawTrace();
  $("tech").replaceChildren(...[["PERCLOS", i.perclos + " %"], ["Yeux fermés", dec(i.closed) + " s"],
    ["EAR (yeux)", i.ear], ["MAR (bouche)", i.mar], ["Tête, lacet", i.yaw + "°"], ["Tête, tangage", i.pitch + "°"],
    ["Visage détecté", i.face ? "oui" : "non"], ["Images par seconde", i.fps]]
    .map(([k, v]) => el("div", "", el("dt", "", k), el("dd", "", v))));
}
function drawTrace() {
  const c = $("trace"), W = c.clientWidth, H = c.clientHeight;
  c.replaceChildren();
  if (!W) return;
  const l = 28, Y = (v) => 6 + (H - 12) * (1 - v / 100);
  for (const v of [0, SCORE_MEDIUM, SCORE_HIGH, 100]) {
    c.append(svg("line", { x1: l, x2: W, y1: Y(v), y2: Y(v), stroke: "var(--line)" }));
    if (v % 100) c.append(svg("text", { x: l - 6, y: Y(v) + 4, "text-anchor": "end" }, v));
  }
  if (st.trace.length < 2) return;
  const end = st.trace[st.trace.length - 1][0];
  const pts = st.trace.map(([t, v]) => `${(W - (end - t) / TRACE_S * (W - l)).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  c.append(svg("polyline", { points: pts, fill: "none", stroke: "var(--ink)", "stroke-width": 2.5, "stroke-linejoin": "round" }));
}

async function poll() {
  try {
    const s = await api("/api/status");
    st.fails = 0;
    $("offline").hidden = true;
    if (st.sessionNo === null) st.sessionNo = s.session_no;
    if (s.running) {
      setRunning(true, s.driver);
      renderLive(s);
    } else if (st.running || s.session_no !== st.sessionNo) {
      setRunning(false);
      if (s.session_no !== st.sessionNo) await onTripEnded(s);
    }
  } catch (_) {
    if (++st.fails >= 3) $("offline").hidden = false;
  }
  setTimeout(poll, 600);
}
async function onTripEnded(s) {
  st.sessionNo = s.session_no;
  if (s.last_result === "saved" && s.last_trip_id) {
    setMsg("Trajet terminé et enregistré.", "ok");
    st.driverId = (await api("/api/trips/" + s.last_trip_id)).driver.id;
    await loadDrivers();
    await openSummary(s.last_trip_id);
    return;
  }
  if (s.last_result === "error") {
    setMsg("La détection n'a pas pu démarrer. " + (s.error || "Erreur inconnue.") +
           " Vérifiez que la webcam n'est pas utilisée par Teams, Zoom ou Chrome.", "err");
  } else if (s.last_result === "short") {
    setMsg("Trajet trop court, il n'a pas été enregistré.");
  } else {
    setMsg("Trajet arrêté avant la fin de la calibration, il n'a pas été enregistré.");
  }
  await loadDrivers();
}

// ------------------------------------------------------------------- actions
async function deleteTrip(t) {
  if (!await ask("Supprimer ce trajet ?", `Le trajet du ${fmtDate(t.started)} disparaîtra de l'historique. Le fichier du rapport reste dans le dossier logs.`, "Supprimer")) return;
  try { await api(`/api/trips/${t.id}/delete`, {}); await loadDrivers(); setMsg("Trajet supprimé."); }
  catch (e) { setMsg(e.message, "err"); }
}
$("del-driver").addEventListener("click", async () => {
  const id = st.driverId;
  if (id === null || !await ask("Supprimer cette fiche ?", `${$("file-title").textContent} et tous ses trajets seront effacés définitivement.`, "Supprimer")) return;
  try { await api(`/api/drivers/${id}/delete`, {}); $("name").value = ""; await loadDrivers(); setMsg("Fiche supprimée."); }
  catch (e) { setMsg(e.message, "err"); }
});
$("start-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const name = $("name").value.trim();
  $("name").setAttribute("aria-invalid", !name);
  if (!name) { setMsg("Indiquez le nom du conducteur avant de démarrer.", "err"); $("name").focus(); return; }
  $("start-btn").disabled = true;
  try {
    const r = await api("/api/trip/start", { name });
    setMsg("");
    setBand("wait", ...PHASES.starting);
    setRunning(true, r.name);
  } catch (e) { setMsg(e.message, "err"); $("start-btn").disabled = st.running; }
});
$("stop-btn").addEventListener("click", async () => {
  try {
    await api("/api/trip/command", { cmd: "stop" });
    st.stopping = true;
    $("stop-btn").disabled = true;
    setBand("wait", ...PHASES.saving);
  } catch (e) { setMsg(e.message, "err"); }
});
for (const b of document.querySelectorAll("[data-cmd]")) {
  b.addEventListener("click", () => {
    if (b.dataset.cmd === "reset") st.trace = [];
    api("/api/trip/command", { cmd: b.dataset.cmd }).then(() => setMsg("")).catch((e) => setMsg(e.message, "err"));
  });
}
$("act-start").addEventListener("click", () => {
  $("name").value = $("file-title").textContent;
  markRecent();
  location.hash = "#conduire";
});
$("act-csv").addEventListener("click", () => { window.location = `/api/drivers/${st.driverId}/export.csv`; });
$("name").addEventListener("input", () => {
  if ($("name").getAttribute("aria-invalid") === "true") { $("name").removeAttribute("aria-invalid"); setMsg(""); }
  markRecent();
});
$("search").addEventListener("input", renderDriverList);
window.addEventListener("resize", () => { drawChart(); drawTrace(); });

render();
loadDrivers().catch((e) => setMsg(e.message, "err")).then(poll);
