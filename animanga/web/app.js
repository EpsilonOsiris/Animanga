"use strict";

const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const state = { project: null, selected: -1, dirty: false };

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new Error(data.error || data || res.statusText);
  return data;
}
const putJSON = (path, body, method = "PUT") =>
  api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// ---- estado del servidor --------------------------------------------------
async function loadStatus() {
  try {
    const s = await api("/api/status");
    const flag = (ok, label) => `<span class="${ok ? "ok" : "bad"}">${label} ${ok ? "●" : "○"}</span>`;
    $("status").innerHTML = s.fake
      ? `<span class="bad">Modo falso (sin GPU)</span> · ${s.profile}`
      : `${flag(s.comfyui, "ComfyUI")} · ${flag(s.ollama, "Ollama")} · ${s.profile} / ${s.preset}`;
  } catch (e) {
    $("status").textContent = "Sin conexión con el servidor";
  }
}

// ---- proyectos ------------------------------------------------------------
async function loadProjects() {
  const list = await api("/api/projects");
  const ul = $("project-list");
  ul.replaceChildren();
  for (const p of list) {
    const li = document.createElement("li");
    li.textContent = p.name;
    const small = document.createElement("small");
    small.textContent = `${p.pages} pág. · ${p.panels} viñetas${p.output ? " · con video" : ""}`;
    li.append(small);
    if (state.project?.slug === p.slug) li.classList.add("active");
    li.onclick = () => openProject(p.slug);
    ul.append(li);
  }
}

async function openProject(slug) {
  if (state.dirty && !confirm("Hay cambios sin guardar. ¿Descartarlos?")) return;
  setProject(await api(`/api/projects/${slug}`));
  loadProjects();
}

function setProject(data) {
  state.project = data;
  state.selected = -1;
  state.dirty = false;
  $("workspace").hidden = false;
  $("project-title").textContent = data.name;
  $("direction").value = data.direction;
  $("video").hidden = !data.output;
  if (data.output) $("video").src = `/api/projects/${data.slug}/output?t=${Date.now()}`;
  renderPages();
  renderEditor();
}

$("new-form").onsubmit = async (ev) => {
  ev.preventDefault();
  const btn = ev.target.querySelector("button");
  btn.disabled = true;
  btn.textContent = "Importando…";
  try {
    setProject(await api("/api/projects", { method: "POST", body: new FormData(ev.target) }));
    ev.target.reset();
    loadProjects();
  } catch (e) {
    alert(e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Importar y detectar viñetas";
  }
};

// ---- páginas y cajas ------------------------------------------------------
function svgEl(tag, attrs) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

function renderPages() {
  const wrap = $("pages");
  wrap.replaceChildren();
  const p = state.project;
  for (const page of p.pages) {
    const div = document.createElement("div");
    div.className = "page";
    const img = document.createElement("img");
    img.src = `/api/projects/${p.slug}/pages/${page.index}`;
    img.alt = `Página ${page.index + 1}`;
    const svg = svgEl("svg", { viewBox: `0 0 ${page.width} ${page.height}` });
    const font = Math.max(24, page.width / 22);
    p.panels.forEach((panel, i) => {
      if (panel.page !== page.index) return;
      const [x, y, w, h] = panel.box;
      const rect = svgEl("rect", { x, y, width: w, height: h,
        class: `box ${panel.mode === "wan" ? "wan" : ""} ${i === state.selected ? "selected" : ""}` });
      rect.addEventListener("pointerdown", (e) => { e.stopPropagation(); select(i); });
      svg.append(rect);
      for (const [bx, by, bw, bh] of panel.bubbles) {
        svg.append(svgEl("rect", { x: x + bx, y: y + by, width: bw, height: bh, class: "bubble" }));
      }
      const t = svgEl("text", { x: x + 10, y: y + font, class: "num", "font-size": font });
      t.textContent = i + 1;
      svg.append(t);
    });
    enableDrawing(svg, page);
    div.append(img, svg);
    wrap.append(div);
  }
}

function enableDrawing(svg, page) {
  let start = null, draft = null;
  const point = (e) => {
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const r = pt.matrixTransform(svg.getScreenCTM().inverse());
    return { x: Math.max(0, Math.min(page.width, r.x)), y: Math.max(0, Math.min(page.height, r.y)) };
  };
  svg.addEventListener("pointerdown", (e) => {
    start = point(e);
    draft = svgEl("rect", { class: "draft", x: start.x, y: start.y, width: 0, height: 0 });
    svg.append(draft);
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", (e) => {
    if (!start) return;
    const p = point(e);
    draft.setAttribute("x", Math.min(start.x, p.x));
    draft.setAttribute("y", Math.min(start.y, p.y));
    draft.setAttribute("width", Math.abs(p.x - start.x));
    draft.setAttribute("height", Math.abs(p.y - start.y));
  });
  svg.addEventListener("pointerup", (e) => {
    if (!start) return;
    const p = point(e);
    const box = [Math.min(start.x, p.x), Math.min(start.y, p.y), Math.abs(p.x - start.x), Math.abs(p.y - start.y)]
      .map(Math.round);
    start = null;
    draft.remove();
    if (box[2] < 30 || box[3] < 30) return;
    addPanel(page.index, box);
  });
}

function addPanel(pageIndex, box) {
  const panels = state.project.panels;
  // Se inserta después de la última viñeta de esa página.
  let at = panels.length;
  for (let i = panels.length - 1; i >= 0; i--) if (panels[i].page <= pageIndex) { at = i + 1; break; }
  if (!panels.some((p) => p.page <= pageIndex)) at = 0;
  panels.splice(at, 0, { page: pageIndex, box, mode: "kenburns", effect: "auto", seconds: 3,
    prompt: "", bubbles: [], overlay_bubbles: true, transition: "cut", id: "nuevo" });
  markDirty();
  select(at);
}

// ---- editor ---------------------------------------------------------------
function select(i) {
  state.selected = i;
  renderPages();
  renderEditor();
}

function renderEditor() {
  const panel = state.project?.panels[state.selected];
  $("editor").hidden = !panel;
  if (!panel) return;
  $("ed-title").textContent = `Viñeta ${state.selected + 1} · página ${panel.page + 1}`;
  $("ed-mode").value = panel.mode;
  $("ed-effect").value = panel.effect;
  $("ed-seconds").value = panel.seconds;
  $("ed-prompt").value = panel.prompt;
  $("ed-overlay").checked = panel.overlay_bubbles;
  $("ed-transition").value = panel.transition;
  for (const el of document.querySelectorAll("[data-for]")) {
    el.hidden = el.dataset.for !== panel.mode;
  }
}

function markDirty() { state.dirty = true; $("save").textContent = "Guardar *"; }

function bind(id, key, parse = (v) => v, prop = "value") {
  $(id).addEventListener("change", () => {
    const panel = state.project.panels[state.selected];
    panel[key] = parse($(id)[prop]);
    markDirty();
    if (key === "mode") renderPages();
    renderEditor();
  });
}
bind("ed-mode", "mode");
bind("ed-effect", "effect");
bind("ed-seconds", "seconds", Number);
bind("ed-prompt", "prompt");
bind("ed-overlay", "overlay_bubbles", Boolean, "checked");
bind("ed-transition", "transition");

function move(delta) {
  const panels = state.project.panels, i = state.selected, j = i + delta;
  if (j < 0 || j >= panels.length) return;
  [panels[i], panels[j]] = [panels[j], panels[i]];
  markDirty();
  select(j);
}
$("ed-up").onclick = () => move(-1);
$("ed-down").onclick = () => move(1);
$("ed-delete").onclick = () => {
  state.project.panels.splice(state.selected, 1);
  markDirty();
  select(-1);
};
$("ed-bubbles-clear").onclick = () => {
  state.project.panels[state.selected].bubbles = [];
  markDirty();
  renderPages();
};
$("ed-suggest").onclick = async () => {
  if (state.dirty) await save();
  const panel = state.project.panels[state.selected];
  $("ed-suggest").disabled = true;
  try {
    const r = await putJSON(`/api/projects/${state.project.slug}/panels/${panel.id}/suggest`, {}, "POST");
    panel.prompt = r.prompt;
    markDirty();
    renderEditor();
  } catch (e) {
    alert(e.message);
  } finally {
    $("ed-suggest").disabled = false;
  }
};

// ---- guardar, detectar, render ---------------------------------------------
async function save() {
  const sel = state.selected;
  setProject(await putJSON(`/api/projects/${state.project.slug}`, { panels: state.project.panels }));
  state.selected = sel;
  renderPages();
  renderEditor();
  $("save").textContent = "Guardar";
}
$("save").onclick = () => save().catch((e) => alert(e.message));

$("redetect").onclick = async () => {
  if (!confirm("Se reemplazarán las viñetas y sus ajustes. ¿Continuar?")) return;
  setProject(await putJSON(`/api/projects/${state.project.slug}/detect`,
    { direction: $("direction").value }, "POST"));
  loadProjects();
};

$("render").onclick = async () => {
  try {
    if (state.dirty) await save();
    const job = await putJSON(`/api/projects/${state.project.slug}/render`, {}, "POST");
    $("render").disabled = true;
    $("job").hidden = false;
    pollJob(job.id);
  } catch (e) {
    alert(e.message);
  }
};

async function pollJob(id) {
  const job = await api(`/api/jobs/${id}`);
  $("job-bar").style.width = `${Math.round((100 * job.done) / Math.max(1, job.total))}%`;
  $("job-msg").textContent = job.status === "error" ? `Error: ${job.error}` : job.message;
  if (job.status === "running") return setTimeout(() => pollJob(id), 1000);
  $("render").disabled = false;
  if (job.status === "done") {
    const data = await api(`/api/projects/${state.project.slug}`);
    setProject(data);
    loadProjects();
  }
}

window.addEventListener("beforeunload", (e) => { if (state.dirty) e.preventDefault(); });
loadStatus();
loadProjects();
setInterval(loadStatus, 15000);
