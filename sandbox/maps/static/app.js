// Maps sandbox page: params, stage panels with synced map-accurate pan/zoom,
// hover tips, selection, issues, errors and a faint pmtiles basemap.

const EARTH = 6378137;
const SVGNS = "http://www.w3.org/2000/svg";

let state = null;
// View center in m and m per screen px, shared by every panel.
let view = null;
let selected = null;
// What the help dialog shows: {group} for a whole group, {group, name} for a
// param, {panel} for a map panel's key.
let help = null;
// Panel key -> {el, svg, base, map, mapUrl, html}.
const panels = new Map();

const protocol = new pmtiles.Protocol();
maplibregl.addProtocol("pmtiles", protocol.tile);

const $ = (sel) => document.querySelector(sel);

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const c of children) e.append(c);
  return e;
}

async function load() {
  apply(await (await fetch("/api/state")).json());
}

// Hot reload: refetch the state when the server reloaded code or params.json,
// reload the page (keeping the view) when static/ changed or the server came
// back. While the server does not answer, a banner covers the top.
let versions = null;
let down = false;
async function poll() {
  try {
    const v = await (await fetch("/api/version", { cache: "no-store" })).json();
    if (down || (versions && v.static !== versions.static)) {
      try {
        sessionStorage.setItem("view", JSON.stringify({ view, selected }));
      } catch {}
      location.reload();
      return;
    }
    if (versions && v.version !== versions.version) await load();
    versions = v;
  } catch {
    down = true;
    $("#down").hidden = false;
  }
  setTimeout(poll, 1000);
}

async function post(stage, name, value) {
  $("#msg").textContent = "";
  document.body.style.cursor = "progress";
  try {
    const res = await fetch("/api/param", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stage, name, value }),
    });
    const body = await res.json();
    if (!res.ok) $("#msg").textContent = body.error;
    else apply(body);
  } finally {
    document.body.style.cursor = "";
  }
}

function apply(next) {
  state = next;
  if (!state.docs) $("#msg").textContent = "The server is older than this page: restart it.";
  else $("#msg").textContent = state.reload_error || "";
  renderRunning();
  renderDag();
  renderParams();
  renderPanels();
  if (!view && state.frame) fit(state.frame.box);
  applyView();
  applySelection();
  renderHelp();
  if (state.basemap.status === "making") setTimeout(load, 3000);
}

// What is running: branch, commit, uncommitted files, feed, last reload.
function renderRunning() {
  const r = state.running;
  if (!r) return;
  $("#running").replaceChildren(
    el("b", {}, r.branch), ` at ${r.commit}, ${r.uncommitted} uncommitted`,
    el("br"), `feed ${r.feed.join(" + ")}, reloaded ${r.reloaded}`,
    el("br"), beforeText(state.before),
  );
}

function beforeText(b) {
  if (!b || b.status === "same") return "before: none (this is the accepted commit)";
  const head = `before: ${b.branch} at ${b.commit}`;
  if (b.status === "running") return `${head}, running`;
  if (b.status === "failed") return `${head}, failed: ${b.error}`;
  return `${head}, ready`;
}

// Pipeline DAG: stages from their inputs, each stage's panel keys under it;
// clicking a key shows or hides that panel. Redrawn only when it changes.
mermaid.initialize({ startOnLoad: false, securityLevel: "loose", theme: "neutral" });
let dagText = "";
window.togglePanel = (key) => {
  const shown = state.values.view.panels;
  post("view", "panels", shown.includes(key) ? shown.filter((k) => k !== key) : [...shown, key]);
};
async function renderDag() {
  const shown = new Set(state.values.view.panels);
  const lines = ["flowchart TD", "  classDef panel fill:#fff,stroke:#999", "  classDef on fill:#ffe9a8,stroke:#b58900"];
  const roots = new Set(state.stages.flatMap((s) => s.inputs).filter((i) => !state.stages.some((s) => s.name === i)));
  for (const r of roots) lines.push(`  S_${r}[(${r})]`);
  state.stages.forEach((stage, i) => {
    lines.push(`  S_${stage.name}[${stage.name}]`);
    for (const inp of stage.inputs) lines.push(`  S_${inp} --> S_${stage.name}`);
    stageKeys(stage).forEach((key, j) => {
      const id = `P_${i}_${j}`;
      lines.push(`  ${id}([${key}]):::${shown.has(key) ? "on" : "panel"}`);
      lines.push(`  S_${stage.name} -.- ${id}`);
      lines.push(`  click ${id} call togglePanel("${key}")`);
    });
  });
  const text = lines.join("\n");
  if (text === dagText) return;
  dagText = text;
  const { svg, bindFunctions } = await mermaid.render("dag-graph", text);
  $("#dag-svg").innerHTML = svg;
  bindFunctions?.($("#dag-svg"));
}

// Params, stats, issues and errors, one section per group.

function renderParams() {
  const groups = $("#groups");
  groups.replaceChildren();
  const mpp = state.values.view.m_per_px;
  for (const [group, schema] of Object.entries(state.schema)) {
    const stage = state.stages.find((s) => s.name === group);
    const head = el("h2", {}, el("button", { type: "button", class: "name", onclick: () => openHelp({ group }) }, group));
    if (stage) head.append(el("small", {}, stage.stale ? "stale" : `${stage.ms} ms`));
    if (group === "view") head.append(el("small", {}, `basemap ${state.basemap.status}`));
    const sec = el("section", { class: "group" }, head);
    for (const p of schema) sec.append(paramRow(group, p, state.values[group][p.name], mpp));
    if (stage) stageInfo(sec, stage);
    groups.append(sec);
  }
}

function paramRow(group, p, value, mpp) {
  const title = `${p.help}${p.min != null ? ` [${p.min}, ${p.max}]` : ""}`;
  const ctl = el("div", { class: "ctl" });
  const send = (v) => post(group, p.name, v);
  if (p.type === "bool") {
    const input = el("input", { type: "checkbox" });
    input.checked = value;
    input.addEventListener("change", () => send(input.checked));
    ctl.append(input);
  } else if (p.type === "date") {
    const input = el("input", { type: "date", value });
    input.addEventListener("change", () => send(input.value));
    ctl.append(input);
  } else if (p.type === "strings") {
    const list = el("div", { class: "checks" });
    for (const key of panelKeys()) {
      const input = el("input", { type: "checkbox" });
      input.checked = value.includes(key);
      input.addEventListener("change", () =>
        send(input.checked ? [...value, key] : value.filter((k) => k !== key)));
      list.append(el("label", {}, input, key));
    }
    ctl.append(list);
  } else if (p.type === "bbox") {
    const box = el("div", { class: "bbox" });
    const inputs = ["S", "W", "N", "E"].map((label, i) => {
      const input = el("input", { type: "number", step: "0.001", title: label, value: value[i] });
      input.addEventListener("change", () => send(inputs.map((x) => numberOf(x.value))));
      return input;
    });
    box.append(...inputs);
    ctl.append(box);
  } else {
    const input = el("input", { type: "number", step: "any", value });
    if (p.min != null) input.min = p.min;
    if (p.max != null) input.max = p.max;
    input.addEventListener("change", () => send(numberOf(input.value, p.type === "int")));
    ctl.append(input);
    if (p.unit) ctl.append(el("span", { class: "unit" }, p.unit));
    if (p.unit === "m") ctl.append(el("span", { class: "unit" }, `= ${(value / mpp).toFixed(1)} px`));
  }
  const name = el("button", { type: "button", class: "name", onclick: () => openHelp({ group, name: p.name }) }, p.name);
  return el("div", { class: "param", title }, name, ctl);
}

function numberOf(text, int = false) {
  if (text.trim() === "") return null;
  return int ? parseInt(text, 10) : Number(text);
}

function stageInfo(sec, stage) {
  if (stage.stale) sec.append(el("div", { class: "stale" }, "stale: an input failed"));
  if (stage.error) {
    sec.append(
      el(
        "div",
        { class: "error" },
        el("strong", {}, stage.error.exception),
        el("pre", {}, stage.error.traceback),
        el("pre", {}, JSON.stringify(stage.error.params, null, 1)),
      ),
    );
  }
  if (stage.stats) {
    const dl = el("dl", { class: "stats" });
    for (const [k, v] of Object.entries(stage.stats)) dl.append(el("dt", {}, k), el("dd", {}, String(v)));
    sec.append(dl);
  }
  if (stage.side) {
    const side = el("div", { class: "side" });
    side.innerHTML = stage.side;
    sec.append(side);
  }
  if (stage.issues && stage.issues.length) {
    sec.append(el("div", {}, `${stage.issues.length} issues`));
    const ul = el("ul", { class: "issues" });
    for (const issue of stage.issues) {
      const li = el("li", {}, el("span", { class: "kind" }, issue.kind), issue.text);
      li.addEventListener("click", () => {
        if (issue.target) select(issue.target);
        if (issue.box) fit(issue.box, 0.3);
        applyView();
      });
      ul.append(li);
    }
    sec.append(ul);
  }
}

// Help dialog: a param's or a whole group's docs, refreshed on every state.

function openHelp(target) {
  help = target;
  renderHelp();
  $("#help").show();
}

function renderHelp() {
  if (!help || !state?.docs) return;
  const { group, name, panel } = help;
  const schema = state.schema[group];
  const body = $("#help-body");
  body.replaceChildren();
  if (panel) {
    $("#help-title").textContent = `${panel} key`;
    body.append(keyNodes(panel));
  } else if (name) {
    const p = schema.find((x) => x.name === name);
    $("#help-title").textContent = `${group}.${name}`;
    body.append(paramFacts(group, p), ...docNodes(p.doc));
  } else {
    $("#help-title").textContent = group;
    body.append(...docNodes(state.docs[group]));
    for (const p of schema) body.append(el("h3", {}, p.name), paramFacts(group, p), ...docNodes(p.doc));
    const stage = state.stages.find((s) => s.name === group);
    for (const name of Object.keys(stage?.key ?? {})) body.append(el("h3", {}, `${group}/${name} key`), keyNodes(`${group}/${name}`));
  }
}

// A panel's key rows from its stage, then the page's hover and selection colors.
function keyNodes(panel) {
  const p = panels.get(panel);
  const from = p?.before ? state.before?.stages ?? [] : state.stages;
  const rows = from.find((s) => s.name === p?.stage)?.key?.[p?.key ?? panel] ?? [];
  const css = getComputedStyle(document.documentElement);
  const page = [
    ["hover", "--hover", "hovered object, and the same id in every panel and the side"],
    ["selected", "--sel", "clicked object (click empty map to clear); its route's details show"],
  ].map(([label, color, text]) => ({
    swatch: `<line x1="2" y1="7" x2="26" y2="7" stroke="${css.getPropertyValue(color)}" stroke-width="3" stroke-linecap="round"/>`,
    label,
    text,
  }));
  const table = el("div", { class: "keyrows" });
  for (const k of [...rows, ...page]) {
    const swatch = document.createElementNS(SVGNS, "svg");
    swatch.setAttribute("viewBox", "0 0 28 14");
    swatch.setAttribute("width", "28");
    swatch.setAttribute("height", "14");
    swatch.innerHTML = k.swatch;
    table.append(swatch, el("b", {}, k.label), el("span", {}, k.text));
  }
  return table;
}

// Type, unit, range, default and current value of a param.
function paramFacts(group, p) {
  const value = state.values[group][p.name];
  const show = (v) => (typeof v === "object" ? JSON.stringify(v) : String(v));
  const facts = [p.type + (p.unit ? `, ${p.unit}` : "")];
  if (p.min != null) facts.push(`range [${p.min}, ${p.max}]`);
  facts.push(`default ${show(p.default)}`);
  let current = `current ${show(value)}`;
  if (p.unit === "m") current += ` (= ${(value / state.values.view.m_per_px).toFixed(1)} px)`;
  facts.push(current);
  return el("div", { class: "facts" }, el("em", {}, p.help), el("div", {}, facts.join("; ")));
}

// Doc text to nodes: "# " lines are headings, "- " lines start list items,
// indented lines continue the item, blank lines end paragraphs and lists.
function docNodes(text) {
  const out = [];
  let para = null;
  let list = null;
  let item = null;
  for (const line of text.split("\n")) {
    const t = line.trim();
    if (!t) {
      para = list = item = null;
    } else if (t.startsWith("# ")) {
      para = list = item = null;
      out.push(el("h4", {}, t.slice(2)));
    } else if (t.startsWith("- ")) {
      para = null;
      if (!list) out.push((list = el("ul")));
      list.append((item = el("li", {}, t.slice(2))));
    } else if (item && /^\s/.test(line)) {
      item.append(` ${t}`);
    } else {
      list = item = null;
      if (para) para.append(` ${t}`);
      else out.push((para = el("p", {}, t)));
    }
  }
  return out;
}

// Map panels: one per stage panel, kept with their last fragment when the
// stage fails or goes stale.

function renderPanels() {
  const maps = $("#maps");
  for (const stage of state.stages) {
    for (const key of stageKeys(stage)) {
      let p = panels.get(key);
      if (!p) {
        p = makePanel(key, key);
        p.stage = stage.name;
        p.key = key;
        panels.set(key, p);
        maps.append(p.el);
      }
      const html = stage.panels ? stage.panels[key] : p.html;
      if (html !== p.html) {
        p.svg.innerHTML = scopeIds(html, key);
        p.html = html;
      }
      p.el.classList.toggle("stale", stage.stale);
      p.el.classList.toggle("failed", !!stage.error);
      p.badge.textContent = stage.stale ? "stale" : stage.error ? "error" : "";
      p.el.hidden = !state.values.view.panels.includes(key);
      basemap(p);
    }
  }
  renderBefore();
}

// Before panels: the accepted line's drawing of each shown panel, right
// after the panel itself. Hidden when there is no before (on the accepted
// commit with nothing uncommitted) or it is not ready.
function renderBefore() {
  const b = state.before;
  const ready = b?.status === "ready";
  for (const [k, p] of panels) if (p.before && !ready) p.el.hidden = true;
  if (!ready) return;
  for (const stage of b.stages) {
    for (const [key, html] of Object.entries(stage.panels ?? {})) {
      const bk = `${key}~before`;
      let p = panels.get(bk);
      if (!p) {
        p = makePanel(bk, `${key} before`);
        Object.assign(p, { stage: stage.name, key, before: true });
        panels.set(bk, p);
        p.el.classList.add("before");
      }
      const after = panels.get(key);
      if (after) after.el.after(p.el);
      else $("#maps").append(p.el);
      if (html !== p.html) {
        p.svg.innerHTML = scopeIds(html, bk);
        p.html = html;
      }
      p.badge.textContent = stage.error ? "error" : "";
      p.el.hidden = !state.values.view.panels.includes(key);
      basemap(p);
    }
  }
  for (const [k, p] of panels) {
    if (p.before && !b.stages.some((s) => s.panels && p.key in s.panels)) p.el.hidden = true;
  }
}

// Every stage panel key in pipeline order, including those of a failed or
// stale stage still on the page.
function panelKeys() {
  return state.stages.flatMap(stageKeys);
}

// A stage's panel keys: from its result, else those still on the page.
function stageKeys(stage) {
  return stage.panels
    ? Object.keys(stage.panels)
    : [...panels.entries()].filter(([, p]) => p.stage === stage.name && !p.before).map(([k]) => k);
}

// Panel SVG with its def ids and url(#) refs prefixed by the panel key: the
// panels share one document, and a ref to a hidden panel's def draws nothing.
function scopeIds(html, key) {
  const ns = `${key.replace(/[^\w-]/g, "-")}-`;
  return html.replace(/(?<![\w-])id="/g, `id="${ns}`).replace(/url\(#/g, `url(#${ns}`);
}

function makePanel(key, title) {
  const svg = document.createElementNS(SVGNS, "svg");
  const base = el("div", { class: "base" });
  const badge = el("div", { class: "badge" });
  const p = { svg, base, badge, map: null, mapUrl: null, html: null };
  const keyButton = el("button", { type: "button", class: "keybtn", onclick: () => openHelp({ panel: key }) }, "Key");
  p.el = el("div", { class: "panel" }, base, svg, el("div", { class: "title" }, title), badge, keyButton);
  panZoom(svg);
  hover(svg);
  return p;
}

function basemap(p) {
  const on = state.values.view.basemap && state.basemap.status === "ready" && !p.el.hidden;
  const url = on ? state.basemap.url : null;
  if (url === p.mapUrl) return;
  if (p.map) p.map.remove();
  p.map = null;
  p.mapUrl = url;
  if (!url) return;
  p.map = new maplibregl.Map({
    container: p.base,
    interactive: false,
    fadeDuration: 0,
    attributionControl: { compact: true },
    style: {
      version: 8,
      glyphs: "https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf",
      sprite: "https://protomaps.github.io/basemaps-assets/sprites/v4/light",
      sources: {
        protomaps: {
          type: "vector",
          url: `pmtiles://${location.origin}${url}`,
          attribution: '<a href="https://protomaps.com">Protomaps</a> &copy; <a href="https://openstreetmap.org">OpenStreetMap</a>',
        },
      },
      layers: basemaps.layers("protomaps", basemaps.namedFlavor("light"), { lang: "en" }),
    },
  });
  p.map.on("load", () => camera(p));
}

// View: center and m per px, applied to every panel's viewBox and basemap.

function fit(box, pad = 0.02) {
  const [x0, y0, x1, y1] = box;
  const rect = $("#maps > .panel:not([hidden])")?.getBoundingClientRect() ?? $("#maps").getBoundingClientRect();
  const w = (x1 - x0) * (1 + 2 * pad) || 200;
  const h = (y1 - y0) * (1 + 2 * pad) || 200;
  view = { x: (x0 + x1) / 2, y: (y0 + y1) / 2, mpp: Math.max(w / rect.width, h / rect.height) };
}

function applyView() {
  if (!view) return;
  for (const p of panels.values()) {
    const r = p.svg.getBoundingClientRect();
    const w = r.width * view.mpp;
    const h = r.height * view.mpp;
    p.svg.setAttribute("viewBox", `${view.x - w / 2} ${view.y - h / 2} ${w} ${h}`);
    camera(p);
  }
  const target = state ? state.values.view.m_per_px : 0;
  $("#zoom").textContent = `${view.mpp.toFixed(2)} m/px (target ${target}, x${(target / view.mpp).toFixed(2)})`;
}

function camera(p) {
  if (!p.map || !state.frame) return;
  const { lat, lon } = state.frame;
  const k = EARTH * Math.cos((lat * Math.PI) / 180);
  const my0 = -Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
  const my = my0 + view.y / k;
  const center = [lon + ((view.x / k) * 180) / Math.PI, ((2 * Math.atan(Math.exp(-my)) - Math.PI / 2) * 180) / Math.PI];
  const zoom = Math.log2((2 * Math.PI * k) / (512 * view.mpp));
  p.map.resize();
  p.map.jumpTo({ center, zoom });
}

function panZoom(svg) {
  let drag = null;
  svg.addEventListener("pointerdown", (e) => {
    drag = { x: e.clientX, y: e.clientY, moved: false };
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 3) return;
    drag.moved = true;
    svg.classList.add("dragging");
    view.x -= dx * view.mpp;
    view.y -= dy * view.mpp;
    drag.x = e.clientX;
    drag.y = e.clientY;
    applyView();
  });
  svg.addEventListener("pointerup", (e) => {
    const click = drag && !drag.moved;
    drag = null;
    svg.classList.remove("dragging");
    if (click) {
      const hit = document.elementsFromPoint(e.clientX, e.clientY).find((n) => n.dataset?.id && svg.contains(n));
      select(hit ? hit.dataset.id : null);
    }
  });
  svg.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const r = svg.getBoundingClientRect();
      const px = e.clientX - r.left - r.width / 2;
      const py = e.clientY - r.top - r.height / 2;
      const wx = view.x + px * view.mpp;
      const wy = view.y + py * view.mpp;
      view.mpp *= Math.exp(e.deltaY * 0.0015);
      view.x = wx - px * view.mpp;
      view.y = wy - py * view.mpp;
      applyView();
    },
    { passive: false },
  );
}

// Hover and selection, matched by data-id across every panel and the side.

function sameId(id) {
  const q = `[data-id="${CSS.escape(id)}"]`;
  return document.querySelectorAll(`#maps ${q}, #side ${q}`);
}

function hover(root) {
  const tip = $("#tip");
  let current = null;
  root.addEventListener("pointermove", (e) => {
    const t = e.target.closest?.("[data-tip]");
    const id = t?.dataset.id ?? null;
    if (id !== current) {
      if (current) sameId(current).forEach((n) => n.classList.remove("hover"));
      if (id) sameId(id).forEach((n) => n.classList.add("hover"));
      current = id;
    }
    tip.hidden = !t;
    if (t) {
      tip.textContent = t.dataset.tip;
      tip.style.left = `${e.clientX + 12}px`;
      tip.style.top = `${e.clientY + 12}px`;
    }
  });
  root.addEventListener("pointerleave", () => {
    if (current) sameId(current).forEach((n) => n.classList.remove("hover"));
    current = null;
    tip.hidden = true;
  });
}

function select(id) {
  selected = id;
  applySelection();
}

// The selection's group: the first data-for ancestor or data-group of an
// element with its id. Details for that group are shown, others hidden.
function applySelection() {
  document.querySelectorAll(".sel").forEach((n) => n.classList.remove("sel"));
  let tip = "";
  let group = null;
  if (selected) {
    for (const n of sameId(selected)) {
      n.classList.add("sel");
      if (n.closest("#maps")) n.parentNode.append(n);
      tip = n.dataset.tip ?? selected;
      group ??= n.closest("[data-for]")?.dataset.for ?? n.dataset.group ?? null;
    }
  }
  document.querySelectorAll(".detail").forEach((n) => n.classList.toggle("on", n.dataset.for === group));
  document.body.classList.toggle("has-sel", !!selected);
  $("#selected").textContent = tip;
}

// Center the view on the first map element with the id, keeping the zoom.
function center(id) {
  const n = document.querySelector(`#maps [data-id="${CSS.escape(id)}"]`);
  if (!n || !view) return;
  const b = n.getBBox();
  view.x = b.x + b.width / 2;
  view.y = b.y + b.height / 2;
  applyView();
}

// Search: every data-id element in the panels, matched by id or its part
// after the prefix (exact first, then prefix) or tip text; picking one
// selects and zooms to it.

function findIds(q) {
  q = q.trim().toLowerCase();
  if (!q) return [];
  const found = new Map();
  for (const n of document.querySelectorAll("#maps [data-id]")) {
    const id = n.dataset.id;
    const tip = n.dataset.tip ?? "";
    const prev = found.get(id);
    if (!prev || tip.length > prev.tip.length) found.set(id, { id, tip });
  }
  const rank = ({ id, tip }) => {
    const low = id.toLowerCase();
    const bare = low.slice(low.indexOf(":") + 1);
    if (low === q || bare === q) return 0;
    if (low.startsWith(q) || bare.startsWith(q)) return 1;
    return tip.toLowerCase().includes(q) ? 2 : -1;
  };
  return [...found.values()]
    .map((h) => ({ ...h, rank: rank(h) }))
    .filter((h) => h.rank >= 0)
    .sort((a, b) => a.rank - b.rank || a.id.localeCompare(b.id, undefined, { numeric: true }))
    .slice(0, 50);
}

function gotoId(id) {
  const n = document.querySelector(`#maps [data-id="${CSS.escape(id)}"]`);
  select(id);
  if (n) {
    const b = n.getBBox();
    fit([b.x, b.y, b.x + b.width, b.y + b.height], 1.5);
    applyView();
  }
  $("#hub-results").hidden = true;
}

{
  const input = $("#hub-q");
  const list = $("#hub-results");
  let hits = [];
  let at = 0;
  const show = () => {
    list.replaceChildren(
      ...hits.map((h, i) => {
        const li = el("li", { class: i === at ? "on" : "", title: h.tip }, el("b", {}, h.id), h.tip);
        li.addEventListener("mousedown", (e) => {
          e.preventDefault();
          gotoId(h.id);
        });
        return li;
      }),
    );
    list.hidden = !hits.length;
    list.children[at]?.scrollIntoView({ block: "nearest" });
  };
  input.addEventListener("input", () => {
    hits = findIds(input.value);
    at = 0;
    show();
  });
  input.addEventListener("focus", () => {
    hits = findIds(input.value);
    show();
  });
  input.addEventListener("blur", () => (list.hidden = true));
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!hits.length) return;
      at = (at + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % hits.length;
      show();
    } else if (e.key === "Enter" && hits[at]) {
      gotoId(hits[at].id);
    } else if (e.key === "Escape") {
      list.hidden = true;
    }
  });
}

$("#fit").addEventListener("click", () => {
  if (state?.frame) fit(state.frame.box);
  applyView();
});
$("#side").addEventListener("click", (e) => {
  const n = e.target.closest("[data-id]");
  if (!n || n.closest(".issues")) return;
  select(n.dataset.id);
  center(n.dataset.id);
});
hover($("#side"));
$("#help-close").addEventListener("click", () => {
  help = null;
  $("#help").close();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && help) $("#help-close").click();
  if (e.key === "/" && !e.target.closest("input")) {
    e.preventDefault();
    $("#hub-q").focus();
  }
});
window.addEventListener("resize", applyView);
try {
  const saved = JSON.parse(sessionStorage.getItem("view") || "null");
  sessionStorage.removeItem("view");
  if (saved) ({ view, selected } = saved);
} catch {}
load().catch(() => {}).then(poll);
