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
  const sessions = Object.fromEntries(["chess", "checkers"].map(game => [game, {
    game, position: null, path: [], flipped: false, busy: false,
    epoch: 0, controller: null, lastSearch: null, error: null
  }]));
  let active = sessions.chess;
  function cancelRequest(session = active) {
    session.epoch += 1;
    if (session.controller) session.controller.abort();
    session.controller = new AbortController;
    session.path = [];
    if (session === active && $("choice-dialog").open) $("choice-dialog").close();
    return {
      ticket: session.epoch,
      signal: session.controller.signal
    };
  }
  async function post(url, moves, signal, session) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        game: session.game,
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
  function clearError(session = active) {
    session.error = null;
  }
  function showError(error, ticket, session) {
    if (ticket !== session.epoch || error.name === "AbortError") return;
    session.busy = false;
    session.error = error.message;
    render(session);
  }
  async function engineMove(ticket, signal, session = active) {
    session.busy = true;
    render(session);
    try {
      const data = await post("/api/move", session.position.moves, signal, session);
      if (ticket !== session.epoch) return;
      session.position = data;
      session.lastSearch = data.search;
      session.busy = false;
      render(session);
    } catch (error) {
      showError(error, ticket, session);
    }
  }
  async function load(moves, reply = false, session = active) {
    const {ticket: ticket, signal: signal} = cancelRequest(session);
    clearError(session);
    session.busy = true;
    render(session);
    try {
      const data = await post("/api/position", moves, signal, session);
      if (ticket !== session.epoch) return;
      session.position = data;
      session.busy = false;
      render(session);
      if (reply && !data.outcome && data.turn === "black") await engineMove(ticket, signal, session);
    } catch (error) {
      showError(error, ticket, session);
    }
  }
  function possible(session = active) {
    return (session.position?.legal_moves || []).filter((move => session.path.every(((square, i) => move.path[i] === square))));
  }
  function destinations(session = active) {
    return new Set(session.path.length ? possible(session).map((move => move.path[session.path.length])).filter(Boolean) : []);
  }
  function commit(move, session = active) {
    if ($("choice-dialog").open) $("choice-dialog").close();
    session.path = [];
    clearError();
    load([ ...session.position.moves, move.name ], true, session);
  }
  function choose(moves, session = active) {
    const promotion = moves.some((move => move.promotion));
    $("choice-title").textContent = promotion ? "Promote your pawn" : "Choose the complete path";
    $("choices").replaceChildren();
    for (const move of moves) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = promotion ? pieceNames[move.promotion] : move.label;
      button.addEventListener("click", (() => commit(move, session)));
      $("choices").append(button);
    }
    $("choice-dialog").showModal();
  }
  function selectSquare(square, session = active) {
    if (session.busy || !session.position || session.position.turn !== "white" || session.position.outcome) return;
    const piece = session.position.pieces[square];
    if (destinations(session).has(square)) {
      session.path.push(square);
      const complete = possible(session).filter((move => move.path.length === session.path.length));
      if (complete.length === 1) return commit(complete[0], session);
      if (complete.length > 1) return choose(complete, session);
    } else if (piece?.startsWith("w")) session.path = session.path.length === 1 && session.path[0] === square ? [] : [ square ]; else session.path = [];
    render();
    document.querySelector(`[data-square="${square}"]`)?.focus({
      preventScroll: true
    });
  }
  function markDestinations(session = active) {
    const next = destinations(session);
    for (const button of $("board").children) {
      const square = button.dataset.square;
      button.classList.toggle("selected", session.path.includes(square));
      button.classList.toggle("destination", next.has(square));
      button.classList.toggle("capture-choice", next.has(square) && Boolean(session.position?.pieces[square]));
      button.setAttribute("aria-pressed", String(session.path.includes(square)));
    }
  }
  function render(session = active) {
    const switchButton = document.querySelector(`[data-game="${session.game}"]`);
    switchButton.dataset.thinking = String(session.busy);
    switchButton.setAttribute("aria-label", `${session.game === "chess" ? "Chess" : "Checkers"}${session.busy ? ", engine busy" : ""}`);
    if (session !== active) return;
    $("error").hidden = !session.error;
    $("error").textContent = session.error || "";
    $("retry").hidden = !session.error;
    $("retry").textContent = session.position?.turn === "black" ? "Retry engine move" : "Retry loading board";
    $("board").setAttribute("aria-busy", String(session.busy));
    $("thinking").hidden = !session.busy;
    $("undo").disabled = !session.position?.moves.length;
    const isChess = session.game === "chess";
    $("mode-label").textContent = isChess ? "CHESS" : "8 × 8 CHECKERS";
    $("engine-label").textContent = isChess ? "Neural evaluator" : "Piece-count evaluator";
    $("rules").textContent = isChess ? "Standard chess. Available threefold-repetition and 50-move draws are automatically claimed. Full move history is preserved." : "Mandatory captures; full multi-jumps; men move and capture forward; short kings; crowning ends the turn. No repetition or move-count draw adjudication is provided by this adapter.";
    const outcome = session.position?.outcome;
    $("status").textContent = outcome ? outcome.result === "*" ? "Demo move limit reached" : `Game over · ${outcome.result}` : session.busy ? session.position?.turn === "black" ? "Chipiron is thinking." : "Preparing your position…" : session.position?.turn === "black" ? "Chipiron to move." : session.path.length > 1 ? "Complete your capture." : "Your move.";
    $("message").textContent = outcome ? outcome.reason.replaceAll("_", " ") : session.busy && session.position?.turn === "black" ? "Comparing legal replies. You can switch games while Chipiron searches." : session.path.length ? `Selected ${session.path.join(" → ")}. Choose a marked destination.` : "You play White. Chipiron plays Black.";
    $("elapsed").textContent = session.lastSearch ? `${(session.lastSearch.elapsed_ms / 1e3).toFixed(3)} s` : "—";
    $("response-time").textContent = session.lastSearch ? `${(session.lastSearch.request_ms / 1e3).toFixed(2)} s` : "—";
    $("limit").textContent = session.lastSearch ? String(session.lastSearch.tree_branch_limit) : "500";
    $("search-state").textContent = session.lastSearch ? "Measured" : "Awaiting a move";
    const focused = document.activeElement?.dataset.square;
    const keys = Array.from({
      length: 64
    }, ((_, index) => "abcdefgh"[index % 8] + String(8 - Math.floor(index / 8))));
    if (session.flipped) keys.reverse();
    $("board").replaceChildren();
    const lastSquares = session.position?.last_move_path || [];
    $("last-move").hidden = !lastSquares.length;
    $("last-move").textContent = lastSquares.length ? `Last move: ${lastSquares.join(" → ")}` : "";
    keys.forEach(((square, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.square = square;
      button.tabIndex = square === (focused || "e2") ? 0 : -1;
      const file = square.charCodeAt(0) - 97, rank = Number(square[1]), piece = session.position?.pieces[square];
      button.className = "square" + ((file + rank) % 2 === 1 ? " dark" : "") + (lastSquares.includes(square) ? " last" : "");
      const lastStep = lastSquares.indexOf(square);
      if (lastStep >= 0) {
        button.classList.add(lastStep === 0 ? "last-from" : lastStep === lastSquares.length - 1 ? "last-to" : "last-via");
        if (!isChess && lastSquares.length > 2) {
          const step = document.createElement("span");
          step.className = "last-step";
          step.textContent = String(lastStep + 1);
          step.setAttribute("aria-hidden", "true");
          button.append(step);
        }
      }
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
      if (lastStep >= 0) label += `, last move ${lastStep === 0 ? "start" : lastStep === lastSquares.length - 1 ? "destination" : "step " + (lastStep + 1)}`;
      button.setAttribute("aria-label", label);
      button.draggable = Boolean(piece?.startsWith("w") && !session.busy && session.position?.turn === "white" && !outcome);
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
    const labels = session.position?.labels || [];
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
      active.path = [];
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
    active.path = [ button.dataset.square ];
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
    active.lastSearch = null;
    load([]);
  }));
  $("undo").addEventListener("click", (() => {
    const moves = active.position?.moves || [];
    const count = active.position?.turn === "white" ? 2 : 1;
    active.lastSearch = null;
    load(moves.slice(0, Math.max(0, moves.length - count)));
  }));
  $("retry").addEventListener("click", (() => {
    if (active.position?.turn === "black" && !active.position.outcome) {
      const {ticket: ticket, signal: signal} = cancelRequest(active);
      clearError();
      engineMove(ticket, signal);
    } else load(active.position?.moves || []);
  }));
  $("flip").addEventListener("click", (() => {
    active.flipped = !active.flipped;
    render();
  }));
  $("cancel-choice").addEventListener("click", (() => {
    $("choice-dialog").close();
    active.path = [];
    render();
  }));
  $("choice-dialog").addEventListener("cancel", (() => {
    active.path = [];
    render();
  }));
  document.querySelectorAll("[data-game]").forEach((button => button.addEventListener("click", (() => {
    if (active.game === button.dataset.game) return;
    if ($("choice-dialog").open) $("choice-dialog").close();
    active = sessions[button.dataset.game];
    document.querySelectorAll("[data-game]").forEach((item => item.setAttribute("aria-pressed", String(item === button))));
    if (active.position || active.busy || active.error) render();
    else load([]);
  }))));
  load([]);
})();
