/* Presentation only. Atomheart on the server validates every 5T position. */
(() => {
  "use strict";
  const $ = id => document.getElementById(`morpion-${id}`);
  const storageKey = "chipiron-morpion-5t-v1";
  const namespace = "http://www.w3.org/2000/svg";
  let timeline = [], cursor = 0, mode = "solo", origin = "fresh", data = null;
  let selected = null, busy = false, requestId = 0, controller, playing = false, timer;
  let saved = null, best = 0;
  const storage = (key, value) => {
    try {
      if (value === undefined) return localStorage.getItem(key);
      localStorage.setItem(key, value);
    } catch {
      $("saving").textContent = "Local saving is unavailable. You can still play; keep this page open.";
    }
    return null;
  };
  try {
    const raw = storage(storageKey);
    if (raw && raw.length < 16384) {
      const candidate = JSON.parse(raw);
      if (candidate.schema === 1 && Array.isArray(candidate.moves) && candidate.moves.length <= 256 && Number.isInteger(candidate.cursor) && candidate.cursor >= 0 && candidate.cursor <= candidate.moves.length && ["fresh", "demonstration"].includes(candidate.origin)) saved = candidate;
    }
  } catch { $("saving").textContent = "The previous local save could not be read. Start a new game."; }
  const storedBest = storage(`${storageKey}-best`);
  if (/^\d{1,3}$/.test(storedBest || "")) best = Math.min(256, Number(storedBest));
  const labels = storage(`${storageKey}-labels`);
  if (["focus", "last5", "all"].includes(labels)) $("labels").value = labels;
  $("resume").hidden = !saved;
  const actionKey = action => action.join(",");
  function stop() {
    playing = false;
    clearTimeout(timer);
    $("play").textContent = "Play replay";
  }
  function save() {
    if (mode !== "solo") return;
    saved = {schema: 1, moves: timeline, cursor, origin};
    storage(storageKey, JSON.stringify(saved));
    $("resume").hidden = false;
    if (origin === "fresh" && cursor > best) {
      best = cursor;
      storage(`${storageKey}-best`, String(best));
    }
  }
  async function load(moves, at, nextMode = mode, nextOrigin = origin, persist = false) {
    const id = ++requestId;
    controller?.abort();
    controller = new AbortController();
    busy = true;
    $("error").hidden = true;
    controls();
    try {
      const response = await fetch("/api/morpion/position", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({moves: moves.slice(0, at)}), signal: controller.signal
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "The position could not be checked.");
      if (id !== requestId) return false;
      timeline = moves.slice(); cursor = at; mode = nextMode; origin = nextOrigin; data = result; selected = null;
      if (persist) save();
      draw();
      return true;
    } catch (error) {
      if (id !== requestId || error.name === "AbortError") return false;
      stop();
      $("error").textContent = `${error.message} Your last accepted position is unchanged.`;
      $("error").hidden = false;
      return false;
    } finally {
      if (id === requestId) { busy = false; controls(); }
    }
  }
  function controls() {
    $("board").setAttribute("aria-busy", String(busy));
    const loaded = Boolean(data);
    $("draw").disabled = busy || !loaded || !selected || mode !== "solo" || data.limit_reached;
    $("choice").disabled = busy || mode !== "solo" || !data?.legal_moves.length || data.limit_reached;
    for (const id of ["first", "back", "undo"]) $(id).disabled = busy || cursor === 0;
    for (const id of ["next", "last", "redo"]) $(id).disabled = busy || cursor === timeline.length;
    $("undo").hidden = $("redo").hidden = mode !== "solo";
    $("continue").hidden = mode !== "demo";
    $("play-controls").hidden = mode === "demo";
    $("continue").disabled = busy || !loaded || data?.terminal;
    $("timeline").disabled = busy || !timeline.length;
    $("timeline").max = timeline.length;
    $("timeline").value = cursor;
    $("play").disabled = !timeline.length;
    $("export").disabled = !loaded;
  }
  function svgElement(tag, attributes = {}, text) {
    const element = document.createElementNS(namespace, tag);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    if (text !== undefined) element.textContent = text;
    return element;
  }
  function renderBoard() {
    if (!data) return;
    const hints = mode === "solo" && $("hints").checked && !data.limit_reached;
    const points = [...data.points, ...data.legal_moves.map(move => move.added)];
    const minX = Math.min(...points.map(p => p[0])) - 1, maxX = Math.max(...points.map(p => p[0])) + 1;
    const minY = Math.min(...points.map(p => p[1])) - 1, maxY = Math.max(...points.map(p => p[1])) + 1;
    const gap = 34, width = (maxX - minX) * gap, height = (maxY - minY) * gap;
    const xy = point => [(point[0] - minX) * gap, (maxY - point[1]) * gap];
    const svg = svgElement("svg", {xmlns: namespace, viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": `Morpion 5T: ${cursor} moves, ${data.points.length} dots, ${data.legal_count} legal lines`});
    const defs = svgElement("defs"), pattern = svgElement("pattern", {id: "morpion-paper", width: gap, height: gap, patternUnits: "userSpaceOnUse"});
    pattern.append(svgElement("circle", {cx: 0, cy: 0, r: 1.1, fill: "#d2ded5"})); defs.append(pattern); svg.append(defs);
    svg.append(svgElement("rect", {width, height, fill: "#fffdf7"}), svgElement("rect", {width, height, fill: "url(#morpion-paper)"}));
    const line = (move, className) => {
      const a = xy(move.points[0]), b = xy(move.points[4]);
      return svgElement("line", {x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: className});
    };
    data.lines.forEach((move, index) => svg.append(line(move, index === cursor - 1 ? "morpion-last-line" : "morpion-line")));
    for (const point of data.original) {
      const [cx, cy] = xy(point); svg.append(svgElement("circle", {cx, cy, r: 4.4, class: "morpion-original"}));
    }
    data.lines.forEach((move, index) => {
      const n = index + 1, [cx, cy] = xy(move.added);
      const numbered = $("labels").value === "all" || n === cursor || ($("labels").value === "last5" && n > cursor - 5);
      svg.append(svgElement("circle", {cx, cy, r: numbered ? 10 : 4.4, class: n === cursor ? "morpion-current" : "morpion-added"}));
      if (numbered) svg.append(svgElement("text", {x: cx, y: cy, class: "morpion-number"}, n));
    });
    if (hints) {
      const groups = new Map();
      data.legal_moves.forEach(move => {
        const key = move.added.join(",");
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(move);
      });
      for (const moves of groups.values()) {
        const [cx, cy] = xy(moves[0].added);
        const dot = svgElement("circle", {cx, cy, r: 9, class: "morpion-hint", tabindex: 0, role: "button", "data-hint": "", "aria-label": `Add at (${moves[0].added.join(", ")}); ${moves.length} legal ${moves.length === 1 ? "line" : "lines"}`});
        const choose = () => { if (!busy) { selected = moves[0]; choices(moves); renderBoard(); controls(); $("choice").focus(); } };
        dot.addEventListener("click", choose);
        dot.addEventListener("keydown", event => { if (["Enter", " "].includes(event.key)) { event.preventDefault(); choose(); } });
        svg.append(dot);
      }
    }
    if (selected && mode === "solo") {
      svg.append(line(selected, "morpion-selected-line"));
      const [cx, cy] = xy(selected.added); svg.append(svgElement("circle", {cx, cy, r: 7, class: "morpion-selected-dot"}));
    }
    $("board").replaceChildren(svg);
  }
  function choices(moves = data.legal_moves) {
    $("choice").replaceChildren();
    if (!selected) $("choice").append(new Option("Choose a line…", ""));
    for (const move of moves) $("choice").append(new Option(move.label, actionKey(move.action)));
    $("choice").value = selected ? actionKey(selected.action) : "";
    $("selection").textContent = selected ? `${selected.label}. ${moves.length > 1 ? "Other lines may fit this dot; choose before drawing." : "Ready to draw."}` : "Use this list or select an open dot on the board.";
  }
  function draw() {
    $("count").textContent = cursor;
    $("legal").textContent = data.legal_count;
    $("best").textContent = best;
    $("mode").textContent = mode === "demo" ? "RECONSTRUCTED DEMONSTRATION" : origin === "demonstration" ? "YOUR CONTINUATION · FROM THE DEMONSTRATION" : "YOUR GAME · NO AI";
    $("status").textContent = data.limit_reached ? "Web demo limit reached" : data.terminal ? "No legal lines left" : mode === "demo" ? "Explore the sequence" : "Choose your next line";
    $("message").textContent = mode === "demo" ? (data.terminal ? "Replay the sequence. Go back to an earlier position to try another continuation." : "Use the replay controls, or try your own continuation.") : data.terminal ? "Undo to try another route, or start a fresh game." : data.limit_reached ? "This service limit does not mean the position is terminal." : "Select an open dot, choose a line, then draw it.";
    $("position-label").textContent = `Position ${cursor} of ${timeline.length} · ${data.points.length} dots`;
    choices(); renderBoard(); controls();
  }
  async function seek(at) {
    stop();
    if (busy) return;
    await load(timeline, Math.max(0, Math.min(timeline.length, at)), mode, origin, mode === "solo");
  }
  $("choice").addEventListener("change", () => {
    selected = data.legal_moves.find(move => actionKey(move.action) === $("choice").value) || null;
    $("selection").textContent = selected ? `${selected.label}. The dashed line previews your choice.` : "Choose a legal line.";
    renderBoard(); controls();
  });
  $("draw").addEventListener("click", async () => {
    if (busy || !selected || mode !== "solo") return;
    stop();
    const next = [...timeline.slice(0, cursor), selected.action];
    await load(next, next.length, "solo", origin, true);
  });
  $("new").addEventListener("click", () => { stop(); load([], 0, "solo", "fresh", true); });
  $("resume").addEventListener("click", () => { if (saved) { stop(); load(saved.moves, saved.cursor, "solo", saved.origin); } });
  $("continue").addEventListener("click", () => { stop(); load(timeline.slice(0, cursor), cursor, "solo", "demonstration", true); });
  $("example").addEventListener("click", async () => {
    stop();
    const id = ++requestId;
    controller?.abort();
    controller = new AbortController();
    busy = true; controls();
    try {
      const response = await fetch("/static/morpion-example.json", {cache: "no-store", signal: controller.signal});
      if (!response.ok) throw Error("The demonstration is unavailable.");
      const example = await response.json();
      if (id !== requestId) return;
      await load(example.moves, example.moves.length, "demo", "demonstration");
    } catch (error) {
      if (id !== requestId || error.name === "AbortError") return;
      busy = false; controls();
      $("error").textContent = error.message; $("error").hidden = false;
    }
  });
  for (const [id, delta] of [["back", -1], ["undo", -1], ["next", 1], ["redo", 1]]) $(id).addEventListener("click", () => seek(cursor + delta));
  $("first").addEventListener("click", () => seek(0));
  $("last").addEventListener("click", () => seek(timeline.length));
  $("timeline").addEventListener("change", () => seek(Number($("timeline").value)));
  $("play").addEventListener("click", async () => {
    if (playing) { stop(); return; }
    if (busy || !timeline.length) return;
    playing = true; $("play").textContent = "Pause replay";
    const advance = async () => {
      if (!playing) return;
      if (!await load(timeline, cursor === timeline.length ? 0 : cursor + 1)) { stop(); return; }
      if (cursor === timeline.length) { stop(); return; }
      if (playing) timer = setTimeout(advance, 700);
    };
    await advance();
  });
  $("labels").addEventListener("change", () => { storage(`${storageKey}-labels`, $("labels").value); renderBoard(); });
  $("hints").addEventListener("change", renderBoard);
  $("zoom").addEventListener("input", () => { $("board").style.width = `${$("zoom").value}%`; });
  $("fit").addEventListener("click", () => { $("zoom").value = 100; $("board").style.width = "100%"; });
  $("export").addEventListener("click", () => {
    const svg = $("board").querySelector("svg")?.cloneNode(true);
    if (!svg) return;
    svg.querySelectorAll("[data-hint],.morpion-selected-line,.morpion-selected-dot").forEach(element => element.remove());
    const style = svgElement("style", {}, ".morpion-line{stroke:#587f75;stroke-width:1.6}.morpion-last-line{stroke:#b8491f;stroke-width:3}.morpion-original{fill:#173730;stroke:#fffdf7;stroke-width:1.5}.morpion-added{fill:#fffdf7;stroke:#007b68;stroke-width:2.5}.morpion-current{fill:#ffc299;stroke:#a63d12;stroke-width:2}.morpion-number{fill:#173730;font:bold 11px sans-serif;text-anchor:middle;dominant-baseline:central}");
    svg.prepend(style, svgElement("title", {}, `Morpion 5T · ${cursor} moves · ${origin === "demonstration" ? "reconstructed demonstration or human continuation; research provenance unverified" : "local human game"}`));
    const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], {type: "image/svg+xml"}));
    const link = document.createElement("a"); link.href = url; link.download = `morpion-5t-${cursor}-moves.svg`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  window.addEventListener("pagehide", () => { stop(); controller?.abort(); });
  load([], 0, "solo", "fresh");
})();
