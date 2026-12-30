/* Presentation only. Atomheart on the server validates every 5T / 5D position. */
(() => {
  "use strict";
  const $ = id => document.getElementById(`morpion-${id}`);
  const storageKey = variant => `chipiron-morpion-${variant.toLowerCase()}-v1`;
  const labelsKey = "chipiron-morpion-5t-v1-labels";
  const namespace = "http://www.w3.org/2000/svg";
  // Presentation examples supplied with the board-choice prototype. Every prefix
  // and continuation is validated by Atomheart before it is displayed.
  const crowdedPositions = {
    "5T": {"dot":[0,0],"moves":[[1,1,0,0],[0,-5,1,4],[1,-5,-3,0],[0,0,1,0],[0,-5,-2,4],[2,-2,-3,2],[0,0,-2,0],[0,-3,-5,0],[1,1,-5,4],[3,-5,-1,2],[2,-5,0,2],[1,-2,-5,4],[2,0,-5,2],[2,-3,-5,2],[1,-2,0,0],[3,-3,1,2],[0,-2,-3,2],[3,-3,2,2],[1,-1,-5,1],[3,-5,0,1],[3,-4,1,1],[0,-3,-1,0],[1,4,-3,0],[3,0,4,2],[2,-6,-4,0],[1,-3,-5,1],[0,-3,-4,3],[2,-1,-5,4],[3,-5,1,1],[2,-4,0,3],[1,-1,-1,3],[2,-2,-5,4],[0,-3,2,3],[1,-3,-1,4],[2,-2,0,4],[2,-3,0,3],[0,1,-1,4],[3,0,2,2],[1,2,-4,0],[2,1,-5,2],[1,-4,-3,0],[1,2,0,3],[0,-1,3,4],[3,-3,4,0],[0,-4,4,0],[3,0,3,3],[0,-6,-3,0],[1,3,-4,0],[2,-7,-4,0],[2,-5,-4,0],[0,-7,-4,3],[2,-1,0,4],[0,0,4,4],[3,1,0,4],[0,1,-4,3]]},
    "5D": {"dot":[0,0],"moves":[[1,-2,0,0],[1,1,-5,4],[2,0,-5,2],[0,-5,-2,4],[1,1,0,0],[2,-2,-3,2],[0,-2,-5,4],[0,0,-2,0],[0,-5,1,4],[2,-5,0,2],[3,-3,1,2],[3,-2,1,1],[1,-5,-3,0],[3,-5,-1,2],[3,0,4,2],[1,-1,-3,0],[0,0,1,0],[2,-1,-3,3],[1,2,-3,2],[1,-2,-5,4],[0,0,-1,3],[3,-2,-1,2],[2,0,-3,3],[3,0,2,0],[0,-3,2,2],[3,-3,4,0],[0,-4,4,0],[1,3,-3,0],[3,-1,4,1],[0,-5,-3,1],[0,0,-3,4],[2,-5,-3,2],[0,-5,-1,1],[3,-5,1,1],[2,-1,-5,1],[2,-2,-1,4],[2,-3,0,0],[1,-3,0,3],[1,4,-4,0],[2,-4,0,3],[1,-4,-4,0],[0,-1,3,4]]}
  };
  const practicePositions = {
    "3": {"moves":[[0,-5,-2,4],[1,-2,-5,4],[1,1,0,0],[0,0,1,0],[2,0,-5,2],[2,-5,0,2],[2,-3,-2,2]],"dot":[0,-1]},
    "4": {"moves":[[0,-6,1,0],[2,-5,0,2],[0,-6,-2,0],[3,-6,1,2],[1,-2,0,0],[0,0,-2,0],[3,-5,-1,2],[3,-3,1,2],[2,-3,-3,3],[1,-2,-5,4],[2,-6,-2,2],[0,0,1,0],[2,-3,-2,2],[0,-5,-1,2]],"dot":[-3,0]},
    "6": {"moves":[[0,0,1,0],[0,1,-2,4],[1,1,0,0],[0,-5,1,4],[0,-3,4,0],[3,-3,4,2],[1,-5,-3,0],[0,-5,-2,4],[1,-2,-5,4],[1,-2,0,0],[3,0,4,2],[2,-5,-3,2],[2,-2,-3,2],[3,1,2,2],[2,-3,-2,2],[2,0,-5,2],[1,-1,-2,1],[2,-5,0,2],[1,-3,-2,2],[3,-4,1,4],[2,0,-3,2],[2,-2,-2,2],[1,0,-3,1],[3,-2,0,4]],"dot":[2,0]},
    "7": {"moves":[[0,-3,-5,0],[2,-5,0,2],[1,-5,-2,4],[0,0,-2,0],[0,-5,-2,4],[2,0,-5,2],[1,-2,-5,4],[3,0,4,2],[0,-5,1,4],[1,-2,0,0],[0,-3,4,0],[0,0,1,0],[1,1,-6,0],[3,-5,2,2],[1,-3,0,3],[3,-3,1,2],[3,-3,-2,2],[2,-3,-2,2],[1,-1,-3,0],[0,-2,-3,2],[2,-2,-5,4],[2,-2,-2,2],[1,2,-2,2],[0,-5,0,1],[3,-2,1,2],[3,-5,1,2]],"dot":[1,-1]},
    "8": {"moves":[[0,0,-2,0],[0,-3,4,0],[3,0,4,2],[0,-5,-2,4],[1,-2,1,4],[0,0,1,0],[1,1,0,0],[1,-5,-3,0],[0,-5,1,4],[3,-5,-1,2],[2,-5,0,2],[2,-2,-3,2],[3,-3,2,2],[3,-3,4,2],[0,-2,2,2],[1,-1,0,3],[3,-2,4,4],[1,0,-2,2],[2,-5,-1,1],[3,-2,5,2],[2,-3,-3,2],[2,-3,0,0],[1,-3,-2,1]],"dot":[-2,0]},

    row: {moves: [[0,-5,-2,4]], dot: [0,-2]},
    diagonal: {moves: [[2,-5,0,2],[2,0,-5,2],[1,-2,-5,4],[0,0,1,0],[2,-3,-2,2]], dot: [0,-1]},
    cross: {moves: [[1,-2,-5,4],[0,0,1,0],[2,-5,0,2],[0,-5,-2,4],[2,-3,-2,2],[1,1,0,0]], dot: [0,-1]},
    five: {moves: [[0,-5,-2,4],[1,-2,-5,4],[2,0,-5,2],[0,0,1,0],[2,-3,-2,2],[3,-2,1,2],[2,-2,-3,3]], dot: [1,-1]}
  };
  let timeline = [], cursor = 0, mode = "solo", origin = "fresh", data = null;
  let busy = false, requestId = 0, controller, playing = false, timer;
  let choiceMoves = [], previewChoice = -1, paintChoices = null, practice = null;
  let saved = null, best = 0, variant = "5T";
  const storage = (key, value) => {
    try {
      if (value === undefined) return localStorage.getItem(key);
      localStorage.setItem(key, value);
    } catch {
      $("saving").textContent = "Local saving is unavailable. You can still play; keep this page open.";
    }
    return null;
  };
  function readSave(which) {
    try {
      const raw = storage(storageKey(which));
      if (raw && raw.length < 16384) {
        const candidate = JSON.parse(raw);
        if (candidate.schema === 1 && (!candidate.variant ? which === "5T" : candidate.variant === which) && Array.isArray(candidate.moves) && candidate.moves.length <= 256 && Number.isInteger(candidate.cursor) && candidate.cursor >= 0 && candidate.cursor <= candidate.moves.length && ["fresh", "demonstration"].includes(candidate.origin)) return candidate;
      }
    } catch { $("saving").textContent = "The previous local save could not be read. Start a new game."; }
    return null;
  }
  function restorePreferences() {
    saved = readSave(variant);
    const storedBest = storage(`${storageKey(variant)}-best`);
    best = /^\d{1,3}$/.test(storedBest || "") ? Math.min(256, Number(storedBest)) : 0;
    $("resume").hidden = !saved;
  }
  const lastVariant = storage("chipiron-morpion-variant");
  if (["5T", "5D"].includes(lastVariant)) variant = lastVariant;
  restorePreferences();
  const labels = storage(labelsKey);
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
    saved = {schema: 1, variant, moves: timeline, cursor, origin};
    storage(storageKey(variant), JSON.stringify(saved));
    $("resume").hidden = false;
    if (origin === "fresh" && cursor > best) {
      best = cursor;
      storage(`${storageKey(variant)}-best`, String(best));
    }
  }
  async function load(moves, at, nextMode = mode, nextOrigin = origin, persist = false, nextVariant = variant, nextPractice = practice) {
    const id = ++requestId;
    controller?.abort();
    controller = new AbortController();
    busy = true;
    $("variant").value = nextVariant;
    $("error").hidden = true;
    controls();
    try {
      const response = await fetch("/api/morpion/position", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({moves: moves.slice(0, at), variant: nextVariant}), signal: controller.signal
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "The position could not be checked.");
      if (id !== requestId) return false;
      if (result.variant !== nextVariant) throw Error("The returned rules do not match the selected variant.");
      if (variant !== nextVariant) { variant = nextVariant; restorePreferences(); }
      storage("chipiron-morpion-variant", variant);
      timeline = moves.slice(); cursor = at; mode = nextMode; origin = nextOrigin; data = result;
      practice = mode === "practice" ? nextPractice : null;
      choiceMoves = []; previewChoice = -1;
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
    if (!busy) $("variant").value = variant;
    const loaded = Boolean(data);
    $("cancel-choice").hidden = !choiceMoves.length;
    $("cancel-choice").disabled = busy;
    for (const id of ["first", "back", "undo"]) $(id).disabled = busy || cursor === 0;
    for (const id of ["next", "last", "redo"]) $(id).disabled = busy || cursor === timeline.length;
    $("undo").hidden = $("redo").hidden = mode === "demo";
    $("continue").hidden = mode !== "demo";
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
    paintChoices = null;
    const hints = mode !== "demo" && $("hints").checked && !data.limit_reached && !choiceMoves.length;
    const points = [...data.points, ...data.legal_moves.map(move => move.added)];
    const padding = choiceMoves.length ? 2.5 : 1;
    const minX = Math.min(...points.map(p => p[0])) - padding, maxX = Math.max(...points.map(p => p[0])) + padding;
    const minY = Math.min(...points.map(p => p[1])) - padding, maxY = Math.max(...points.map(p => p[1])) + padding;
    const gap = 34, width = (maxX - minX) * gap, height = (maxY - minY) * gap;
    const xy = point => [(point[0] - minX) * gap, (maxY - point[1]) * gap];
    const svg = svgElement("svg", {xmlns: namespace, viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": `Morpion ${variant}: ${cursor} move${cursor === 1 ? "" : "s"}, ${data.points.length} dots, ${data.legal_count} legal lines`});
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
        const [cx, cy] = xy(moves[0].added), multiple = moves.length > 1;
        const dot = svgElement("g", {class: "morpion-hint", tabindex: 0, role: "button", "data-hint": "", "data-point": moves[0].added.join(","), "aria-label": `Add at (${moves[0].added.join(", ")}); ${moves.length} legal ${multiple ? "lines" : "line"}`});
        dot.append(svgElement("circle", {cx, cy, r: 9, class: "morpion-open-single"}));
        if (multiple) {
          // The raised count belongs to the spot. Only played dots carry centered numerals.
          dot.append(svgElement("text", {
            x: cx + 9, y: cy - 9, class: "morpion-open-count", "aria-hidden": "true"
          }, moves.length));
        }
        dot.append(svgElement("circle", {cx, cy, r: 17, fill: "transparent"}));
        activate(dot, () => playAt(moves));
        svg.append(dot);
      }
    }
    $("board").replaceChildren(svg);
    if (choiceMoves.length) renderChoices(svg, xy, gap, width, height);
  }
  function activate(element, callback) {
    element.addEventListener("click", () => { if (!busy) callback(); });
    element.addEventListener("keydown", event => {
      if (["Enter", " "].includes(event.key)) {
        event.preventDefault();
        if (!event.repeat && !busy) callback();
      }
    });
  }
  const useGrid = () => choiceMoves.length > 8;
  function choiceInstructions() {
    const n = choiceMoves.length;
    $("selection").textContent = mode === "demo" ? "Replay the sequence, or play from this position."
      : data.terminal || data.limit_reached ? $("status").textContent
      : useGrid() ? `${n} lines fit. Each row is a direction. Tap a letter to play. Escape cancels.`
      : n ? `${n} lines fit. Tap a letter to play. Escape cancels.`
      : !$("hints").checked ? "Turn on possible dots to play."
      : "Tap a green spot to play. A raised number means you can choose a line.";
  }
  function playAt(moves) {
    if (busy || mode === "demo" || data.limit_reached || !moves.length) return;
    if (moves.length === 1) return playMove(moves[0]);
    choiceMoves = moves;
    previewChoice = -1;
    renderBoard(); choiceInstructions(); controls();
    // Focus the group without suggesting that A is already selected.
    $("viewport").focus({preventScroll: true});
  }
  function cancelChoice() {
    if (busy) return;
    const point = choiceMoves[0]?.added.join(",");
    choiceMoves = []; previewChoice = -1;
    renderBoard(); choiceInstructions(); controls();
    if (point) $("board").querySelector(`[data-point="${point}"]`)?.focus({preventScroll: true});
  }
  async function playMove(move) {
    if (busy || !move || mode === "demo" || data.limit_reached || !data.legal_moves.includes(move)) return;
    stop();
    const next = [...timeline.slice(0, cursor), move.action];
    if (await load(next, next.length, mode, origin, mode === "solo")) $("viewport").focus({preventScroll: true});
  }
  function renderChoices(svg, xy, gap, width, height) {
    const dense = choiceMoves.length > 2;
    const palette = ["#007765", "#844799", "#305e92", "#97451f"];
    const lineColor = index => palette[dense ? choiceMoves[index].action[0] : index];
    const layer = svgElement("g", {class: "morpion-choice-layer"});
    const veil = svgElement("rect", {width, height, fill: "#fffdf7", opacity: ".74"});
    veil.addEventListener("click", cancelChoice); layer.append(veil);
    const guides = svgElement("g", {"pointer-events": "none"}), highlight = svgElement("g", {"pointer-events": "none", class: "morpion-choice-preview"}), handles = svgElement("g");
    layer.append(guides, highlight);
    const grid = useGrid();
    if (grid) {
      // The four directions each have five possible positions for the new dot.
      // Keep every legal action one tap away, without covering the position.
      const options = svgElement("svg", {
        class: "morpion-choice-grid", viewBox: "0 0 270 216", role: "group",
        "aria-label": "Choose a line. Each row is one direction."
      });
      options.append(handles);
      $("board").append(options);
    } else {
      layer.append(handles);
    }
    const radius = grid ? 25 : Math.max(14, (dense ? 25 : 22) * width / Math.max(240, svg.getBoundingClientRect().width));
    const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
    const allPoints = [...new Map(choiceMoves.flatMap(move => move.points).map(p => [p.join(","), p])).values()];
    const placed = [];
    const path = (points, color, stroke, attrs = {}) => svgElement("path", {d: `M${points.map(p => p.join(",")).join(" L")}`, fill: "none", stroke: color, "stroke-width": stroke, "stroke-linecap": "round", "stroke-linejoin": "round", ...attrs});
    choiceMoves.forEach((move, index) => {
      const color = lineColor(index), sameDirection = choiceMoves.filter(other => other.action[0] === move.action[0]);
      const a = xy(move.points[0]), b = xy(move.points[4]), added = xy(move.added), length = dist(a, b);
      const ux = (b[0] - a[0]) / length, uy = (b[1] - a[1]) / length;
      const offset = (point, along, across) => [point[0] + along * ux - across * uy, point[1] + along * uy + across * ux];
      function placeHandle() {
        if (grid) {
          const [direction, , , missing] = move.action;
          return [27 + 54 * (4 - missing), 27 + 54 * direction];
        }
        const pair = sameDirection.length === 2, sliding = sameDirection.length > 2, order = sameDirection.indexOf(move), side = order === 0 ? -1 : 1;
        const anchor = sliding ? a : pair ? (order ? b : a) : dist(added, a) > dist(added, b) ? a : b;
        const lift = pair ? gap * .45 * side : 0;
        const offsets = pair ? [[.85,.65],[.8,1.5],[0,2],[1.5,.65],[.8,-1.3],[-.65,1.8]].map(([x,y]) => [x * side,y * side]) : sliding ? [[0,2.1],[0,-2.1],[0,3.3],[0,-3.3],[.8,2.4],[-.8,-2.4]] : [[1.1,0],[.8,1.1],[.8,-1.1],[0,1.8],[0,-1.8],[1.8,0]].map(([x,y]) => [x * (anchor === a ? -1 : 1), y]);
        const candidates = offsets.map(([along, across]) => offset(anchor, along * gap, across * gap));
        // Keep several parallel choices in one ordered row or column when
        // space permits. Each leader still points to its actual first dot.
        if (sliding && (ux === 0 || uy === 0)) {
          const axis = uy === 0 ? 0 : 1;
          const span = axis === 0 ? width : height;
          const step = radius * 2.22;
          const extent = (sameDirection.length - 1) * step / 2;
          const margin = extent + radius + 5;
          if (2 * margin <= span) {
            const starts = sameDirection.map(other => xy(other.points[0])[axis]);
            const middle = Math.max(margin, Math.min(span - margin, (starts[0] + starts.at(-1)) / 2));
            const slot = middle + Math.sign(starts.at(-1) - starts[0]) * (order * step - extent);
            const across = Math.max(gap * 1.8, radius * 2.5);
            const options = [-1, 1].map(side => {
              const point = offset(anchor, 0, across * side);
              point[axis] = slot;
              return point;
            });
            candidates.unshift(...options);
          }
        }
        // A perimeter fallback keeps dense mobile choices apart. Leader lines still
        // point to the exact origin; layout never alters the legal move geometry.
        const preferredCount = candidates.length, inset = radius + 6;
        for (let x = inset; x <= width - inset; x += radius * 2.2) candidates.push([x, inset], [x, height - inset]);
        for (let y = inset; y <= height - inset; y += radius * 2.2) candidates.push([inset, y], [width - inset, y]);
        let at, bestScore = -Infinity;
        candidates.forEach((raw, preference) => {
          const candidate = raw.map((v, axis) => Math.max(radius + 4, Math.min(v, (axis ? height : width) - radius - 4)));
          const clearance = Math.min(...placed.map(p => dist(candidate, p)));
          const dotClearance = Math.min(...allPoints.map(p => dist(candidate, xy(p))));
          const preferenceCost = preference < preferredCount ? preference * 2 : 25 + dist(candidate, anchor) / gap;
          const score = -preferenceCost - Math.max(0, radius * 2.15 - clearance) * 100 - Math.max(0, radius + 8 - dotClearance) * 4;
          if (score > bestScore) { at = candidate; bestScore = score; }
        });
        placed.push(at);
        const rail = svgElement("g", {"data-choice-rail": index});
        const first = offset(a, 0, lift), last = offset(b, 0, lift);
        if (pair) {
          rail.append(path([first, last], "#fffdf7", 7), path([first, last], color, 3));
          move.points.forEach((point, i) => rail.append(path([offset(xy(point), 0, lift), offset(xy(point), 0, lift * (i === 0 || i === 4 ? .35 : .7))], color, 2)));
        } else if (!sliding) rail.append(path([a, b], color, 3, {"stroke-dasharray": "5 5"}));
        rail.append(path([offset(anchor, 0, lift), at], color, 2, sliding ? {"stroke-dasharray": "3 4"} : {}));
        guides.append(rail);
        return at;
      }
      const at = placeHandle();
      const letter = String.fromCharCode(65 + index);
      const handle = svgElement("g", {class: "morpion-line-choice", tabindex: 0, role: "button", "data-line-choice": index, "aria-label": `Line ${letter}, ${move.label}, from (${move.points[0].join(", ")}) to (${move.points[4].join(", ")}). Play this line.`});
      handle.append(svgElement("circle", {cx: at[0], cy: at[1], r: radius, fill: color, stroke: "#fffdf7", "stroke-width": 3}));
      if (dense) {
        // A small diagram shows the exact direction and location of the new dot
        // before a touch. This also distinguishes sliding lines without hover.
        const diagram = svgElement("g", {"pointer-events": "none", "aria-hidden": "true"});
        const mark = k => offset(at, (k - 2) * radius * .275, radius * .33);
        diagram.append(path([mark(0), mark(4)], "#ffffff", radius * .05));
        move.points.forEach((point, k) => {
          const [x,y] = mark(k), fresh = k === move.action[3];
          diagram.append(svgElement("circle", {
            cx: x, cy: y, r: radius * (fresh ? .137 : .075),
            fill: fresh ? "#ff8c43" : "#ffffff", stroke: "white", "stroke-width": fresh ? radius * .05 : 0
          }));
        });
        handle.append(diagram);
      }
      const [tx, ty] = offset(at, 0, dense ? -radius * .31 : 0);
      handle.append(svgElement("text", {x: tx, y: ty, class: "morpion-choice-letter", "font-size": radius * (dense ? .64 : 1)}, letter));
      activate(handle, () => playMove(move));
      const peek = () => { if (!busy) { previewChoice = index; paintChoices?.(); } };
      handle.addEventListener("pointerenter", event => { if (event.pointerType !== "touch") peek(); });
      handle.addEventListener("focus", peek);
      handle.addEventListener("pointerdown", peek);
      handle.addEventListener("pointerleave", () => { previewChoice = -1; paintChoices?.(); });
      handle.addEventListener("blur", () => { previewChoice = -1; paintChoices?.(); });
      handles.append(handle);
    });
    const [cx, cy] = xy(choiceMoves[0].added);
    if (grid) {
      // Fit all eight rays plus a margin, independently of the rest of the board.
      svg.dataset.fullView = svg.getAttribute("viewBox");
      svg.setAttribute("viewBox", `${cx - gap * 5} ${cy - gap * 5} ${gap * 10} ${gap * 10}`);
    }
    // The orange marker is a landmark, never a second submit button.
    const marker = svgElement("g", {"aria-hidden": "true"});
    marker.append(svgElement("circle", {cx, cy, r: 11, fill: "#ffe2c6"}),
      svgElement("circle", {cx, cy, r: 7, fill: "#ff682d", stroke: "#fffdf7", "stroke-width": 1.5}));
    layer.append(marker); svg.append(layer);
    paintChoices = () => {
      const active = previewChoice;
      highlight.replaceChildren();
      guides.querySelectorAll("[data-choice-rail]").forEach(rail => rail.setAttribute("opacity", active < 0 || Number(rail.dataset.choiceRail) === active ? "1" : ".35"));
      if (active >= 0) {
        const move = choiceMoves[active], color = lineColor(active);
        highlight.append(path([xy(move.points[0]), xy(move.points[4])], color, 14, {opacity: ".2"}), path([xy(move.points[0]), xy(move.points[4])], color, 3.5));
      }
      allPoints.forEach(point => {
        if (point.join(",") === choiceMoves[0].added.join(",")) return;
        const included = active < 0 || choiceMoves[active].points.some(p => p.join(",") === point.join(","));
        const [x,y] = xy(point);
        highlight.append(svgElement("circle", {cx: x, cy: y, r: 5.5, fill: included && active >= 0 ? lineColor(active) : "#173730", opacity: included ? "1" : ".3", stroke: "#fffdf7", "stroke-width": 1.5}));
      });
    };
    paintChoices();
  }
  function draw() {
    $("count").textContent = cursor;
    $("legal").textContent = data.legal_count;
    $("best").textContent = best;
    $("variant-help").textContent = `${variant === "5T" ? "5T: parallel lines may meet at an endpoint." : "5D: parallel lines cannot share any dot, even an endpoint."} Each variant keeps its own saved game and local best.`;
    $("mode").textContent = mode === "demo" ? "RECONSTRUCTED DEMONSTRATION" : mode === "practice" ? "PRACTICE · SAVED GAME UNCHANGED" : origin === "demonstration" ? "YOUR CONTINUATION · FROM THE DEMONSTRATION" : "YOUR GAME · NO AI";
    $("status").textContent = data.limit_reached ? "Web demo limit reached" : data.terminal ? "No legal lines left" : mode === "demo" ? "Explore the sequence" : "Choose your next line";
    $("message").textContent = mode === "demo" ? (data.terminal ? "Replay the sequence. Go back to an earlier position to try another continuation." : "Use the replay controls, or try your own continuation.") : data.terminal ? "Undo to try another route, or start a fresh game." : data.limit_reached ? "This service limit does not mean the position is terminal." : "One line plays immediately. When several fit, hover or focus a letter to preview it, then tap it to play.";
    $("position-label").textContent = `${variant} · Position ${cursor} of ${timeline.length} · ${data.points.length} dots`;
    choiceInstructions(); renderBoard(); controls();
  }
  async function seek(at) {
    stop();
    if (busy) return;
    await load(timeline, Math.max(0, Math.min(timeline.length, at)), mode, origin, mode === "solo");
  }
  $("cancel-choice").addEventListener("click", cancelChoice);
  $("viewport").addEventListener("keydown", event => {
    if (busy || !choiceMoves.length || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Escape") { event.preventDefault(); cancelChoice(); return; }
    if (/^[a-t]$/i.test(event.key)) {
      const move = choiceMoves[event.key.toUpperCase().charCodeAt(0) - 65];
      if (move && !event.repeat) { event.preventDefault(); playMove(move); }
    } else if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) {
      event.preventDefault();
      const direction = ["ArrowDown", "ArrowRight"].includes(event.key) ? 1 : -1;
      const n = choiceMoves.length;
      const focused = document.activeElement?.dataset.lineChoice;
      const current = focused === undefined ? previewChoice : Number(focused);
      const index = current < 0 ? (direction > 0 ? 0 : n - 1) : (current + direction + n) % n;
      $("board").querySelector(`[data-line-choice="${index}"]`)?.focus({preventScroll: true});
    }
  });
  $("new").addEventListener("click", () => { stop(); load([], 0, "solo", "fresh", true); });
  $("variant").addEventListener("change", () => {
    stop();
    const nextVariant = $("variant").value;
    if (!["5T", "5D"].includes(nextVariant)) return;
    if (mode === "practice" && practice) { openPractice(practice, nextVariant); return; }
    const previous = readSave(nextVariant);
    load(previous?.moves || [], previous?.cursor || 0, "solo", previous?.origin || "fresh", false, nextVariant);
  });
  async function openPractice(name, nextVariant = variant) {
    const example = name === "crowded" ? crowdedPositions[nextVariant] : practicePositions[name];
    if (!example) return;
    stop();
    if (!await load(example.moves, example.moves.length, "practice", "practice", false, nextVariant, name)) return;
    // Loading an exercise or changing rules must never submit a move.
    const moves = data.legal_moves.filter(move => actionKey(move.added) === actionKey(example.dot));
    if (moves.length > 1) playAt(moves);
    else if (moves.length === 1) {
      $("selection").textContent = $("hints").checked
        ? "Only one line fits here. Tap the outlined spot to play."
        : "Turn on possible dots to see the only line here.";
      $("board").querySelector(`[data-point="${example.dot.join(",")}"]`)?.focus({preventScroll: true});
    }
    $("viewport").scrollIntoView({block: "center"});
  }
  document.querySelectorAll("[data-morpion-practice]").forEach(button => button.addEventListener("click", () => openPractice(button.dataset.morpionPractice)));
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
      await load(example.moves, example.moves.length, "demo", "demonstration", false, "5T");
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
  $("labels").addEventListener("change", () => { storage(labelsKey, $("labels").value); renderBoard(); });
  $("hints").addEventListener("change", () => { renderBoard(); if (data) choiceInstructions(); });
  function resizeChoices() {
    if (!choiceMoves.length) return;
    const active = document.activeElement;
    const focusTarget = active?.hasAttribute("data-line-choice") ? `[data-line-choice="${active.dataset.lineChoice}"]` : null;
    renderBoard(); controls();
    if (focusTarget) $("board").querySelector(focusTarget)?.focus({preventScroll: true});
  }
  window.addEventListener("resize", resizeChoices);
  $("zoom").addEventListener("input", () => { $("board").style.width = `${$("zoom").value}%`; resizeChoices(); });
  $("fit").addEventListener("click", () => { $("zoom").value = 100; $("board").style.width = "100%"; resizeChoices(); });
  $("export").addEventListener("click", () => {
    const svg = $("board").querySelector("svg")?.cloneNode(true);
    if (!svg) return;
    svg.querySelectorAll("[data-hint],.morpion-choice-layer").forEach(element => element.remove());
    const style = svgElement("style", {}, ".morpion-line{stroke:#587f75;stroke-width:1.6}.morpion-last-line{stroke:#b8491f;stroke-width:3}.morpion-original{fill:#173730;stroke:#fffdf7;stroke-width:1.5}.morpion-added{fill:#fffdf7;stroke:#007b68;stroke-width:2.5}.morpion-current{fill:#ffc299;stroke:#a63d12;stroke-width:2}.morpion-number{fill:#173730;font:bold 11px sans-serif;text-anchor:middle;dominant-baseline:central}");
    if (svg.dataset.fullView) {
      svg.setAttribute("viewBox", svg.dataset.fullView);
      delete svg.dataset.fullView;
    }
    svg.prepend(style, svgElement("title", {}, `Morpion ${variant} · ${cursor} moves · ${origin === "demonstration" ? "reconstructed demonstration or human continuation; research provenance unverified" : mode === "practice" ? "human practice position" : "local human game"}`));
    const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], {type: "image/svg+xml"}));
    const link = document.createElement("a"); link.href = url; link.download = `morpion-${variant.toLowerCase()}-${cursor}-moves.svg`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  window.addEventListener("pagehide", () => { stop(); controller?.abort(); });
  load([], 0, "solo", "fresh");
})();
