// Product editor: stations, parts, routes and minutes typed in by hand.
(function () {
  const $ = (s) => document.querySelector(s);
  const dlg = $("#editor");
  let draft = null;       // { title, assembly, machines: [], parts: [{ id, steps: [{ m, t }] }] }
  let editing = null;     // scenario name being edited, or null for a new product
  let onSaved = () => {};

  const PHONE = {
    title: "Phone",
    assembly: 12,
    machines: ["CNC", "SMT line", "Coating", "Test bench"],
    parts: [
      ["Frame", [["CNC", 9], ["Coating", 5], ["Test bench", 2]]],
      ["Back cover", [["CNC", 6], ["Coating", 4]]],
      ["Mainboard", [["SMT line", 7], ["Test bench", 4]]],
      ["Sub-board", [["SMT line", 4], ["Test bench", 3]]],
      ["Camera module", [["SMT line", 3], ["Test bench", 3]]],
      ["Display", [["Test bench", 4], ["Coating", 2]]],
      ["Side buttons", [["CNC", 3], ["Coating", 2]]],
      ["Antenna flex", [["SMT line", 2], ["CNC", 2]]],
      ["Speaker", [["Test bench", 2], ["SMT line", 2]]],
    ].map(([id, steps]) => ({ id, steps: steps.map(([m, t]) => ({ m, t })) })),
  };

  const clone = (x) => JSON.parse(JSON.stringify(x));

  function fromScenario(scn) {
    return {
      title: scn.title,
      assembly: scn.assembly.time,
      machines: [...scn.machines],
      parts: scn.parts.map((p) => ({
        id: p.id,
        steps: p.steps.map((s) => { const [m, t] = Object.entries(s)[0]; return { m, t }; }),
      })),
    };
  }

  function blank() {
    return {
      title: "",
      assembly: 10,
      machines: ["Station 1", "Station 2", "Station 3"],
      parts: [{ id: "Part 1", steps: [{ m: "Station 1", t: 5 }] }],
    };
  }

  let builtin = false;

  function open(scn, done) {
    onSaved = done;
    editing = scn ? scn.name : null;
    builtin = !!(scn && !scn.custom);
    draft = scn ? fromScenario(scn) : blank();
    $("#ed-title").textContent = scn ? `Edit ${scn.title}` : "New product";
    $("#ed-note").textContent = !scn
      ? "Name the stations, then give each part its route and minutes per step"
      : builtin
        ? "Built-in example. Saving replaces it here, and you can reset it to the original at any time"
        : "Saving updates this product";
    const del = $("#ed-delete");
    del.hidden = !scn || (builtin && !scn.edited);
    del.textContent = builtin ? "Reset to original" : "Delete product";
    $("#ed-copy").hidden = !scn;
    $("#ed-save").textContent = scn ? "Save changes and run" : "Save and run";
    $("#ed-sample").hidden = !!scn;
    setError("");
    render();
    dlg.showModal();
    $("#ed-name").focus();
  }

  function setError(msg) { $("#ed-error").textContent = msg; }

  // ------------------------------------------------------------ render
  function render() {
    $("#ed-name").value = draft.title;
    $("#ed-asm").value = draft.assembly;
    renderStations();
    renderParts();
  }

  function renderStations() {
    const box = $("#ed-stations");
    box.innerHTML = "";
    draft.machines.forEach((m) => {
      const chip = document.createElement("span");
      chip.className = "chip";
      const used = draft.parts.reduce((n, p) => n + p.steps.filter((s) => s.m === m).length, 0);
      chip.innerHTML = `<span></span><span class="meta"></span><button type="button" class="icon-btn" aria-label="Remove station">
        <svg viewBox="0 0 24 24" class="ico"><path d="M18 6 6 18M6 6l12 12"/></svg></button>`;
      chip.children[0].textContent = m;
      chip.children[1].textContent = used ? `${used} step${used > 1 ? "s" : ""}` : "unused";
      chip.querySelector("button").onclick = () => removeStation(m);
      box.appendChild(chip);
    });
  }

  function removeStation(m) {
    if (draft.machines.length === 1) return setError("Keep at least one station");
    const used = draft.parts.some((p) => p.steps.some((s) => s.m === m));
    if (used && !confirm(`Steps that use ${m} will move to ${draft.machines.find((x) => x !== m)}. Remove ${m}?`)) return;
    draft.machines = draft.machines.filter((x) => x !== m);
    draft.parts.forEach((p) => p.steps.forEach((s) => { if (s.m === m) s.m = draft.machines[0]; }));
    setError("");
    renderStations(); renderParts();
  }

  function addStation() {
    const input = $("#ed-station-input");
    const name = input.value.trim();
    if (!name) return input.focus();
    if (draft.machines.includes(name)) return setError(`There is already a station called ${name}`);
    if (draft.machines.length >= 8) return setError("At most 8 stations");
    draft.machines.push(name);
    input.value = "";
    setError("");
    renderStations(); renderParts();
    input.focus();
  }

  function stationSelect(value, onChange) {
    const sel = document.createElement("select");
    sel.setAttribute("aria-label", "Station");
    for (const m of draft.machines) {
      const o = document.createElement("option");
      o.value = o.textContent = m;
      if (m === value) o.selected = true;
      sel.appendChild(o);
    }
    sel.onchange = () => { onChange(sel.value); renderStations(); };
    return sel;
  }

  function renderParts() {
    const box = $("#ed-parts");
    box.innerHTML = "";
    $("#ed-count").textContent = `${draft.parts.length} part${draft.parts.length === 1 ? "" : "s"}`;
    draft.parts.forEach((p, pi) => {
      const row = document.createElement("div");
      row.className = "ed-part";

      const name = document.createElement("input");
      name.type = "text"; name.maxLength = 40; name.value = p.id;
      name.placeholder = `Part ${pi + 1}`; name.className = "ed-pname";
      name.setAttribute("aria-label", "Part name");
      name.oninput = () => { p.id = name.value; };
      row.appendChild(name);

      const route = document.createElement("div");
      route.className = "ed-route";
      p.steps.forEach((s, si) => {
        if (si > 0) {
          const arrow = document.createElement("span");
          arrow.className = "arrow"; arrow.textContent = "→";
          route.appendChild(arrow);
        }
        const step = document.createElement("span");
        step.className = "ed-step";
        step.appendChild(stationSelect(s.m, (v) => { s.m = v; }));
        const t = document.createElement("input");
        t.type = "number"; t.min = 1; t.max = 999; t.step = 1; t.value = s.t;
        t.setAttribute("aria-label", "Minutes");
        t.oninput = () => { s.t = t.value; };
        step.appendChild(t);
        const unit = document.createElement("span");
        unit.className = "unit"; unit.textContent = "min";
        step.appendChild(unit);
        if (p.steps.length > 1) {
          const x = iconButton("M18 6 6 18M6 6l12 12", "Remove step");
          x.onclick = () => { p.steps.splice(si, 1); renderParts(); renderStations(); };
          step.appendChild(x);
        }
        route.appendChild(step);
      });
      if (p.steps.length < 8) {
        const add = iconButton("M12 5v14M5 12h14", "Add step");
        add.classList.add("add-step");
        add.onclick = () => {
          const last = p.steps.at(-1);
          const next = draft.machines[(draft.machines.indexOf(last.m) + 1) % draft.machines.length];
          p.steps.push({ m: next, t: 5 });
          renderParts(); renderStations();
          const inputs = box.children[pi].querySelectorAll("select");
          inputs[inputs.length - 1].focus();
        };
        route.appendChild(add);
      }
      row.appendChild(route);

      const del = iconButton("M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14", "Remove part");
      del.classList.add("del-part");
      del.onclick = () => {
        if (draft.parts.length === 1) return setError("Keep at least one part");
        draft.parts.splice(pi, 1); renderParts(); renderStations();
      };
      row.appendChild(del);
      box.appendChild(row);
    });
  }

  function iconButton(d, label) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "icon-btn"; b.setAttribute("aria-label", label); b.title = label;
    b.innerHTML = `<svg viewBox="0 0 24 24" class="ico"><path d="${d}"/></svg>`;
    return b;
  }

  function addPart() {
    if (draft.parts.length >= 30) return setError("At most 30 parts");
    draft.parts.push({ id: `Part ${draft.parts.length + 1}`, steps: [{ m: draft.machines[0], t: 5 }] });
    renderParts(); renderStations();
    const names = $("#ed-parts").querySelectorAll(".ed-pname");
    names[names.length - 1].select();
  }

  // ------------------------------------------------------------ save
  function payload() {
    return {
      title: draft.title.trim(),
      machines: draft.machines,
      parts: draft.parts.map((p) => ({ id: p.id.trim(), steps: p.steps.map((s) => ({ [s.m]: Number(s.t) })) })),
      assembly: { time: Number(draft.assembly || 0) },
    };
  }

  async function save(e, asCopy = false) {
    if (e) e.preventDefault();
    draft.title = $("#ed-name").value;
    draft.assembly = $("#ed-asm").value;
    const btns = [$("#ed-save"), $("#ed-copy")];
    btns.forEach((b) => (b.disabled = true));
    setError("");
    try {
      const inPlace = editing && !asCopy;
      const res = await fetch(inPlace ? `/api/scenarios/${editing}` : "/api/scenarios", {
        method: inPlace ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload()),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Could not save this product");
      dlg.close();
      onSaved(body.name);
    } catch (err) {
      setError(err.message);
    } finally {
      btns.forEach((b) => (b.disabled = false));
    }
  }

  async function remove() {
    if (!editing) return;
    const ask = builtin
      ? `Reset ${draft.title} to the original example? Your changes to it are removed.`
      : `Delete ${draft.title}? This removes its saved file.`;
    if (!confirm(ask)) return;
    const res = await fetch(`/api/scenarios/${editing}`, { method: "DELETE" });
    if (!res.ok) return setError("Could not remove it. Check the server log");
    dlg.close();
    onSaved(builtin ? editing : null);
  }

  $("#ed-form").addEventListener("submit", save);
  $("#ed-name").oninput = (e) => { draft.title = e.target.value; };
  $("#ed-asm").oninput = (e) => { draft.assembly = e.target.value; };
  $("#ed-station-add").onclick = addStation;
  $("#ed-station-input").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addStation(); } });
  $("#ed-add-part").onclick = addPart;
  $("#ed-sample").onclick = () => { draft = clone(PHONE); setError(""); render(); };
  $("#ed-delete").onclick = remove;
  $("#ed-copy").onclick = () => save(null, true);
  dlg.querySelectorAll("[data-close]").forEach((b) => (b.onclick = () => dlg.close()));

  window.Editor = { open };
})();
