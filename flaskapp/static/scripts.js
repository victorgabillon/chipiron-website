/* The server supplies all rules and legal paths; this file only presents choices. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const searchBudgets = JSON.parse($("search-budget").dataset.budgets);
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
    game, mode: "human-engine", position: null, path: [], flipped: false, busy: false,
    epoch: 0, controller: null, lastSearch: null, error: null, searchStartedAt: null,
    searchBudget: 500, includeEvidence: false, evidence: null, preview: null, previewError: null,
    previewBusy: false, previewController: null, previewEpoch: 0, allCandidates: false
  }]));
  let active = sessions.chess;
  let thinkingTimer;
  function updateThinking() {
    const waiting = Object.values(sessions).some(session => session.busy && session.searchStartedAt !== null);
    if (!waiting) {
      clearInterval(thinkingTimer);
      thinkingTimer = null;
    }
    if (!active.busy || active.searchStartedAt === null) return;
    const seconds = Math.max(0, Math.floor((performance.now() - active.searchStartedAt) / 1000));
    $("thinking").textContent = `Waiting ${seconds} s`;
    const message = seconds >= 4 ?
      "Still working. Starting the engine can take around 15 seconds, occasionally longer. Your move is saved; you can switch games or use Undo." :
      "Comparing legal replies. The first reply can take longer while the engine starts.";
    if ($("message").textContent !== message) $("message").textContent = message;
  }
  function cancelPreview(session = active) {
    session.previewEpoch += 1;
    session.previewController?.abort();
    session.previewController = null;
    session.previewBusy = false;
  }
  function clearEvidence(session = active) {
    cancelPreview(session);
    session.evidence = null;
    session.preview = null;
    session.previewError = null;
    session.allCandidates = false;
  }
  function cancelRequest(session = active) {
    session.searchStartedAt = null;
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
  async function post(url, moves, signal, session, extra = {}) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        game: session.game,
        moves: moves,
        ...extra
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
  function humanTurn(session) {
    return session.mode === "human-human" || session.mode === "human-engine" && session.position?.turn === "white";
  }
  function stopSearch(session) {
    cancelRequest(session);
    session.busy = false;
    session.searchStartedAt = null;
    clearEvidence(session);
    render(session);
  }
  function requestEngine(session = active) {
    if (session.busy || session.preview || !session.position || session.position.outcome || humanTurn(session)) return;
    const {ticket, signal} = cancelRequest(session);
    session.error = null;
    engineMove(ticket, signal, session);
  }
  async function engineMove(ticket, signal, session = active) {
    clearEvidence(session);
    session.busy = true;
    session.searchStartedAt = performance.now();
    thinkingTimer ??= setInterval(updateThinking, 1000);
    render(session);
    try {
      const data = await post("/api/move", session.position.moves, signal, session,
        {search_budget: session.searchBudget, ...(session.includeEvidence ? {include_evidence: true} : {})});
      if (ticket !== session.epoch) return;
      session.position = data;
      session.lastSearch = data.search;
      const evidence = data.search?.evidence;
      if (session.includeEvidence && evidence?.schema_version === 1 &&
          evidence.source === "released_recommendation" && evidence.game === session.game &&
          evidence.perspective === "white" && Array.isArray(evidence.moves) &&
          JSON.stringify(evidence.moves) === JSON.stringify(data.moves.slice(0, -1)) &&
          Array.isArray(evidence.candidates)) session.evidence = evidence;
      session.busy = false;
      render(session);
    } catch (error) {
      showError(error, ticket, session);
    }
  }
  async function load(moves, reply = false, session = active) {
    const {ticket: ticket, signal: signal} = cancelRequest(session);
    clearError(session);
    clearEvidence(session);
    session.busy = true;
    render(session);
    try {
      const data = await post("/api/position", moves, signal, session);
      if (ticket !== session.epoch) return;
      session.position = data;
      session.busy = false;
      render(session);
      if (reply && session.mode === "human-engine" && !data.outcome && data.turn === "black") await engineMove(ticket, signal, session);
    } catch (error) {
      showError(error, ticket, session);
    }
  }
  function scoreLabel(value) {
    if (!value || !Number.isFinite(value.score)) return "Not reported";
    const score = value.score;
    const number = `${score > 0 ? "+" : ""}${score.toFixed(3)}`;
    if (value.certainty === "terminal") return `${number} · game-ending result`;
    if (value.certainty === "forced") return `${number} · proven continuation`;
    return `${number} · estimate`;
  }
  function orderedCandidates(session = active) {
    return (session.evidence?.candidates || []).filter(item => item &&
      typeof item.move === "string" && typeof item.label === "string" && Number.isFinite(item.value?.score)).slice(0, 32)
      .sort((a, b) => Number(Boolean(b.selected)) - Number(Boolean(a.selected)) || (session.position?.turn === "black" ? -1 : 1) * (a.value.score - b.value.score));
  }
  function pieceElement(code, isChess) {
    const token = document.createElement("span");
    token.className = `${isChess ? "piece" : "disc"}${code[0] === "w" ? " white" : ""}`;
    token.setAttribute("aria-hidden", "true");
    if (isChess) {
      // Capture the rendered piece for native dragging. Firefox falls back to
      // a file icon when setDragImage receives the SVG <img> itself.
      const artwork = document.createElement("img");
      artwork.src = `/static/family/pieces/${code}.svg`;
      artwork.alt = "";
      artwork.draggable = false;
      token.append(artwork);
    } else if (code[1] === "k") {
      const crown = document.createElement("span");
      crown.className = "crown";
      crown.textContent = "♛";
      token.append(crown);
    }
    return token;
  }
  function returnToGame() {
    cancelPreview();
    active.preview = null;
    active.previewError = null;
    render();
    $("board").querySelector('[tabindex="0"]')?.focus({preventScroll: true});
  }
  async function showPreview(moves, preview, session) {
    cancelPreview(session);
    const ticket = session.previewEpoch, livePosition = session.position;
    session.path = [];
    session.previewController = new AbortController;
    session.preview = {...preview, position: null};
    session.previewError = null;
    session.previewBusy = true;
    render(session);
    try {
      const position = await post("/api/position", moves, session.previewController.signal, session);
      if (ticket !== session.previewEpoch || session.position !== livePosition) return;
      session.preview.position = position;
      session.previewBusy = false;
      render(session);
    } catch (error) {
      if (ticket !== session.previewEpoch || error.name === "AbortError") return;
      session.previewBusy = false;
      session.previewError = "This position preview could not be loaded. Select the move to retry or return to your game.";
      render(session);
    }
  }
  function previewCandidate(move, session = active) {
    const candidate = orderedCandidates(session).find(item => item.move === move);
    if (!candidate || session.busy) return;
    return showPreview([...session.evidence.moves, move],
      {kind: "candidate", move, label: candidate.label || move}, session);
  }
  function previewHistory(ply, session = active) {
    if (session.busy || !session.position || ply < 0 || ply > session.position.moves.length) return;
    return showPreview(session.position.moves.slice(0, ply),
      {kind: "history", ply, label: ply ? session.position.labels[ply - 1] : "Initial position"}, session);
  }
  function stepPreview(delta) {
    const preview = active.preview;
    if (preview?.kind === "history") return previewHistory(preview.ply + delta);
    const candidates = orderedCandidates();
    const index = candidates.findIndex(item => item.move === preview?.move) + delta;
    if (index >= 5) active.allCandidates = true;
    if (candidates[index]) previewCandidate(candidates[index].move);
  }
  function renderEvidence(session = active) {
    if (session !== active) return;
    $("include-evidence").checked = session.includeEvidence;
    const evidence = session.evidence;
    $("candidate-panel").hidden = !evidence;
    $("evidence-hint").textContent = evidence ?
      "Select a move below to inspect its resulting position. Your game stays exactly where it is." :
      session.includeEvidence ? session.busy ? "The next completed reply will include any available candidate evaluations." :
      "Ready for your next engine reply. Earlier replies cannot be inspected without another search." :
      "Turn this on before your next move. It uses the completed search; exploring a move never starts another one.";
    renderPreview(session);
    if (!evidence) {
      $("candidate-list").replaceChildren();
      return;
    }
    const engineSide = session.position?.turn === "black" ? "White" : "Black";
    $("candidate-context").textContent = `Alternatives to ${engineSide}’s last move, after ${session.position?.labels.at(-2) || evidence.moves.at(-1) || "the starting position"}.`;
    $("candidate-order").textContent = `Played first · then ${engineSide === "White" ? "highest" : "lowest"} score`;
    $("evaluation-scale").textContent = evidence.scale === "material" ?
      "Material: White minus Black. Ordinary pieces count as 1, crowned pieces as 2." :
      "Chess’s learned scale: neither pawns nor percentages.";
    $("root-evaluation").hidden = !Number.isFinite(evidence.root_value?.score);
    $("root-evaluation").textContent = `Before the reply: ${scoreLabel(evidence.root_value)}.`;
    const focused = document.activeElement?.dataset.candidate;
    $("candidate-list").replaceChildren();
    const candidates = orderedCandidates(session);
    const estimateScale = Math.max(...candidates.filter(item => item.value.certainty === "estimate").map(item => Math.abs(item.value.score)), 0);
    const shown = session.allCandidates ? candidates : candidates.slice(0, 5);
    for (const candidate of shown) {
      if (typeof candidate.move !== "string") continue;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "candidate-row";
      button.dataset.candidate = candidate.move;
      button.dataset.score = String(candidate.value.score);
      button.dataset.certainty = candidate.value.certainty;
      button.dataset.selected = String(Boolean(candidate.selected));
      button.setAttribute("aria-pressed", String(session.preview?.move === candidate.move));
      const name = document.createElement("span");
      name.className = "candidate-name";
      name.textContent = candidate.label || candidate.move;
      if (candidate.selected) {
        const selected = document.createElement("small");
        selected.textContent = "Played";
        name.append(selected);
      }
      const value = document.createElement("span");
      value.className = "candidate-value";
      value.textContent = scoreLabel(candidate.value);
      button.append(name, value);
      if (candidate.value.certainty === "estimate") {
        const comparison = document.createElement("span");
        comparison.className = "candidate-comparison";
        comparison.setAttribute("aria-hidden", "true");
        const bar = document.createElement("span");
        const width = estimateScale ? Math.abs(candidate.value.score) / estimateScale * 50 : 0;
        bar.className = candidate.value.score < 0 ? "toward-black" : "toward-white";
        bar.style.width = `${width}%`;
        bar.style.left = `${candidate.value.score < 0 ? 50 - width : 50}%`;
        comparison.append(bar);
        button.append(comparison);
      } else {
        const outcome = document.createElement("span");
        outcome.className = "candidate-outcome";
        const exact = candidate.value.exact;
        outcome.textContent = exact?.outcome === "draw" ? "Draw" :
          ["white", "black"].includes(exact?.winner) ? `${exact.winner === "white" ? "White" : "Black"} wins` : "Outcome reported by the engine";
        button.append(outcome);
      }
      button.addEventListener("click", () => {
        previewCandidate(candidate.move, session);
        if (matchMedia("(max-width: 800px)").matches) document.querySelector(".board-frame").scrollIntoView({block: "start"});
      });
      $("candidate-list").append(button);
      if (focused === candidate.move) button.focus({preventScroll: true});
    }
    $("show-candidates").hidden = candidates.length <= 5;
    $("show-candidates").textContent = session.allCandidates ? "Show fewer moves" : `Show all ${candidates.length} evaluated moves`;
    $("candidate-coverage").textContent = candidates.length ?
      `${shown.length} of ${candidates.length} reported candidates shown${evidence.truncated ? "; the evidence was shortened" : ""}. Select a row to preview it.` :
      "The engine reported no candidate evaluations for this reply. Your game is still ready to play.";
  }
  function renderPreview(session) {
    const preview = session.preview;
    $("board").hidden = Boolean(preview?.position);
    $("board").setAttribute("aria-disabled", String(Boolean(preview)));
    $("preview-board").hidden = !preview?.position;
    document.querySelector(".board-frame").classList.toggle("previewing", Boolean(preview));
    $("candidate-preview").hidden = !preview;
    $("preview-board").replaceChildren();
    $("preview-error").hidden = !session.previewError;
    $("preview-error").textContent = session.previewError || "";
    if (!preview) return;
    $("preview-title").textContent = preview.kind === "history" ? `${preview.ply}. ${preview.label}` : `After ${preview.label}`;
    const candidates = orderedCandidates(session);
    const index = preview.kind === "history" ? preview.ply : candidates.findIndex(item => item.move === preview.move);
    const last = preview.kind === "history" ? session.position.moves.length : candidates.length - 1;
    $("previous-candidate").disabled = index <= 0;
    $("next-candidate").disabled = index >= last;
    $("previous-candidate").setAttribute("aria-label", preview.kind === "history" ? "Previous history position" : "Previous candidate");
    $("next-candidate").setAttribute("aria-label", preview.kind === "history" ? "Next history position" : "Next candidate");
    $("preview-status").textContent = session.previewBusy ? "Loading this position — no search is running." :
      preview.position ? "Preview only · your game is unchanged. Return to game to play." :
      "No preview loaded. Choose an alternative or return to game.";
    $("preview-board").hidden = !preview.position;
    if (!preview.position) return;
    const description = Object.entries(preview.position.pieces).map(([square, piece]) =>
      `${piece[0] === "w" ? "White" : "Black"} ${session.game === "chess" ? pieceNames[piece[1]] : piece[1] === "k" ? "crowned piece" : "ordinary piece"} ${square}`).join(", ");
    $("preview-board").setAttribute("aria-label", `Read-only ${session.game} position after ${preview.label}; live game unchanged. ${description}.`);
    const keys = Array.from({length: 64}, (_, i) => "abcdefgh"[i % 8] + String(8 - Math.floor(i / 8)));
    if (session.flipped) keys.reverse();
    for (const square of keys) {
      const cell = document.createElement("span");
      cell.dataset.previewSquare = square;
      const file = square.charCodeAt(0) - 97, rank = Number(square[1]);
      const lastPath = preview.position.last_move_path || [];
      cell.className = `square${(file + rank) % 2 === 1 ? " dark" : ""}${lastPath.includes(square) ? " last" : ""}${square === lastPath.at(-1) ? " last-to" : square === lastPath[0] ? " last-from" : ""}`;
      cell.setAttribute("aria-hidden", "true");
      const piece = preview.position.pieces[square];
      if (piece) {
        const token = pieceElement(piece, session.game === "chess");
        cell.append(token);
      }
      $("preview-board").append(cell);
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
    if (session.preview || session.busy || !session.position || !humanTurn(session) || session.position.outcome) return;
    const piece = session.position.pieces[square];
    if (destinations(session).has(square)) {
      session.path.push(square);
      const complete = possible(session).filter((move => move.path.length === session.path.length));
      if (complete.length === 1) return commit(complete[0], session);
      if (complete.length > 1) return choose(complete, session);
    } else if (piece?.startsWith(session.position?.turn === "white" ? "w" : "b")) session.path = session.path.length === 1 && session.path[0] === square ? [] : [ square ]; else session.path = [];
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
    $("retry").textContent = session.position && !humanTurn(session) ? "Retry engine move" : "Retry loading board";
    $("play-mode").value = session.mode;
    $("white-player").textContent = `${session.mode === "engine-engine" ? "Chipiron" : session.mode === "human-human" ? "Player 1" : "You"} · White`;
    $("black-player").textContent = `${session.mode === "human-human" ? "Player 2" : "Chipiron"} · Black`;
    for (const [color, side] of [["white", session.flipped ? "top" : "bottom"], ["black", session.flipped ? "bottom" : "top"]]) {
      const label = $(`${color}-player`), row = $(`${side}-player`);
      if (label.parentElement !== row) row.prepend(label.previousElementSibling, label);
    }
    $("engine-step").hidden = session.mode !== "engine-engine" && !(session.mode === "human-engine" && session.position?.turn === "black");
    $("engine-step").disabled = session.busy || Boolean(session.preview) || !session.position || Boolean(session.position.outcome);
    $("stop-search").hidden = !session.busy || session.searchStartedAt === null;
    $("board").setAttribute("aria-busy", String(session.busy));
    $("thinking").hidden = !session.busy;
    if (!session.busy) session.searchStartedAt = null;
    $("thinking").textContent = "Preparing…";
    $("undo").disabled = !session.position?.moves.length;
    const isChess = session.game === "chess";
    $("mode-label").textContent = isChess ? "CHESS" : "8 × 8 CHECKERS";
    const budgets = session.mode === "human-engine" ? searchBudgets[session.game] : [500];
    $("search-budget").replaceChildren(...budgets.map(budget => new Option(`${budget} branches`, String(budget))));
    $("search-budget").value = String(session.searchBudget);
    $("search-budget").disabled = session.busy || budgets.length === 1;
    $("search-budget-control").hidden = budgets.length <= 1;
    $("rules").textContent = isChess ? "Standard chess. Available threefold-repetition and 50-move draws are automatically claimed. Full move history is preserved." : "Mandatory captures; full multi-jumps; ordinary pieces move and capture forward; crowned pieces move one diagonal step; crowning ends the turn. No repetition or move-count draw adjudication is provided by this adapter.";
    const outcome = session.position?.outcome;
    $("status").textContent = outcome ? outcome.result === "*" ? "Demo move limit reached" : `Game over · ${outcome.result}` : session.busy ? session.position?.turn === "black" ? "Chipiron is thinking." : "Preparing your position…" : session.position?.turn === "black" ? "Chipiron to move." : session.path.length > 1 ? "Complete your capture." : "Your move.";
    $("message").textContent = outcome ? outcome.reason.replaceAll("_", " ") : session.busy && session.position?.turn === "black" ? "Comparing legal replies. You can switch games while Chipiron searches." : session.path.length ? `Selected ${session.path.join(" → ")}. Choose a marked destination.` : "You play White. Chipiron plays Black.";
    if (!outcome && !session.busy && !session.path.length && session.position?.turn === "white" && session.position.moves.length >= 2) {
      $("status").textContent = `Chipiron played ${session.position.labels.at(-1)}.`;
      $("message").textContent = "Your turn. Choose a piece to see its legal moves.";
    }
    if (session.mode !== "human-engine" && !outcome) {
      const side = session.position?.turn === "black" ? "Black" : "White";
      $("status").textContent = session.busy ? "Preparing the next move…" : `${side} to move.`;
      $("message").textContent = session.mode === "human-human" ? "Two people share this board. Choose a piece of the side to move." : "Play one engine move when you choose. No autoplay; Stop discards an unfinished reply.";
    }
    if (session.preview) {
      $("status").textContent = `Exploring ${session.preview.label}.`;
      $("message").textContent = "Read-only position. Your actual game is unchanged.";
    }
    updateThinking();
    $("elapsed").textContent = session.lastSearch ? `${(session.lastSearch.elapsed_ms / 1e3).toFixed(3)} s` : "—";
    $("response-time").textContent = session.lastSearch ? `${(session.lastSearch.request_ms / 1e3).toFixed(2)} s` : "—";
    $("limit").textContent = session.lastSearch ? String(session.lastSearch.tree_branch_limit) : "500";
    $("search-state").textContent = session.lastSearch ? "Measured" : "Awaiting a move";
    renderEvidence(session);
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
        label += ", " + (piece[0] === "w" ? "White " : "Black ") + (isChess ? pieceNames[piece[1]] : piece[1] === "k" ? "crowned piece" : "ordinary piece");
        const token = pieceElement(piece, isChess);
        button.append(token);
      } else label += ", empty";
      if (destinations().has(square)) label += ", legal destination";
      if (lastStep >= 0) label += `, last move ${lastStep === 0 ? "start" : lastStep === lastSquares.length - 1 ? "destination" : "step " + (lastStep + 1)}`;
      button.setAttribute("aria-label", label);
      button.draggable = Boolean(piece?.startsWith(session.position?.turn === "white" ? "w" : "b") && !session.preview && !session.busy && humanTurn(session) && !outcome);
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
    $("history-start").disabled = session.busy || !labels.length;
    for (let i = 0; i < labels.length; i += 2) {
      const row = document.createElement("tr");
      const number = document.createElement("td");
      number.textContent = String(i / 2 + 1);
      row.append(number);
      for (const ply of [i + 1, i + 2]) {
        const cell = document.createElement("td");
        if (labels[ply - 1]) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "history-position";
          button.textContent = labels[ply - 1];
          button.dataset.historyPly = String(ply);
          button.disabled = session.busy;
          button.setAttribute("aria-label", `Preview position after ${ply}. ${labels[ply - 1]}`);
          button.addEventListener("click", () => previewHistory(ply, session));
          cell.append(button);
        } else cell.textContent = "…";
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
    const piece = button.querySelector(".piece, .disc");
    const bounds = piece.getBoundingClientRect();
    event.dataTransfer.setDragImage(piece, bounds.width / 2, bounds.height / 2);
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
  $("include-evidence").addEventListener("change", () => {
    active.includeEvidence = $("include-evidence").checked;
    if (!active.includeEvidence) clearEvidence(active);
    render();
  });
  $("search-budget").addEventListener("change", () => {
    const budget = Number($("search-budget").value);
    if (!active.busy && searchBudgets[active.game].includes(budget)) active.searchBudget = budget;
    render();
  });
  $("show-candidates").addEventListener("click", () => {
    active.allCandidates = !active.allCandidates;
    renderEvidence();
  });
  $("return-to-game").addEventListener("click", returnToGame);
  $("previous-candidate").addEventListener("click", () => stepPreview(-1));
  $("next-candidate").addEventListener("click", () => stepPreview(1));
  $("history-start").addEventListener("click", () => previewHistory(0));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && active.preview) {
      event.preventDefault();
      returnToGame();
    }
  });
  $("reset").addEventListener("click", (() => {
    active.lastSearch = null;
    load([]);
  }));
  $("undo").addEventListener("click", (() => {
    const moves = active.position?.moves || [];
    const count = active.mode === "human-engine" && active.position?.turn === "white" ? 2 : 1;
    active.lastSearch = null;
    load(moves.slice(0, Math.max(0, moves.length - count)));
  }));
  $("retry").addEventListener("click", (() => {
    if (active.position && !humanTurn(active) && !active.position.outcome) {
      const {ticket: ticket, signal: signal} = cancelRequest(active);
      clearError();
      engineMove(ticket, signal);
    } else load(active.position?.moves || []);
  }));
  $("engine-step").addEventListener("click", () => requestEngine());
  $("stop-search").addEventListener("click", () => stopSearch(active));
  $("play-mode").addEventListener("change", () => {
    const mode = $("play-mode").value;
    if (!["human-engine", "human-human", "engine-engine"].includes(mode)) return;
    stopSearch(active);
    active.mode = mode;
    if (mode !== "human-engine") active.searchBudget = 500;
    active.error = null;
    if (!active.position) load([]); else render();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) for (const session of Object.values(sessions)) {
      if (session.mode === "engine-engine" && session.busy && session.searchStartedAt !== null) stopSearch(session);
    }
  });
  $("flip").addEventListener("click", (() => {
    const focused = document.activeElement?.dataset.square;
    active.flipped = !active.flipped;
    render();
    if (focused) $("board").querySelector(`[data-square="${focused}"]`)?.focus({preventScroll: true});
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
    cancelPreview(active);
    if (active.mode === "engine-engine" && active.busy) stopSearch(active);
    active = sessions[button.dataset.game];
    document.querySelectorAll("[data-game]").forEach((item => item.setAttribute("aria-pressed", String(item === button))));
    if (active.position || active.busy || active.error) render();
    else load([]);
  }))));
  load([]);
})();
