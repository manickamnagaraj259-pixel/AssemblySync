// AssemblySync front end: plain JS, SVG drawn by hand.
const $ = (s) => document.querySelector(s);
const NS = "http://www.w3.org/2000/svg";

const ui = {
  scenarios: [],
  name: null,
  scn: null,
  first: null,     // state of the very first run (before any repair)
  state: null,     // current state
  view: "floor",
  selected: null,  // highlighted part
  busy: false,
  newRule: -1,
};

async function api(path, body) {
  const res = await fetch(path, body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : undefined);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

function el(tag, attrs = {}, parent) {
  const isSvg = ["svg", "g", "rect", "line", "text", "path", "circle", "defs", "pattern", "marker", "title"].includes(tag);
  const n = isSvg ? document.createElementNS(NS, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "text") n.textContent = v;
    else if (k === "class") n.setAttribute("class", v);
    else n.setAttribute(k, v);
  }
  if (parent) parent.appendChild(n);
  return n;
}

const fmt = (n) => (n === null || n === undefined ? "∞" : Math.round(n).toLocaleString("en-US"));
const cycleParts = (st) => new Set((st && st.cycle ? st.cycle : []).map((e) => e.waiter));

// ---------------------------------------------------------------- loading
async function init() {
  ui.scenarios = await api("/api/scenarios");
  const start = ui.scenarios.find((s) => s.name === "main") || ui.scenarios[0];
  renderScenarioList();
  await selectScenario(start.name);
}

function renderScenarioList() {
  const box = $("#scenarios");
  box.innerHTML = "";
  for (const s of ui.scenarios) {
    const wrap = el("div", { class: "scn-row" + (s.name === ui.name ? " on" : "") }, box);
    const b = el("button", { class: "row" + (s.name === ui.name ? " on" : "") }, wrap);
    el("span", { class: "scn-name", text: s.title.split(":")[0], title: s.title }, b);
    el("span", { class: "meta", text: s.edited ? "edited" : `${s.parts} parts` }, b);
    b.onclick = () => !ui.busy && selectScenario(s.name);
    const edit = el("button", { class: "icon-btn edit", "aria-label": `Edit ${s.title}`, title: "Edit stations, parts and times" }, wrap);
    edit.innerHTML = '<svg viewBox="0 0 24 24" class="ico"><path d="M12 20h9"/><path d="M16.4 3.6a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>';
    edit.onclick = async () => {
      if (ui.busy) return;
      if (s.name !== ui.name) await selectScenario(s.name);
      Editor.open(ui.scn, afterSave);
    };
  }
}

async function selectScenario(name) {
  ui.name = name;
  ui.scn = await api(`/api/scenarios/${name}`);
  ui.first = ui.state = null;
  ui.selected = null;
  ui.view = "floor";
  renderScenarioList();
  render();
}

// ---------------------------------------------------------------- actions
async function run() {
  await busy("Solving the plan and running it on the floor", async () => {
    ui.first = ui.state = await api("/api/run", { scenario: ui.name, rules: [] });
    ui.newRule = -1;
    ui.view = "floor";
  });
}

async function repairStep() {
  const before = ui.state.rules.length;
  const st = await api("/api/repair", { scenario: ui.name, rules: ui.state.rules, mode: "step" });
  ui.state = st;
  ui.newRule = st.rules.length > before ? st.rules.length - 1 : -1;
}

async function repairOne() {
  await busy("Trying one rule per part in the circular wait", repairStep);
}

async function repairAll() {
  await busy("Planning every part with no waiting space, then running it on the floor", async () => {
    const before = ui.state.rules.length;
    ui.state = await api("/api/repair", { scenario: ui.name, rules: ui.state.rules, mode: "all" });
    ui.newRule = ui.state.rules.length > before ? before : -1;
  });
}

async function busy(msg, fn) {
  ui.busy = true;
  render(true);
  setVerdict("busy", msg);
  try { await fn(); }
  catch (e) { console.error(e); setVerdict("frozen", "Something went wrong talking to the solver. Check the server log"); }
  ui.busy = false;
  render();
}

// ---------------------------------------------------------------- render
function render(keepVerdict = false) {
  const { scn, state } = ui;
  if (!scn) return;
  $("#title").textContent = scn.title;
  const asm = scn.assembly.time ? `, assembly ${scn.assembly.time} min` : "";
  $("#subtitle").textContent = `${scn.parts.length} parts on ${scn.machines.length} stations${asm}`;

  $("#btn-run").disabled = ui.busy;
  const canRepair = !ui.busy && state && !state.sim.completed;
  $("#btn-step").disabled = !canRepair;
  $("#btn-all").disabled = !canRepair;

  renderParts();
  renderStations();
  renderStats();
  renderSeg();
  renderGantt();
  renderGraph();
  renderRules();
  if (!keepVerdict) renderVerdict();
}

function renderParts() {
  const box = $("#parts");
  box.innerHTML = "";
  const cyc = cycleParts(ui.state);
  $("#part-count").textContent = ui.scn.parts.length;
  for (const p of ui.scn.parts) {
    const b = el("button", { class: "part" + (ui.selected === p.id ? " on" : "") + (cyc.has(p.id) ? " cyc" : "") }, box);
    el("span", { class: "pid", text: p.id, title: p.id }, b);
    const r = el("span", { class: "route" }, b);
    r.innerHTML = p.steps
      .map((s) => { const [m, t] = Object.entries(s)[0]; return `<b>${m}</b> ${t}`; })
      .join("  →  ");
    b.title = p.steps.map((s, i) => { const [m, t] = Object.entries(s)[0]; return `Step ${i + 1}: ${m}, ${t} min`; }).join("\n");
    b.onclick = () => { ui.selected = ui.selected === p.id ? null : p.id; renderParts(); renderGantt(); };
  }
}

function renderStations() {
  const box = $("#stations");
  box.innerHTML = "";
  const st = ui.state;
  for (const m of ui.scn.machines) {
    const row = el("div", { class: "row" }, box);
    let cls = "", note = "Not run";
    if (st) {
      const sim = st.sim;
      if (sim.completed) {
        cls = "run";
        note = `${fmt(sim.idle_by_machine[m])} min idle`;
      } else {
        const h = sim.holds[m];
        cls = h ? "frozen" : "block";
        note = h ? `Holds ${h.part}` : "Empty";
      }
    }
    el("span", { class: "light " + cls }, row);
    el("span", { class: "station-name", text: m }, row);
    el("span", { class: "meta", text: note }, row);
  }
}

function renderStats() {
  const st = ui.state;
  const idle = $("#s-idle"), mk = $("#s-makespan");
  idle.classList.remove("bad"); mk.classList.remove("bad");
  if (!st) {
    idle.textContent = $("#s-promised").textContent = mk.textContent = "–";
    $("#s-rules").textContent = "0";
    $("#s-idle-note").textContent = "minutes, all stations";
    $("#s-makespan-note").textContent = "minutes to assembled product";
    return;
  }
  const sim = st.sim;
  $("#s-promised").textContent = fmt(ui.first.plan.idle);
  if (sim.completed) {
    idle.textContent = fmt(sim.total_idle);
    $("#s-idle-note").textContent = `minutes, vs ${fmt(ui.first.plan.idle)} promised before repair`;
    mk.textContent = fmt(sim.makespan);
    $("#s-makespan-note").textContent = `minutes, solver first promised ${fmt(ui.first.plan.makespan)}`;
  } else {
    idle.textContent = "∞"; idle.classList.add("bad");
    $("#s-idle-note").textContent = `stations stand still from minute ${sim.freeze_time}`;
    mk.textContent = "Never"; mk.classList.add("bad");
    $("#s-makespan-note").textContent = `the solver promised ${fmt(st.plan.makespan)} minutes`;
  }
  $("#s-rules").textContent = st.rules.length;
  $("#s-rules-note").textContent = st.fallback ? "fell back to one part at a time" : "by the repair loop";
}

function renderSeg() {
  const titles = { floor: "Floor run", plan: "Solver plan", first: "Before repair" };
  document.querySelectorAll(".seg button").forEach((b) => {
    const v = b.dataset.view;
    b.classList.toggle("on", v === ui.view);
    b.disabled = !ui.state || (v === "first" && ui.state === ui.first);
  });
  $("#gantt-title").textContent = titles[ui.view];
}

function renderVerdict() {
  const st = ui.state;
  if (!st) return setVerdict("", "Press Run plan to schedule the parts and run the plan on the floor");
  const sim = st.sim;
  if (sim.completed) {
    const how = st.fallback ? ", one part at a time"
      : st.rules.length === ui.scn.parts.length ? " once every part is planned with no waiting space"
      : st.rules.length ? ` after ${st.rules.length} repair rule${st.rules.length > 1 ? "s" : ""}` : "";
    return setVerdict("runs", `<strong>The plan runs to the end${how}.</strong> Assembly starts at minute ${sim.assembly_start}, with ${fmt(sim.total_idle)} minutes of station idle`);
  }
  const c = st.cycle || [];
  const names = c.map((e) => e.waiter);
  const list = names.length > 2 ? names.slice(0, -1).join(", ") + " and " + names.at(-1) : names.join(" and ");
  setVerdict("frozen", `<strong>Deadlock at minute ${sim.freeze_time}.</strong> ${list} each hold the station the next one needs, so this plan never finishes`);
}

function setVerdict(cls, html) {
  const v = $("#verdict");
  v.className = "verdict " + cls;
  $("#verdict-text").innerHTML = html;
}

// ---------------------------------------------------------------- gantt
function ganttData() {
  const st = ui.view === "first" ? ui.first : ui.state;
  if (!st) return null;
  if (ui.view === "plan") {
    const p = st.plan;
    return {
      segs: p.ops.map((o) => ({ ...o, kind: "process" })),
      end: p.makespan,
      asm: ui.scn.assembly.time ? [p.assembly_start, p.makespan] : null,
      freeze: null,
      cyc: new Set(),
      horizon: p.makespan,
    };
  }
  const sim = st.sim;
  const horizon = sim.completed ? sim.makespan : Math.max(st.plan.makespan, Math.ceil(sim.freeze_time * 1.4));
  return {
    segs: sim.segments,
    end: sim.completed ? sim.makespan : sim.freeze_time,
    asm: sim.completed && ui.scn.assembly.time ? [sim.assembly_start, sim.makespan] : null,
    freeze: sim.completed ? null : sim.freeze_time,
    cyc: cycleParts(st),
    horizon,
  };
}

function niceStep(span, px) {
  const raw = span / Math.max(1, px / 64);
  for (const s of [1, 2, 5, 10, 20, 25, 50, 100]) if (s >= raw) return s;
  return 200;
}

function renderGantt() {
  const box = $("#gantt");
  box.innerHTML = "";
  box.classList.toggle("dim", !!ui.selected);
  const d = ganttData();
  const rows = [...ui.scn.machines, ...(ui.scn.assembly.time ? ["Assembly"] : [])];
  const longest = Math.max(...rows.map((r) => r.length));
  const W = Math.max(480, box.clientWidth), L = Math.min(140, Math.max(72, longest * 7.4 + 16)), R = 16, T = 24, rowH = 40, gap = 8;
  const H = T + rows.length * (rowH + gap) + 24;
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H }, box);
  const defs = el("defs", {}, svg);
  const pat = el("pattern", { id: "hatch", width: 4, height: 4, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
  el("rect", { width: 1.5, height: 4, fill: "#f2a93b" }, pat);
  const patR = el("pattern", { id: "hatchR", width: 4, height: 4, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
  el("rect", { width: 1.5, height: 4, fill: "#e5484d" }, patR);

  const horizon = d ? d.horizon : 60;
  const x = (t) => L + (t / horizon) * (W - L - R);
  const y = (i) => T + i * (rowH + gap);

  // grid + axis
  const step = niceStep(horizon, W - L - R);
  const ax = el("g", { class: "axis" }, svg);
  for (let t = 0; t <= horizon; t += step) {
    el("line", { class: "tick", x1: x(t), x2: x(t), y1: T - 4, y2: H - 20 }, ax);
    el("text", { x: x(t), y: H - 4, "text-anchor": "middle", text: t }, ax);
  }
  rows.forEach((r, i) => {
    el("text", { class: "rowlabel" + (r === "Assembly" ? "" : " mc"), x: 0, y: y(i) + rowH / 2 + 4, text: r }, svg);
    el("rect", { x: L, y: y(i), width: W - L - R, height: rowH, rx: 6, fill: "rgba(237,237,237,0.02)" }, svg);
  });
  if (!d) {
    el("text", { class: "rowlabel", x: L + 12, y: y(0) + rowH / 2 + 4, text: "No run yet" }, svg);
    return;
  }

  for (const s of d.segs) {
    const i = ui.scn.machines.indexOf(s.machine);
    const inCyc = d.cyc.has(s.part);
    const hl = ui.selected === s.part;
    const g = el("g", { class: "bar" + (hl ? " hl" : "") }, svg);
    let x1 = x(s.start), x2 = x(s.end);
    const yy = y(i) + 4, hh = rowH - 8;
    if (s.kind === "blocked") {
      if (s.open) x2 = x(horizon);
      el("rect", { x: x1, y: yy, width: Math.max(2, x2 - x1), height: hh, rx: 4,
        fill: s.open ? "url(#hatchR)" : "url(#hatch)", stroke: s.open ? "#e5484d" : "#f2a93b", "stroke-opacity": 0.6, "stroke-width": 1 }, g);
    } else {
      el("rect", { x: x1 + 0.5, y: yy, width: Math.max(2, x2 - x1 - 1), height: hh, rx: 4,
        fill: hl ? "#ededed" : inCyc ? "rgba(229,72,77,0.18)" : "#3a3a3e",
        stroke: inCyc ? "#e5484d" : "none", "stroke-width": 1.5 }, g);
      const room = Math.floor((x2 - x1 - 10) / 6.8);
      if (room >= 2) {
        const label = s.part.length <= room ? s.part : s.part.slice(0, Math.max(1, room - 1)) + "…";
        const t = el("text", { x: x1 + 6, y: yy + hh / 2 + 4, text: label }, g);
        if (hl) t.setAttribute("style", "fill:#141415");
      }
    }
    el("title", { text: `${s.part} step ${s.step + 1} on ${s.machine}\n${s.kind === "blocked" ? "Blocked" : "Machining"} ${s.start} to ${s.open ? "never" : s.end} min` }, g);
  }

  if (d.asm) {
    const i = rows.length - 1;
    const g = el("g", { class: "bar" }, svg);
    el("rect", { x: x(d.asm[0]), y: y(i) + 4, width: x(d.asm[1]) - x(d.asm[0]), height: rowH - 8, rx: 4, fill: "#a1a1a6" }, g);
    el("text", { x: x(d.asm[0]) + 6, y: y(i) + rowH / 2 + 4, text: "Assembly", style: "fill:#141415" }, g);
  }

  if (d.freeze !== null) {
    const fx = x(d.freeze);
    el("rect", { x: fx, y: T - 4, width: x(horizon) - fx, height: H - 20 - T + 4, fill: "rgba(229,72,77,0.04)" }, svg);
    el("line", { x1: fx, x2: fx, y1: T - 4, y2: H - 20, stroke: "#e5484d", "stroke-width": 1.5 }, svg);
    const lbl = `Frozen at ${d.freeze}`;
    el("text", { x: fx + 6, y: 12, text: lbl, style: "font:500 11px 'IBM Plex Mono',monospace;fill:#e5484d" }, svg);
  }
}

// ---------------------------------------------------------------- graph
function renderGraph() {
  const box = $("#graph"), list = $("#edges");
  box.innerHTML = ""; list.innerHTML = "";
  const st = ui.state;
  $("#graph-meta").textContent = "";
  if (!st || st.sim.completed) {
    const e = el("div", { class: "empty" + (st ? " runs" : "") }, box);
    el("span", { class: "lamp" }, e);
    el("span", { text: st ? "No circular wait. Every station hands its part on" : "The wait-for graph appears when a run gets stuck" }, e);
    return;
  }
  const cyc = st.cycle || [];
  $("#graph-meta").textContent = `cycle of ${cyc.length}`;
  const W = 320, H = 220, cx = W / 2, cy = H / 2, r = cyc.length === 2 ? 72 : 76;
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}` }, box);
  const defs = el("defs", {}, svg);
  const mk = el("marker", { id: "arr", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, defs);
  el("path", { d: "M0 0 L10 5 L0 10 z", fill: "#e5484d" }, mk);
  const pos = cyc.map((_, i) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / cyc.length + (cyc.length === 2 ? Math.PI / 2 : 0);
    return [cx + r * Math.cos(a) * 1.25, cy + r * Math.sin(a)];
  });
  const R = 20;
  cyc.forEach((e, i) => {
    const [x1, y1] = pos[i], [x2, y2] = pos[(i + 1) % cyc.length];
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy);
    const ux = dx / len, uy = dy / len;
    // bend outward so two-part cycles show two separate arcs
    let nx = -uy, ny = ux;
    const bend = cyc.length === 2 ? 36 : 18;
    // for 3+ parts always bend away from the centre, so labels sit outside
    if (cyc.length > 2 && nx * ((x1 + x2) / 2 - cx) + ny * ((y1 + y2) / 2 - cy) < 0) { nx = -nx; ny = -ny; }
    const sx = x1 + ux * R, sy = y1 + uy * R, ex = x2 - ux * (R + 2), ey = y2 - uy * (R + 2);
    const mx = (x1 + x2) / 2 + nx * bend, my = (y1 + y2) / 2 + ny * bend;
    el("path", { class: "edge", d: `M${sx} ${sy} Q${mx} ${my} ${ex} ${ey}`, "marker-end": "url(#arr)" }, svg);
    el("text", { class: "elabel", x: mx + nx * 14, y: my + ny * 14 + 4, text: `needs ${e.machine}` }, svg);
  });
  cyc.forEach((e, i) => {
    const g = el("g", { class: "node cyc" }, svg);
    el("circle", { cx: pos[i][0], cy: pos[i][1], r: R }, g);
    el("text", { x: pos[i][0], y: pos[i][1], text: e.waiter.length > 5 ? e.waiter.slice(0, 4) + "…" : e.waiter }, g);
    el("title", { text: e.waiter }, g);
  });
  for (const e of cyc) el("li", { text: `${e.waiter} needs ${e.machine}, but ${e.holder} is on it and cannot move` }, list);
}

// ---------------------------------------------------------------- rules
function renderRules() {
  const ol = $("#rules"), tried = $("#tried");
  ol.innerHTML = "";
  const st = ui.state;
  $("#rules-meta").textContent = st && st.rules.length ? `${st.rules.length}` : "";
  if (!st || !st.rules.length) {
    el("li", { class: "none", text: st && !st.sim.completed
      ? "None yet. Each repair step picks one part in the circular wait and plans it without waiting space"
      : "None. Rules appear here as the repair loop adds them" }, ol);
  } else if (st.rules.length === ui.scn.parts.length && st.rules.every((r) => r.type === "lock")) {
    el("li", { class: "new", text: `All ${st.rules.length} parts get no waiting space: each keeps its station until the next one is free. The plan is now built for the real floor` }, ol);
  } else {
    st.rules.forEach((r, i) => {
      const text = r.type === "lock"
        ? `${r.part} gets no waiting space, it keeps its station until the next one is free`
        : r.text;
      el("li", { class: i === ui.newRule ? "new" : "", text }, ol);
    });
  }
  tried.classList.toggle("show", !!(st && st.tried && st.tried.length));
  tried.innerHTML = "";
  if (st && st.tried && st.tried.length) {
    el("div", { text: "Last step tried" }, tried);
    const picked = st.rules.at(-1);
    for (const t of st.tried) {
      const who = t.rules.map((r) => r.part || r.text).join(", ");
      const out = !t.feasible ? "no plan" : t.completed ? `runs, ${fmt(t.idle)} min idle` : "still stuck";
      const isPick = picked && t.rules.length === 1 && t.rules[0].part === picked.part;
      el("div", { class: isPick ? "pick" : "", text: `${isPick ? "›" : " "} ${who.length > 24 ? "all remaining parts" : who}: ${out}` }, tried);
    }
  }
}

// ---------------------------------------------------------------- editor
async function afterSave(name) {
  ui.scenarios = await api("/api/scenarios");
  if (!name) return selectScenario(ui.scenarios.some((s) => s.name === "main") ? "main" : ui.scenarios[0].name);
  await selectScenario(name);
  await run();
}
$("#btn-new").onclick = () => !ui.busy && Editor.open(null, afterSave);
$("#btn-edit").onclick = () => !ui.busy && ui.scn && Editor.open(ui.scn, afterSave);

// ---------------------------------------------------------------- wiring
$("#btn-run").onclick = run;
$("#btn-step").onclick = repairOne;
$("#btn-all").onclick = repairAll;
document.querySelectorAll(".seg button").forEach((b) => (b.onclick = () => { ui.view = b.dataset.view; renderSeg(); renderGantt(); }));
let rt;
window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(renderGantt, 120); });
init();
