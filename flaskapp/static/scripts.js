/* The server supplies all rules and legal paths; this file only presents choices. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const symbols = {
    p: "♟",
    r: "♜",
    n: "♞",
    b: "♝",
    q: "♛",
    k: "♚"
  };
  const pieceNames = {
    p: "pawn",
    r: "rook",
    n: "knight",
    b: "bishop",
    q: "queen",
    k: "king",
    m: "man"
  };
  let game = "chess", position = null, path = [], flipped = false, busy = false;
  let epoch = 0, controller = null, lastSearch = null;
  function cancelRequest() {
    epoch += 1;
    if (controller) controller.abort();
    controller = new AbortController;
    path = [];
    if ($("choice-dialog").open) $("choice-dialog").close();
    return {
      ticket: epoch,
      signal: controller.signal
    };
  }
  async function post(url, moves, signal) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        game: game,
        moves: moves
      }),
      signal: signal
    });
    let data;
    try {
      data = await response.json();
    } catch {
      throw new Error("The server returned an unreadable reply. Please retry.");
    }
    if (!response.ok) throw new Error(data.error || "The move could not be completed. Please retry.");
    return data;
  }
  function clearError() {
    $("error").hidden = true;
    $("error").textContent = "";
    $("retry").hidden = true;
  }
  function showError(error, ticket) {
    if (ticket !== epoch || error.name === "AbortError") return;
    busy = false;
    render();
    $("error").textContent = error.message;
    $("error").hidden = false;
    $("retry").textContent = position?.turn === "black" ? "Retry engine move" : "Retry loading board";
    $("retry").hidden = false;
  }
  async function engineMove(ticket, signal) {
    busy = true;
    render();
    try {
      const data = await post("/api/move", position.moves, signal);
      if (ticket !== epoch) return;
      position = data;
      lastSearch = data.search;
      busy = false;
      render();
    } catch (error) {
      showError(error, ticket);
    }
  }
  async function load(moves, reply = false) {
    const {ticket: ticket, signal: signal} = cancelRequest();
    clearError();
    busy = true;
    render();
    try {
      const data = await post("/api/position", moves, signal);
      if (ticket !== epoch) return;
      position = data;
      busy = false;
      render();
      if (reply && !data.outcome && data.turn === "black") await engineMove(ticket, signal);
    } catch (error) {
      showError(error, ticket);
    }
  }
  function possible() {
    return (position?.legal_moves || []).filter((move => path.every(((square, i) => move.path[i] === square))));
  }
  function destinations() {
    return new Set(path.length ? possible().map((move => move.path[path.length])).filter(Boolean) : []);
  }
  function commit(move) {
    if ($("choice-dialog").open) $("choice-dialog").close();
    path = [];
    clearError();
    load([ ...position.moves, move.name ], true);
  }
  function choose(moves) {
    const promotion = moves.some((move => move.promotion));
    $("choice-title").textContent = promotion ? "Promote your pawn" : "Choose the complete path";
    $("choices").replaceChildren();
    for (const move of moves) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = promotion ? pieceNames[move.promotion] : move.label;
      button.addEventListener("click", (() => commit(move)));
      $("choices").append(button);
    }
    $("choice-dialog").showModal();
  }
  function selectSquare(square) {
    if (busy || !position || position.turn !== "white" || position.outcome) return;
    const piece = position.pieces[square];
    if (destinations().has(square)) {
      path.push(square);
      const complete = possible().filter((move => move.path.length === path.length));
      if (complete.length === 1) return commit(complete[0]);
      if (complete.length > 1) return choose(complete);
    } else if (piece?.startsWith("w")) path = path.length === 1 && path[0] === square ? [] : [ square ]; else path = [];
    render();
    document.querySelector(`[data-square="${square}"]`)?.focus({
      preventScroll: true
    });
  }
  function markDestinations() {
    const next = destinations();
    for (const button of $("board").children) {
      const square = button.dataset.square;
      button.classList.toggle("selected", path.includes(square));
      button.classList.toggle("destination", next.has(square));
      button.classList.toggle("capture-choice", next.has(square) && Boolean(position?.pieces[square]));
      button.setAttribute("aria-pressed", String(path.includes(square)));
    }
  }
  function render() {
    $("board").setAttribute("aria-busy", String(busy));
    $("thinking").hidden = !busy;
    $("undo").disabled = !position?.moves.length;
    const isChess = game === "chess";
    $("mode-label").textContent = isChess ? "CHESS" : "8 × 8 CHECKERS";
    $("engine-label").textContent = isChess ? "Neural evaluator" : "Piece-count evaluator";
    $("rules").textContent = isChess ? "Standard chess. Available threefold-repetition and 50-move draws are automatically claimed. Full move history is preserved." : "Mandatory captures; full multi-jumps; men move and capture forward; short kings; crowning ends the turn. No repetition or move-count draw adjudication is provided by this adapter.";
    const outcome = position?.outcome;
    $("status").textContent = outcome ? outcome.result === "*" ? "Demo move limit reached" : `Game over · ${outcome.result}` : busy ? position?.turn === "black" ? "Chipiron is thinking." : "Preparing your position…" : position?.turn === "black" ? "Chipiron to move." : path.length > 1 ? "Complete your capture." : "Your move.";
    $("message").textContent = outcome ? outcome.reason.replaceAll("_", " ") : path.length ? `Selected ${path.join(" → ")}. Choose a marked destination.` : "You play White. Chipiron plays Black.";
    $("elapsed").textContent = lastSearch ? `${(lastSearch.elapsed_ms / 1e3).toFixed(3)} s` : "—";
    $("limit").textContent = lastSearch ? String(lastSearch.tree_branch_limit) : "500";
    $("search-state").textContent = lastSearch ? "Measured" : "Awaiting a move";
    $("search-detail").textContent = lastSearch ? `Total response: ${(lastSearch.request_ms / 1e3).toFixed(2)} s, including setup. The branch limit is a stopping threshold, not completed work.` : "The limit is a stopping threshold, not a count of completed work.";
    const focused = document.activeElement?.dataset.square;
    const keys = Array.from({
      length: 64
    }, ((_, index) => "abcdefgh"[index % 8] + String(8 - Math.floor(index / 8))));
    if (flipped) keys.reverse();
    $("board").replaceChildren();
    const last = position?.moves.at(-1);
    const lastSquares = isChess && last ? [ last.slice(0, 2), last.slice(2, 4) ] : [];
    keys.forEach(((square, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.square = square;
      button.tabIndex = square === (focused || "e2") ? 0 : -1;
      const file = square.charCodeAt(0) - 97, rank = Number(square[1]), piece = position?.pieces[square];
      button.className = "square" + ((file + rank) % 2 === 1 ? " dark" : "") + (lastSquares.includes(square) ? " last" : "");
      let label = square;
      if (piece) {
        label += ", " + (piece[0] === "w" ? "White " : "Black ") + (isChess ? pieceNames[piece[1]] : piece[1] === "k" ? "king" : "man");
        const token = document.createElement("span");
        token.className = (isChess ? "piece" : "disc") + (piece[0] === "w" ? " white" : "");
        token.setAttribute("aria-hidden", "true");
        if (isChess) token.textContent = symbols[piece[1]]; else if (piece[1] === "k") {
          const crown = document.createElement("span");
          crown.className = "crown";
          crown.textContent = "♛";
          token.append(crown);
        }
        button.append(token);
      } else label += ", empty";
      if (destinations().has(square)) label += ", legal destination";
      button.setAttribute("aria-label", label);
      button.draggable = Boolean(piece?.startsWith("w") && !busy && position?.turn === "white" && !outcome);
      if (index % 8 === 0) {
        const coordinate = document.createElement("span");
        coordinate.className = "coordinate rank";
        coordinate.textContent = square[1];
        coordinate.setAttribute("aria-hidden", "true");
        button.append(coordinate);
      }
      if (index >= 56) {
        const coordinate = document.createElement("span");
        coordinate.className = "coordinate file";
        coordinate.textContent = square[0];
        coordinate.setAttribute("aria-hidden", "true");
        button.append(coordinate);
      }
      $("board").append(button);
    }));
    markDestinations();
    $("history").replaceChildren();
    const labels = position?.labels || [];
    $("empty-history").hidden = labels.length > 0;
    $("move-count").textContent = `${labels.length} half-moves`;
    for (let i = 0; i < labels.length; i += 2) {
      const row = document.createElement("tr");
      for (const text of [ String(i / 2 + 1), labels[i], labels[i + 1] || "…" ]) {
        const cell = document.createElement("td");
        cell.textContent = text;
        row.append(cell);
      }
      $("history").append(row);
    }
  }
  $("board").addEventListener("click", (event => {
    const square = event.target.closest("[data-square]")?.dataset.square;
    if (square) selectSquare(square);
  }));
  $("board").addEventListener("keydown", (event => {
    const buttons = [ ...$("board").children ], index = buttons.indexOf(event.target), delta = {
      ArrowLeft: -1,
      ArrowRight: 1,
      ArrowUp: -8,
      ArrowDown: 8
    }[event.key];
    if (event.key === "Escape") {
      path = [];
      render();
      $("board").children[index]?.focus();
      return;
    }
    if (index < 0 || delta === undefined) return;
    event.preventDefault();
    const next = index + delta;
    if (next < 0 || next >= 64 || Math.abs(delta) === 1 && Math.floor(index / 8) !== Math.floor(next / 8)) return;
    buttons.forEach((button => button.tabIndex = -1));
    buttons[next].tabIndex = 0;
    buttons[next].focus();
  }));
  $("board").addEventListener("dragstart", (event => {
    const button = event.target.closest("[data-square]");
    if (!button?.draggable) {
      event.preventDefault();
      return;
    }
    path = [ button.dataset.square ];
    event.dataTransfer.setData("text/plain", button.dataset.square);
    event.dataTransfer.effectAllowed = "move";
    markDestinations();
  }));
  $("board").addEventListener("dragover", (event => {
    const square = event.target.closest("[data-square]")?.dataset.square;
    if (destinations().has(square)) event.preventDefault();
  }));
  $("board").addEventListener("drop", (event => {
    event.preventDefault();
    const square = event.target.closest("[data-square]")?.dataset.square;
    if (square) selectSquare(square);
  }));
  $("reset").addEventListener("click", (() => {
    lastSearch = null;
    load([]);
  }));
  $("undo").addEventListener("click", (() => {
    const moves = position?.moves || [];
    const count = position?.turn === "white" ? 2 : 1;
    lastSearch = null;
    load(moves.slice(0, Math.max(0, moves.length - count)));
  }));
  $("retry").addEventListener("click", (() => {
    if (position?.turn === "black" && !position.outcome) {
      const {ticket: ticket, signal: signal} = cancelRequest();
      clearError();
      engineMove(ticket, signal);
    } else load(position?.moves || []);
  }));
  $("flip").addEventListener("click", (() => {
    flipped = !flipped;
    render();
  }));
  $("cancel-choice").addEventListener("click", (() => {
    $("choice-dialog").close();
    path = [];
    render();
  }));
  $("choice-dialog").addEventListener("cancel", (() => {
    path = [];
    render();
  }));
  document.querySelectorAll("[data-game]").forEach((button => button.addEventListener("click", (() => {
    game = button.dataset.game;
    position = null;
    lastSearch = null;
    document.querySelectorAll("[data-game]").forEach((item => item.setAttribute("aria-pressed", String(item === button))));
    load([]);
  }))));
  load([]);
})();
