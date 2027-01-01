/* Native Chrome/CDP smoke checks. Delayed replies are labelled fixtures. */
import fs from "node:fs";
import { checkEncore } from "./encore-browser.mjs";
import { checkEditorial } from "./editorial-browser.mjs";

import os from "node:os";

import path from "node:path";

import { spawn } from "node:child_process";

import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

const WebSocketClient = globalThis.WebSocket || require("ws");

const output = path.resolve(process.env.BROWSER_OUTPUT || "work");

fs.mkdirSync(output, {
  recursive: true
});

const checks = [], errors = [];

const python = process.env.PYTHON || "python";

const server = spawn(python, [ "-m", "tests.browser_server" ], {
  stdio: [ "ignore", "pipe", "pipe" ],
  env: {...process.env, ENCORE_YOUTUBE_ID: "_-OYOEZ-cIw"}
});

const serverLog = fs.createWriteStream(path.join(output, "browser-server.log"));

server.stderr.pipe(serverLog);

const profile = fs.mkdtempSync(path.join(os.tmpdir(), "chipiron-browser-"));

const chrome = spawn(process.env.CHROME_BIN || "/usr/bin/google-chrome", [ "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--disable-background-networking", "--no-first-run", "--remote-debugging-port=0", `--user-data-dir=${profile}` ], {
  stdio: [ "ignore", "ignore", "pipe" ]
});

let socket, session;
let morpionActive = false, morpionSearches = 0;

let serial = 0;
const youtubeRequests = [];

const pending = new Map;

const timeout = setTimeout((() => {
  console.error("Browser check exceeded 60 seconds");
  process.exitCode = 1;
  server.kill();
  chrome.kill();
}), 6e4);

const on = (target, event, callback) => target.addEventListener ? target.addEventListener(event, callback) : target.on(event, callback);

try {
  const [port, endpoint] = await Promise.all([ new Promise(((resolve, reject) => {
    let log = "";
    server.stdout.on("data", (d => {
      log += d;
      const match = log.match(/^([0-9]+)$/m);
      if (match) resolve(match[1]);
    }));
    server.on("error", reject);
    server.on("exit", (code => reject(Error(`server exited ${code}`))));
  })), new Promise(((resolve, reject) => {
    let log = "";
    chrome.stderr.on("data", (d => {
      log += d;
      const match = log.match(/DevTools listening on (ws:\/\/\S+)/);
      if (match) resolve(match[1]);
    }));
    chrome.on("error", reject);
    chrome.on("exit", (code => reject(Error(`Chrome exited ${code}`))));
  })) ]);
  socket = new WebSocketClient(endpoint);
  await new Promise(((resolve, reject) => {
    on(socket, "open", resolve);
    on(socket, "error", reject);
  }));
  on(socket, "message", (event => {
    const message = JSON.parse(String(event.data ?? event));
    if (message.id) {
      const action = pending.get(message.id);
      if (action) {
        pending.delete(message.id);
        message.error ? action.reject(Error(JSON.stringify(message.error))) : action.resolve(message.result);
      }
    } else if (message.method === "Fetch.requestPaused") {
      youtubeRequests.push(message.params.request.url);
      send("Fetch.fulfillRequest", {requestId:message.params.requestId,responseCode:200,responseHeaders:[{name:"Content-Type",value:"text/html"}],body:Buffer.from("<!doctype html><title>Intercepted player fixture</title><button>Player fixture</button>").toString("base64")}).catch(error=>errors.push(String(error)));
    } else if (message.method === "Runtime.exceptionThrown") {
      errors.push(message.params.exceptionDetails.text);
    } else if (message.method === "Network.requestWillBeSent" && morpionActive && message.params.request.url.endsWith('/api/move')) {
      morpionSearches++;
    }
  }));
  const send = (method, params = {}) => new Promise(((resolve, reject) => {
    const id = ++serial;
    pending.set(id, {
      resolve: resolve,
      reject: reject
    });
    socket.send(JSON.stringify({
      id: id,
      method: method,
      params: params,
      ...session ? {
        sessionId: session
      } : {}
    }));
  }));
  const target = await send("Target.createTarget", {
    url: "about:blank"
  });
  session = (await send("Target.attachToTarget", {
    targetId: target.targetId,
    flatten: true
  })).sessionId;
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Network.enable");
  await send("Fetch.enable", {patterns:[{urlPattern:"https://*.youtube-nocookie.com/*"},{urlPattern:"https://*.youtube.com/*"},{urlPattern:"https://*.googlevideo.com/*"}]});
  const evaluate = async expression => {
    const result = await send("Runtime.evaluate", {
      expression: expression,
      returnByValue: true,
      awaitPromise: true
    });
    if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
    return result.result.value;
  };
  const wait = async (expression, label) => {
    const until = Date.now() + 1e4;
    while (Date.now() < until) {
      if (await evaluate(expression)) {
        checks.push(label);
        return;
      }
      await new Promise((r => setTimeout(r, 50)));
    }
    const state = await evaluate("({active:document.activeElement?.outerHTML?.slice(0,250),panel:document.getElementById('candidate-panel')?.open,preview:document.getElementById('preview-status')?.textContent,error:document.getElementById('preview-error')?.textContent,gameError:document.getElementById('error')?.textContent})");
    throw Error(`Timed out: ${label}; ${JSON.stringify(state)}`);
  };
  const click = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  const tapBoard = async (selector, touch = false) => {
    const point = await evaluate(`(() => {const e=document.querySelector(${JSON.stringify(selector)});e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    if (touch) {
      await send('Input.dispatchTouchEvent', {type:'touchStart',touchPoints:[{...point,radiusX:2,radiusY:2}]});
      await send('Input.dispatchTouchEvent', {type:'touchEnd',touchPoints:[]});
    } else {
      await send('Input.dispatchMouseEvent', {type:'mousePressed',...point,button:'left',clickCount:1});
      await send('Input.dispatchMouseEvent', {type:'mouseReleased',...point,button:'left',clickCount:1});
    }
  };
  const move = async (from, to) => {
    await click(`[data-square="${from}"]`);
    await click(`[data-square="${to}"]`);
  };
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1100,
    height: 1e3,
    deviceScaleFactor: 1,
    mobile: false
  });
  if (!["encore", "editorial"].includes(process.env.BROWSER_SCOPE)) {
  if (process.env.BROWSER_SCOPE !== "morpion") {
  await send("Page.navigate", {
    url: `http://127.0.0.1:${port}/`
  });
  await wait("document.querySelectorAll('[data-square]').length===64 && document.getElementById('board').getAttribute('aria-busy')==='false'", "initial board and local assets");
  await wait("document.querySelector('.brand img')?.naturalWidth > 0", "local Chipiron logo loads");
  await evaluate(`window.gameplayRequests=[]; window.initialFetch=window.fetch; window.fetch=(url,options)=>{if(url==='/api/move')window.gameplayRequests.push(JSON.parse(options.body));return window.initialFetch(url,options);}`);
  if (!await evaluate("document.getElementById('search-budget').value==='500' && document.getElementById('search-budget').options.length===2")) throw Error('Fixture budget choices/default missing');
  await evaluate("document.getElementById('search-budget').value='1000';document.getElementById('search-budget').dispatchEvent(new Event('change'))");
  await click('[data-square="e2"]');
  await wait("document.querySelector('[data-square=\"e4\"]').classList.contains('destination')", "legal destinations");
  await click('[data-game="chess"]');
  await wait("document.querySelector('[data-square=\"e4\"]').classList.contains('destination')", "selected game preserves the selected piece");
  await evaluate("window.actualNow=performance.now.bind(performance);window.waitingOffset=0;performance.now=()=>window.actualNow()+window.waitingOffset;window.actualInterval=window.setInterval;window.setInterval=(callback,delay)=>{window.thinkingTick=callback;return window.actualInterval(callback,delay);}");
  await click('[data-square="e4"]');
  await wait("document.getElementById('status').textContent==='Chipiron is thinking.'", "thinking state");
  if (!await evaluate("window.gameplayRequests.at(-1).search_budget===1000 && document.getElementById('search-budget').disabled")) throw Error('Selected budget missing from request or mutable during search');
  checks.push('fixture-only selected budget reaches HTTP and locks during search');
  const waitingBoard = await evaluate("document.getElementById('board').innerHTML");
  await evaluate("window.waitingOffset=13000;window.thinkingTick()");
  if (!await evaluate("document.getElementById('thinking').textContent==='Waiting 13 s' && document.getElementById('message').textContent.includes('around 15 seconds') && document.getElementById('message').textContent.includes('Undo')")) throw Error('Slow first reply lacks truthful waiting feedback');
  if (await evaluate("document.getElementById('board').innerHTML") !== waitingBoard) throw Error('Waiting feedback rebuilt the game board');
  checks.push('slow first reply shows measured waiting and startup explanation without fake progress or board mutation');
  await evaluate("window.waitingOffset=0;performance.now=window.actualNow;window.setInterval=window.actualInterval");

  await click('[data-game="chess"]');
  await wait("document.getElementById('status').textContent==='Chipiron is thinking.' && document.getElementById('move-count').textContent==='1 half-moves'", "selected game preserves an in-flight reply");
  await click('[data-game="checkers"]');
  await wait("document.querySelectorAll('.disc').length===24 && document.getElementById('board').getAttribute('aria-busy')==='false'", "switch loads an independent checkers session");
  if (!await evaluate("document.getElementById('search-budget').value==='500' && document.getElementById('search-budget').options.length===1 && document.getElementById('search-budget').disabled")) throw Error('Chess budget leaked into checkers');
  checks.push('checkers retains its separate 500-only budget');
  await new Promise((r => setTimeout(r, 1100)));
  if (!await evaluate("document.getElementById('move-count').textContent==='0 half-moves' && document.querySelectorAll('.disc').length===24 && document.getElementById('elapsed').textContent==='—'")) throw Error("Background chess reply changed checkers");
  checks.push("background chess reply cannot overwrite the visible checkers session");
  if (!await evaluate("document.getElementById('thinking').hidden && !document.getElementById('message').textContent.includes('15 seconds')")) throw Error('Waiting feedback leaked into the other game');
  checks.push('waiting feedback is session-specific and disappears after completion');

  await click('[data-game="chess"]');
  await wait("document.getElementById('move-count').textContent==='2 half-moves'", "background chess reply and history are restored");
  if (!await evaluate("document.getElementById('search-budget').value==='1000' && document.getElementById('limit').textContent==='1000'")) throw Error('Background reply lost its requested budget');
  checks.push('selected and returned budgets stay with the originating session');
  const chessHistory = await evaluate("document.getElementById('history').textContent");
  await click('[data-game="chess"]');
  if (await evaluate("document.getElementById('history').textContent") !== chessHistory) throw Error("Selected chess reset history");
  checks.push("selected chess preserves completed history");
  await click('#flip');
  await click('[data-square="g1"]');
  await click('[data-game="checkers"]');
  await click('[data-game="chess"]');
  if (!await evaluate("document.querySelector('#board button').dataset.square==='h1' && document.querySelector('[data-square=\"g1\"]').classList.contains('selected')") || await evaluate("document.getElementById('history').textContent") !== chessHistory) throw Error("Game switch lost chess history, selection or orientation");
  checks.push("switch preserves independent chess history, selection, orientation and measured timing");
  await click('[data-square="g1"]');
  await click('#flip');
  await wait("document.getElementById('elapsed').textContent==='0.000 s' && document.getElementById('response-time').textContent==='0.80 s' && !document.getElementById('search-explanation').open && document.getElementById('limit').closest('details').id==='search-explanation'", "measured times stay visible and technical limits start collapsed");
  await click('#search-explanation summary');
  await wait("document.getElementById('search-explanation').open && document.getElementById('search-detail').textContent.includes('excludes browser network time')", "timing explanation expands");
  await click('#search-explanation summary');
  await click("#undo");
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", "undo pair");
  await move("e2", "e4");
  await wait("document.getElementById('status').textContent==='Chipiron is thinking.'", "slow reply before reset");
  await click("#reset");
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", "reset while searching");
  await new Promise((r => setTimeout(r, 1100)));
  if (!await evaluate("document.getElementById('move-count').textContent==='0 half-moves'")) throw Error("Stale reply overwrote reset");
  checks.push("stale reset reply ignored");
  if (!await evaluate("document.getElementById('search-budget').value==='1000' && document.getElementById('elapsed').textContent==='—'")) throw Error('Reset lost preference or retained stale result');
  checks.push('reset preserves budget preference and discards stale measured result');
  await move("e2", "e4");
  await wait("document.getElementById('status').textContent==='Chipiron is thinking.'", "slow reply before undo");
  await click("#undo");
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", "undo while searching");
  await new Promise((r => setTimeout(r, 1100)));
  if (!await evaluate("document.getElementById('move-count').textContent==='0 half-moves'")) throw Error("Stale reply overwrote undo");
  checks.push("stale undo reply ignored");
  await evaluate("document.querySelector('[data-square=\"e2\"]').focus()");
  await send("Input.dispatchKeyEvent", {
    type: "keyDown",
    key: "ArrowRight",
    code: "ArrowRight",
    windowsVirtualKeyCode: 39
  });
  if (!await evaluate("document.activeElement.dataset.square==='f2'")) throw Error("Keyboard navigation failed");
  checks.push("keyboard navigation");
  await send("Input.dispatchKeyEvent", {
    type: "keyDown",
    key: "Escape",
    code: "Escape",
    windowsVirtualKeyCode: 27
  });
  if (!await evaluate("document.activeElement.dataset.square==='f2'")) throw Error("Escape lost board focus");
  checks.push("Escape preserves focus");
  await send("Emulation.setDeviceMetricsOverride", {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  const mobileFeedback = async label => {
    if (!await evaluate(`(() => {const feedback=document.querySelector('.game-feedback').getBoundingClientRect();const board=document.getElementById('board').getBoundingClientRect();const status=document.getElementById('status').getBoundingClientRect();return feedback.bottom<=board.top && board.top-feedback.bottom<90 && status.width>0 && status.bottom<innerHeight;})()`)) throw Error(`Mobile feedback is not beside the board: ${label}`);
    checks.push(label);
  };
  await mobileFeedback("mobile turn feedback is visible above the board");
  const mobileBoardTop = await evaluate("document.getElementById('board').getBoundingClientRect().top");
  if (mobileBoardTop > 370) throw Error(`Mobile board starts too low: ${mobileBoardTop}`);
  checks.push(`390px mobile board starts at ${Math.round(mobileBoardTop)}px`);
  await evaluate(`window.originalFetch=window.fetch; window.failOnce=true; window.fetch=(url,options)=>{if(url==='/api/move' && window.failOnce){window.failOnce=false;return Promise.resolve(new Response(JSON.stringify({error:'Fixture busy; retry.'}),{status:429}));}return window.originalFetch(url,options);}`);
  await move("e2", "e4");
  await wait("!document.getElementById('error').hidden && !document.getElementById('retry').hidden", "busy response exposes retry");
  await mobileFeedback("mobile error feedback stays above the board");
  await click('[data-game="checkers"]');
  if (!await evaluate("document.getElementById('error').hidden")) throw Error("Chess error leaked into checkers");
  await click('[data-game="chess"]');
  await wait("!document.getElementById('error').hidden && !document.getElementById('retry').hidden && document.getElementById('move-count').textContent==='1 half-moves'", "switch preserves per-game error, retry and pending engine position");
  if (!await evaluate("!!document.getElementById('error').closest('.game-feedback') && document.getElementById('error').getBoundingClientRect().height>0")) throw Error("Mobile error is hidden or detached from feedback");
  await click("#retry");
  await wait("document.getElementById('status').textContent==='Chipiron is thinking.' && !document.getElementById('thinking').hidden", "retry thinking feedback");
  await mobileFeedback("mobile thinking feedback is visible above the board");
  await wait("document.getElementById('move-count').textContent==='2 half-moves'", "retry completes move");
  await click("#reset");
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", "reset before drag");
  if (!await evaluate("document.querySelectorAll('#board .piece img').length===32 && [...document.querySelectorAll('#board .piece img')].every(i=>i.complete&&i.naturalWidth>0&&!i.draggable)")) throw Error('Custom piece artwork failed to load or can start an image drag');
  await evaluate(`{window.dragImages=[];const original=DataTransfer.prototype.setDragImage;DataTransfer.prototype.setDragImage=function(element,x,y){const bounds=element.getBoundingClientRect();const image=element.querySelector('img');window.dragImages.push({pieceOnly:element.matches('.piece,.disc')&&!element.matches('.square')&&!element.querySelector('.coordinate'),rendered:element.tagName!=='IMG'&&(!image||(image.complete&&image.naturalWidth>0)),centered:bounds.width>0&&bounds.height>0&&Math.abs(x-bounds.width/2)<1&&Math.abs(y-bounds.height/2)<1,game:element.matches('.disc')?'checkers':'chess'});original.call(this,element,x,y);};}`);
  await evaluate(`{const transfer=new DataTransfer();document.querySelector('[data-square="e2"]').dispatchEvent(new DragEvent('dragstart',{bubbles:true,dataTransfer:transfer}));document.querySelector('[data-square="e4"]').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:transfer}));}`);
  await wait("document.getElementById('move-count').textContent==='2 half-moves'", "drag handlers complete move");
  if (!await evaluate("window.dragImages.some(i=>i.game==='chess'&&i.pieceOnly&&i.rendered&&i.centered)")) throw Error("Chess drag image must capture the rendered piece, centered without its square or coordinates");
  checks.push("chess drag captures loaded artwork through a rendered element, centered without the square");
  await evaluate(`window.originalFetch('/_fixtures/promotion').then(r=>r.json()).then(data=>{window.scenario=data;window.sentMove=null;window.fetch=(url,options)=>{if(url==='/api/position'){const moves=JSON.parse(options.body).moves;window.sentMove=moves.at(-1);return Promise.resolve(new Response(JSON.stringify(moves.length?window.scenario.after:window.scenario.before)));}return window.originalFetch(url,options);}})`);
  await click("#reset");
  await wait("!!document.querySelector('[data-square=\"a7\"]').querySelector('.piece')", "promotion fixture loads");
  await move("a7", "a8");
  await wait("document.getElementById('choice-dialog').open && document.querySelectorAll('#choices button').length===4", "four promotion choices");
  await evaluate("[...document.querySelectorAll('#choices button')].find(b=>b.textContent==='knight').click()");
  await wait("window.sentMove==='a7a8n' && document.getElementById('status').textContent.startsWith('Game over')", "underpromotion and terminal display");
  await evaluate("window.fetch=window.originalFetch");
  await click('[data-game="checkers"]');
  await wait("document.getElementById('board').getAttribute('aria-busy')==='false' && document.querySelectorAll('.disc').length===24", "checkers initial board");
  const legal = await evaluate(`fetch('/api/position',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({game:'checkers',moves:[]})}).then(r=>r.json()).then(p=>p.legal_moves[0].path)`);
  await evaluate(`{const transfer=new DataTransfer();document.querySelector('[data-square="${legal[0]}"]').dispatchEvent(new DragEvent('dragstart',{bubbles:true,dataTransfer:transfer}));document.querySelector('[data-square="${legal[1]}"]').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:transfer}));}`);
  await wait("document.getElementById('move-count').textContent==='2 half-moves'", "checkers move and fixture reply");
  if (!await evaluate("window.dragImages.some(i=>i.game==='checkers'&&i.pieceOnly&&i.rendered&&i.centered)")) throw Error("Checkers drag image must remain the centered disc alone");
  checks.push("checkers retains its rendered disc drag image and legal drop");
  const checkersHistory = await evaluate("document.getElementById('history').textContent");
  await click('[data-game="checkers"]');
  if (await evaluate("document.getElementById('history').textContent") !== checkersHistory) throw Error("Selected checkers reset history");
  checks.push("selected checkers preserves completed history");
  await click('[data-game="chess"]');
  await wait("document.getElementById('status').textContent.startsWith('Game over') && document.querySelectorAll('.piece').length>0", "switch restores unfinished or terminal chess without resetting it");
  await click('[data-game="checkers"]');
  if (await evaluate("document.getElementById('history').textContent") !== checkersHistory) throw Error("Chess switch reset checkers history");
  checks.push("independent checkers history is restored after visiting chess");
  await wait("document.querySelectorAll('#board .last').length===2 && document.querySelectorAll('#board .last-to').length===1 && !document.getElementById('last-move').hidden && document.querySelector('#board .last-to').getAttribute('aria-label').includes('last move destination')", "last checkers step has a clear destination, path label and accessible description");
  await click('#flip');
  await wait("document.querySelectorAll('#board .last').length===2", "last checkers step survives board flip");
  await click('#flip');
  await click('#undo');
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.querySelectorAll('#board .last').length===0", "undo clears obsolete checkers highlights");
  await evaluate(`window.originalFetch('/_fixtures/capture').then(r=>r.json()).then(data=>{window.scenario=data;window.sentMove=null;window.fetch=(url,options)=>{if(url==='/api/position'){const moves=JSON.parse(options.body).moves;window.sentMove=moves.at(-1);return Promise.resolve(new Response(JSON.stringify(moves.length?window.scenario.after:window.scenario.before)));}return window.originalFetch(url,options);}})`);
  await click("#reset");
  await wait("document.getElementById('move-count').textContent==='0 half-moves'", "capture fixture loads");
  await move("c3", "e5");
  await wait("document.getElementById('status').textContent==='Complete your capture.' && !window.sentMove", "partial jump is not submitted");
  await click('[data-square="g7"]');
  await wait("window.sentMove===window.scenario.move && document.getElementById('status').textContent.startsWith('Game over')", "full multi-jump and terminal display");
  await wait("JSON.stringify([...document.querySelectorAll('#board .last')].map(b=>b.dataset.square).sort())===JSON.stringify(['c3','e5','g7'])", "complete checkers multi-jump path is highlighted");
  await wait("[...document.querySelectorAll('#board .last-step')].map(e=>e.textContent).sort().join('')==='123' && document.getElementById('last-move').textContent==='Last move: c3 → e5 → g7'", "multi-jump steps are numbered and the complete path is readable");
  await click('[data-game="chess"]');
  await click('[data-game="checkers"]');
  await wait("document.querySelectorAll('#board .last').length===3 && document.getElementById('status').textContent.startsWith('Game over')", "selected game preserves terminal position");
  await evaluate("document.getElementById('play-mode').value='engine-engine';document.getElementById('play-mode').dispatchEvent(new Event('change'))");
  if (!await evaluate("document.getElementById('engine-step').disabled && document.getElementById('status').textContent.startsWith('Game over')")) throw Error('Terminal engine mode permits another turn');
  await evaluate("document.getElementById('play-mode').value='human-engine';document.getElementById('play-mode').dispatchEvent(new Event('change'))");
  checks.push('terminal engine mode refuses further steps');
  await evaluate("window.fetch=window.originalFetch");
  await click('[data-game="chess"]');
  await wait("document.getElementById('board').getAttribute('aria-busy')==='false'", "switch restores the independent chess session");
  await click('#reset');
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", "new game resets only the active chess session");
  await click('[data-game="checkers"]');
  await wait("document.getElementById('last-move').textContent==='Last move: c3 → e5 → g7'", "chess reset preserves the checkers session");
  await click('[data-game="chess"]');
  if (!await evaluate("window.gameplayRequests.length>0 && window.gameplayRequests.every(r=>!('include_evidence' in r)) && !document.getElementById('include-evidence').checked")) throw Error("Default gameplay opted into educational data");
  checks.push("candidate evidence is off by default and absent from ordinary move requests");
  await evaluate(`window.educationRequests=[]; window.educationFetch=window.fetch; window.fetch=async(url,options)=>{
    const body=options?.body ? JSON.parse(options.body) : null;
    if(url==='/api/move'){
      window.educationRequests.push(body);
      const response=await window.educationFetch(url,options);const data=await response.json();
      if(body.include_evidence){
        const source=await window.educationFetch('/api/position',{...options,body:JSON.stringify({game:body.game,moves:body.moves})}).then(r=>r.json());
        window.candidateFixture=source.legal_moves.slice(0,7);
        data.search.evidence={schema_version:1,source:'released_recommendation',game:body.game,moves:body.moves,perspective:'white',scale:'neural_estimate',root_value:{score:0.123,certainty:'estimate'},candidates:window.candidateFixture.map((m,i)=>({move:m.name,label:m.label,value:i===1?{score:-1,certainty:'forced',exact:{outcome:'win',winner:'black'}}:i===2?{score:0,certainty:'terminal',exact:{outcome:'draw'}}:{score:i===3||i===4?-0.2:i===5?0:0.1+i/100,certainty:'estimate'},selected:m.name===data.moves.at(-1)})),truncated:true,serialization_ms:0.01};
      }
      return new Response(JSON.stringify(data));
    }
    if(url==='/api/position' && body.moves.length===2 && window.candidateFixture){
      window.previewRequests=(window.previewRequests||0)+1;
      if(body.moves.at(-1)===window.previewFailMove)return new Response(JSON.stringify({error:'Labelled preview failure fixture'}),{status:500});
      const response=await window.educationFetch(url,options);
      if(body.moves.at(-1)===window.previewDelayMove){const data=await response.text();await new Promise(r=>setTimeout(r,350));return new Response(data);}
      return response;
    }
    return window.educationFetch(url,options);
  };`);
  if (!await evaluate(`!document.querySelector('#explore-reply, .board-help') &&
    !document.body.textContent.includes('An opening idea') &&
    document.getElementById('education-title').textContent.includes('Move explorer')`))
    throw Error('Play page contains obsolete help or lacks the move explorer');
  await click('#include-evidence');
  if (!await evaluate("document.getElementById('include-evidence').checked && window.educationRequests.length===0"))
    throw Error('Opting into estimates should only affect the next reply');
  checks.push('direct opt-in enables estimates without starting another search');
  await move('e2','e4');
  await wait("document.getElementById('move-count').textContent==='2 half-moves' && !document.getElementById('candidate-panel').hidden", "opt-in completed reply exposes labelled candidate evidence fixture");
  if (!await evaluate("window.educationRequests.length===1 && window.educationRequests[0].include_evidence===true")) throw Error("Opt-in flag was not sent exactly once with the move");
  await click('#candidate-panel summary');
  if (!await evaluate("!document.getElementById('candidate-panel').open")) throw Error('Cannot close move comparison');
  await click('#candidate-panel summary');
  if (!await evaluate("document.getElementById('candidate-panel').open && window.educationRequests.length===1"))
    throw Error('Reopening the comparison must reuse the completed reply');
  await wait("document.querySelectorAll('.candidate-row').length===5 && !document.getElementById('show-candidates').hidden && document.getElementById('evaluation-scale').textContent.includes('neither pawns nor percentages')", "candidate rows are bounded and neural score scale is explained");
  if (!await evaluate("document.querySelector('[data-certainty=estimate] .candidate-value').textContent.includes('estimate') && document.querySelector('[data-certainty=forced] .candidate-value').textContent.includes('proven continuation') && document.querySelector('.evaluation-notes').textContent.includes('informed guess')")) throw Error('Estimates and proven outcomes are not clearly distinguished');
  checks.push('beginner explanation and evidence certainty distinguish estimates from reported proven outcomes');
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:800,deviceScaleFactor:1,mobile:false});
  await evaluate("document.fonts.ready");
  await evaluate("window.scrollTo(0,0)");
  if (!await evaluate("document.querySelectorAll('.candidate-row')[4].getBoundingClientRect().bottom<=800 && document.getElementById('board').getBoundingClientRect().bottom<=800")) throw Error('Board and first five candidates do not fit together at 1280 × 800');
  checks.push('desktop board and first five candidates fit together at 1280 × 800');
  await click('#show-candidates');
  if (!await evaluate("document.querySelectorAll('.candidate-row').length===7 && document.getElementById('candidate-coverage').textContent.includes('shortened')")) throw Error("Candidate expansion lost truncation explanation");
  if (!await evaluate(`(()=>{
    const rows=[...document.querySelectorAll('.candidate-row')];
    const other=rows.filter(r=>r.dataset.selected!=='true');
    return rows[0].dataset.selected==='true' && other.every((r,i)=>!i||Number(other[i-1].dataset.score)<=Number(r.dataset.score)) &&
      rows.filter(r=>Number(r.dataset.score)===-0.2).map(r=>r.dataset.candidate).join()===window.candidateFixture.slice(3,5).map(m=>m.name).join() &&
      rows.every(r=>{const c=window.candidateFixture.findIndex(m=>m.name===r.dataset.candidate);const expected=c===1?-1:c===2?0:c===3||c===4?-0.2:c===5?0:0.1+c/100;return c>=0&&Number(r.dataset.score)===expected;}) &&
      document.querySelector('[data-certainty=terminal] .candidate-value').textContent.includes('game-ending result') &&
      !document.querySelector('[data-certainty=forced] .candidate-comparison') && !document.querySelector('[data-certainty=terminal] .candidate-comparison') &&
      document.querySelector('[data-certainty=forced] .candidate-outcome').textContent==='Black wins' &&
      document.querySelector('[data-certainty=terminal] .candidate-outcome').textContent==='Draw' &&
      [...document.querySelectorAll('.candidate-comparison > span')].every(b=>parseFloat(b.style.width)>=0&&parseFloat(b.style.width)<=50) &&
      document.querySelector('[data-score="-0.2"] .toward-black') &&
      document.querySelector('[data-score="0"] .candidate-comparison > span').style.width==='0%' &&
      document.getElementById('comparison-scale').textContent.includes('not win probabilities') &&
      document.querySelector('.evaluation-key').textContent.includes('lower favours Black');
  })()`)) throw Error('Score ordering, stable ties, selected move, comparison bounds or certainty semantics changed');
  checks.push('played move remains first; alternatives sort by genuine White scores with stable ties; exact outcomes are not plotted as estimates');
  await send('Emulation.setDeviceMetricsOverride',{width:320,height:1000,deviceScaleFactor:1,mobile:true});
  if (!await evaluate("document.documentElement.scrollWidth<=320 && [...document.querySelectorAll('.candidate-row')].every(r=>r.getBoundingClientRect().width>0)")) throw Error('Expanded candidate comparison overflows a narrow phone');
  await send('Emulation.setDeviceMetricsOverride',{width:1100,height:1000,deviceScaleFactor:1,mobile:false});
  checks.push('expanded comparison remains readable at 320 pixels');
  await send('Emulation.setEmulatedMedia',{features:[{name:'forced-colors',value:'active'},{name:'prefers-reduced-motion',value:'reduce'}]});
  await evaluate("document.body.style.fontSize='24px'");
  if (!await evaluate("document.documentElement.scrollWidth<=1100 && [...document.querySelectorAll('.candidate-row')].every(r=>r.getBoundingClientRect().height>=44)")) throw Error('Large text or high contrast breaks candidate controls');
  await evaluate("document.body.style.fontSize=''");
  await send('Emulation.setEmulatedMedia',{features:[]});
  checks.push('large text and forced-colour controls remain usable with reduced motion');
  const educationHistory = await evaluate("document.getElementById('history').textContent");
  await evaluate("[...document.querySelectorAll('.candidate-row')].find(r=>r.dataset.candidate===window.candidateFixture[0].name).focus()");
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r',unmodifiedText:'\r'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
  await wait("document.querySelectorAll('#preview-board [data-preview-square]').length===64 && document.activeElement.dataset.candidate===window.candidateFixture[0].name", "keyboard candidate replaces the main board with a read-only position and keeps focus");
  if (await evaluate("document.getElementById('history').textContent") !== educationHistory || !await evaluate("window.educationRequests.length===1 && document.getElementById('move-count').textContent==='2 half-moves'")) throw Error("Candidate inspection mutated the game or launched a search");
  checks.push("candidate inspection uses position rendering only, preserves history and launches no search");
  if (!await evaluate("document.getElementById('board').hidden && !document.getElementById('preview-board').hidden && !document.querySelector('#board [draggable=true]')")) throw Error('Preview did not exclusively own the board or disabled drag');
  await move('g1','f3');
  if (!await evaluate("window.educationRequests.length===1 && document.getElementById('move-count').textContent==='2 half-moves'")) throw Error('Preview allowed a live move');
  await click('#return-to-game');
  if (!await evaluate("!document.getElementById('board').hidden && document.getElementById('preview-board').hidden && document.activeElement.dataset.square && document.getElementById('status').textContent.startsWith('Chipiron played ')")) throw Error('Return failed to restore board and keyboard focus');
  await click('.candidate-row');
  await wait("document.querySelectorAll('#preview-board [data-preview-square]').length===64", 'played candidate can be revisited');
  await click('#next-candidate');
  await wait("document.querySelector('.candidate-row[aria-pressed=true]')===document.querySelectorAll('.candidate-row')[1] && !document.getElementById('preview-board').hidden", 'next follows the displayed stable candidate order');
  await send('Emulation.setDeviceMetricsOverride',{width:360,height:800,deviceScaleFactor:1,mobile:true});
  await evaluate("document.querySelector('.board-frame').scrollIntoView({block:'start'})");
  if (!await evaluate("document.getElementById('return-to-game').getBoundingClientRect().bottom<800 && document.getElementById('next-candidate').getBoundingClientRect().bottom<800 && document.documentElement.scrollWidth<=360")) throw Error('Phone preview and navigation cannot be used together');
  await click('#previous-candidate');
  await wait("document.querySelector('.candidate-row[aria-pressed=true]')===document.querySelector('.candidate-row')", 'phone previous restores the played candidate without a search');
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
  if (!await evaluate("!document.getElementById('board').hidden && document.getElementById('candidate-preview').hidden")) throw Error('Escape did not leave preview');
  await click('#history-start');
  await wait("document.querySelector('#preview-board [data-preview-square=e2] .piece') && document.getElementById('previous-candidate').disabled", 'history starts from the actual initial position');
  await click('#next-candidate');
  await wait("document.querySelector('#preview-board [data-preview-square=e4] .piece') && document.getElementById('preview-title').textContent.startsWith('1.')", 'history advances the recorded move without a new search');
  await click('#return-to-game');
  if (await evaluate("document.getElementById('history').textContent") !== educationHistory || !await evaluate("window.educationRequests.length===1")) throw Error('Returning from history changed the game or searched');
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:800,deviceScaleFactor:1,mobile:false});
  checks.push('same-board previews block gameplay; previous/next, Return and Escape preserve history, keyboard focus and zero extra searches');

  await evaluate("window.previewFailMove=window.candidateFixture[1].name;[...document.querySelectorAll('.candidate-row')].find(r=>r.dataset.candidate===window.candidateFixture[1].name).click()");
  await wait("!document.getElementById('preview-error').hidden && document.getElementById('error').hidden && document.getElementById('status').textContent.startsWith('Exploring') && !document.getElementById('return-to-game').hidden", "candidate preview errors are localized with a return to the unchanged game");
  await evaluate("window.previewFailMove=null;window.previewDelayMove=window.candidateFixture[0].name;[...document.querySelectorAll('.candidate-row')].find(r=>r.dataset.candidate===window.candidateFixture[0].name).click();[...document.querySelectorAll('.candidate-row')].find(r=>r.dataset.candidate===window.candidateFixture[2].name).click()");
  await wait("document.querySelector('.candidate-row[aria-pressed=true]').dataset.candidate===window.candidateFixture[2].name && document.querySelectorAll('#preview-board [data-preview-square]').length===64", "new candidate replaces a stale position request");
  await new Promise(r=>setTimeout(r,400));
  if (!await evaluate("document.getElementById('preview-title').textContent==='After '+window.candidateFixture[2].label")) throw Error("Delayed candidate replaced the newer preview");
  checks.push("stale candidate replies are ignored");
  await click('[data-game="checkers"]');
  if (!await evaluate("!document.getElementById('include-evidence').checked && document.getElementById('candidate-panel').hidden")) throw Error("Educational option or evidence leaked across games");
  await click('[data-game="chess"]');
  await wait("document.getElementById('include-evidence').checked && !document.getElementById('candidate-panel').hidden && document.querySelectorAll('#preview-board [data-preview-square]').length===64", "switch restores the correct game’s optional evidence and preview");
  await click('#undo');
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('candidate-panel').hidden && document.getElementById('board').getAttribute('aria-busy')==='false'", "undo clears obsolete candidate evidence");
  await move('e2','e4');
  await wait("!document.getElementById('candidate-panel').hidden && document.getElementById('move-count').textContent==='2 half-moves'", "new reply supplies fresh candidate evidence");
  await evaluate("document.querySelector('.candidate-row').click()");
  await click('#reset');
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('candidate-panel').hidden && document.getElementById('board').getAttribute('aria-busy')==='false'", "reset cancels candidate inspection and clears evidence");
  await new Promise(r=>setTimeout(r,400));
  if (!await evaluate("document.getElementById('candidate-panel').hidden && document.getElementById('preview-board').children.length===0")) throw Error("Stale preview survived reset");
  await evaluate("window.fetch=window.educationFetch");
  await move('e2','e4');
  await wait("document.getElementById('move-count').textContent==='2 half-moves' && document.getElementById('candidate-panel').hidden", "missing optional evidence gracefully preserves a legal engine reply");
  await click('#include-evidence');
  await click('#reset');
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", "candidate fixture cleanup restores ordinary play");
  const setMode = async mode => evaluate(`document.getElementById('play-mode').value='${mode}';document.getElementById('play-mode').dispatchEvent(new Event('change'))`);
  const checkFlip = async (game, mode) => {
    const before = await evaluate(`({top:document.getElementById('top-player').textContent,bottom:document.getElementById('bottom-player').querySelector('strong').textContent,first:document.querySelector('#board [data-square]').dataset.square,state:JSON.stringify(['play-mode','status','message','history','move-count'].map(id=>document.getElementById(id).value||document.getElementById(id).textContent)),requests:window.gameplayRequests.length})`);
    await evaluate("document.getElementById('flip').focus();document.getElementById('flip').click()");
    if (!await evaluate(`document.activeElement.id==='flip' && document.getElementById('top-player').textContent===${JSON.stringify(before.bottom)} && document.getElementById('bottom-player').querySelector('strong').textContent===${JSON.stringify(before.top)} && document.getElementById('white-player').previousElementSibling.classList.contains('light') && document.getElementById('black-player').previousElementSibling.classList.contains('dark') && document.querySelector('#board [data-square]').dataset.square!==${JSON.stringify(before.first)}`)) throw Error(`${game}/${mode} flip did not move names, colours and pips together or preserve button focus`);
    const square=await evaluate("document.querySelector('#board [data-square]').dataset.square");
    await evaluate(`document.querySelector('[data-square="${square}"]').focus();document.getElementById('flip').click()`);
    if (!await evaluate(`document.activeElement.dataset.square===${JSON.stringify(square)} && document.querySelector('#board [data-square]').dataset.square===${JSON.stringify(before.first)} && document.getElementById('top-player').textContent===${JSON.stringify(before.top)} && JSON.stringify(['play-mode','status','message','history','move-count'].map(id=>document.getElementById(id).value||document.getElementById(id).textContent))===${JSON.stringify(before.state)} && window.gameplayRequests.length===${before.requests}`)) throw Error(`${game}/${mode} flip changed ownership, turn, history, focus or requested a search`);
    checks.push(`${game} ${mode} flip moves player labels and pips without changing ownership, turn, history, focus or search count`);
  };
  for (const game of ['chess','checkers']) {
    await click(`[data-game="${game}"]`);
    await click('#reset');
    await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", `${game} mode test starts from initial position`);
    await setMode('human-engine');
    await checkFlip(game, 'human-engine');
    await setMode('human-human');
    await checkFlip(game, 'human-human');
    const searches = await evaluate('window.gameplayRequests.length');
    const played = [];
    for (const side of ['White','Black']) {
      const position = await evaluate(`fetch('/api/position',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({game:'${game}',moves:${JSON.stringify(played)}})}).then(r=>r.json())`);
      const legal = position.legal_moves[0];
      for (const square of legal.path) await click(`[data-square="${square}"]`);
      played.push(legal.name);
      await wait(`document.getElementById('move-count').textContent==='${played.length} half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'`, `${game} local ${side} plays its legal complete path`);
    }
    if (await evaluate('window.gameplayRequests.length') !== searches) throw Error('Local two-person play launched an engine search');
    await click('#undo');
    await wait("document.getElementById('move-count').textContent==='1 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", `${game} local undo removes one turn`);
    await click('#reset');
    await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", `${game} reset before explicit engine turns`);
    await setMode('engine-engine');
    await checkFlip(game, 'engine-engine');
    if (await evaluate('window.gameplayRequests.length') !== searches) throw Error('Selecting engine mode autoplayed');
    if (!await evaluate("document.getElementById('search-budget').value==='500' && document.getElementById('search-budget-control').hidden")) throw Error('Engine mode exposed an unqualified side budget');
    for (const ply of [1,2]) {
      await evaluate("document.getElementById('engine-step').click();document.getElementById('engine-step').click()");
      await wait(`document.getElementById('move-count').textContent==='${ply} half-moves' && !document.getElementById('engine-step').disabled`, `${game} explicit engine turn ${ply} completes once`);
      if (await evaluate('window.gameplayRequests.length') !== searches + ply) throw Error('Engine turn dispatched duplicate or automatic search');
    }
    await click('#engine-step');
    await wait("!document.getElementById('stop-search').hidden", `${game} active engine step can be stopped`);
    await click('#stop-search');
    await new Promise(r=>setTimeout(r,950));
    if (!await evaluate("document.getElementById('move-count').textContent==='2 half-moves' && !document.getElementById('engine-step').disabled")) throw Error('Stopped reply changed game');
    await click('#engine-step');
    await evaluate("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden");
    await new Promise(r=>setTimeout(r,950));
    if (!await evaluate("document.getElementById('move-count').textContent==='2 half-moves' && !document.getElementById('engine-step').disabled")) throw Error('Hidden engine turn continued');
    await evaluate("window.failedStepFetch=window.fetch;window.failedStepCalls=0;window.fetch=(url,options)=>url==='/api/move'?(window.failedStepCalls++,Promise.resolve(new Response(JSON.stringify({error:'fixture refusal'}),{status:503}))):window.failedStepFetch(url,options)");
    await click('#engine-step');
    await wait("!document.getElementById('error').hidden && !document.getElementById('engine-step').disabled", `${game} failed engine step stops with its accepted position`);
    await new Promise(r=>setTimeout(r,150));
    if (!await evaluate("window.failedStepCalls===1 && document.getElementById('move-count').textContent==='2 half-moves'")) throw Error('Failed engine step retried or changed history');
    await evaluate('window.fetch=window.failedStepFetch');
    await click('#engine-step');
    await setMode('human-human');
    await new Promise(r=>setTimeout(r,950));
    if (!await evaluate("document.getElementById('move-count').textContent==='2 half-moves' && document.getElementById('engine-step').hidden")) throw Error('Mode change retained a stale engine reply');
    checks.push(`${game}: no autoplay; one request per click; stop, hidden and mode changes discard stale replies`);
  }
  await click('[data-game="chess"]');
  if (!await evaluate("document.getElementById('play-mode').value==='human-human' && document.getElementById('move-count').textContent==='2 half-moves'")) throw Error('Modes or histories leaked between games');
  await click('#reset');
  await wait("document.getElementById('move-count').textContent==='0 half-moves' && document.getElementById('board').getAttribute('aria-busy')==='false'", 'mode fixtures reset chess');
  await setMode('engine-engine');
  await click('#include-evidence');
  await evaluate(`window.sideFetch=window.fetch;window.fetch=async (url,options)=>{
    const response=await window.sideFetch(url,options);
    if(url!=='/api/move'||!response.ok)return response;
    const data=await response.json(),body=JSON.parse(options.body);
    const before=await window.sideFetch('/api/position',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({game:body.game,moves:body.moves})}).then(r=>r.json());
    data.search.evidence={schema_version:1,source:'released_recommendation',game:body.game,moves:body.moves,perspective:'white',scale:'fixture',candidates:before.legal_moves.slice(0,4).map((m,i)=>({move:m.name,label:m.label,selected:m.name===data.moves.at(-1),value:{score:[0,-.25,.25,.25][i],certainty:'estimate'}}))};
    return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});
  }`);
  for(const [side,order] of [['White','highest'],['Black','lowest']]) {
    await click('#engine-step');
    await wait(`!document.getElementById('candidate-panel').hidden && document.getElementById('candidate-context').textContent.includes('${side}’s') && document.getElementById('candidate-order').textContent.includes('${order}')`, `${side} engine evidence names and orders the actual mover`);
    const values=await evaluate("[...document.querySelectorAll('.candidate-row')].filter(e=>e.dataset.selected==='false').map(e=>Number(e.dataset.score))");
    if(values.some((v,i)=>i>0 && (side==='White'?v>values[i-1]:v<values[i-1])))throw Error('Wrong mover score ordering');
  }
  await evaluate('window.fetch=window.sideFetch');
  await click('#include-evidence');
  await setMode('human-engine');
  for (const [width, name] of [ [ 1100, "desktop" ], [ 320, "mobile" ] ]) {
    await send("Emulation.setDeviceMetricsOverride", {
      width: width,
      height: 1e3,
      deviceScaleFactor: 1,
      mobile: width < 600
    });
    const size = await evaluate("({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight})");
    if (size.width > width) throw Error(`${name} overflows: ${size.width}`);
    if (!await evaluate("document.getElementById('play-mode').getBoundingClientRect().height>=44")) throw Error(`${name} player selector has a small touch target`);
    const shot = await send("Page.captureScreenshot", {
      format: "png",
      captureBeyondViewport: true,
      clip: {
        x: 0,
        y: 0,
        width: width,
        height: size.height,
        scale: 1
      }
    });
    fs.writeFileSync(path.join(output, `website-${name}.png`), Buffer.from(shot.data, "base64"));
    checks.push(`${name} layout`);
  }
  }
  morpionActive = true;
  await send("Page.navigate", {url: `http://127.0.0.1:${port}/morpion`});
  await wait("document.querySelectorAll('.morpion-original').length===36 && document.getElementById('morpion-legal').textContent==='28' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion starts with 36 dots and all 28 raw legal lines from real rules");
  await evaluate("window.morpionSearches=0;window.morpionFetch=window.fetch;window.fetch=(url,options)=>{if(url==='/api/move')window.morpionSearches++;return window.morpionFetch(url,options)};document.querySelector('.morpion-hint').focus()");
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r',unmodifiedText:'\r'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
  await wait("document.getElementById('morpion-count').textContent==='1' && document.getElementById('morpion-best').textContent==='1' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion commits one real legal move and saves only the local human game");
  await click('#morpion-undo');
  await wait("document.getElementById('morpion-count').textContent==='0' && !document.getElementById('morpion-redo').disabled", "Morpion undo preserves redo history");
  await click('#morpion-redo');
  await wait("document.getElementById('morpion-count').textContent==='1' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion redo revalidates the accepted move");
  await evaluate("document.getElementById('morpion-labels').value='all';document.getElementById('morpion-labels').dispatchEvent(new Event('change'))");
  await send('Page.reload');
  await wait("document.getElementById('morpion-labels')?.value==='all' && !document.getElementById('morpion-resume').hidden && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion numbering and local save survive reload");
  await click('#morpion-resume');
  await wait("document.getElementById('morpion-count').textContent==='1' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion saved game is validated before restoring");
  await evaluate("document.getElementById('morpion-variant').value='5D';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-board').getAttribute('aria-busy')==='false' && document.getElementById('morpion-position-label').textContent.startsWith('5D') && document.getElementById('morpion-count').textContent==='0' && document.getElementById('morpion-best').textContent==='0'", "5D starts independently of the saved 5T game and best");
  for (const count of [1, 2]) {
    await tapBoard('.morpion-hint');
    if (await evaluate("Boolean(document.querySelector('[data-line-choice]'))")) await tapBoard('[data-line-choice]');
    await wait(`document.getElementById('morpion-count').textContent==='${count}' && document.getElementById('morpion-best').textContent==='${count}' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `5D move ${count} is accepted by the released rules`);
  }
  await send('Page.reload');
  await wait("document.getElementById('morpion-variant')?.value==='5D' && !document.getElementById('morpion-resume').hidden && document.getElementById('morpion-best').textContent==='2' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "5D selection, saved game and independent best survive reload");
  for (const [name,count,moves] of [['diagonal',2,5],['3',3,7],['4',4,14],['five',5,7],['6',6,24],['7',7,26],['8',8,23]]) {
    await click(`[data-morpion-practice="${name}"]`);
    await wait(`document.querySelectorAll('[data-line-choice]').length===${count} && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `5D exposes ${count} actual alternatives on mobile`);
    await tapBoard(`[data-line-choice="${count-1}"]`,true);
    await wait(`document.getElementById('morpion-count').textContent==='${moves+1}' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `5D choice among ${count} plays immediately`);
  }
  await click('#morpion-resume');
  await wait("document.getElementById('morpion-count').textContent==='2' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "5D saved history is revalidated under 5D");
  await evaluate("document.getElementById('morpion-variant').value='5T';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-position-label').textContent.startsWith('5T') && document.getElementById('morpion-count').textContent==='1' && document.getElementById('morpion-best').textContent==='1' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Switching back restores 5T without overwriting either variant");
  await evaluate("window.variantFetch=window.fetch;window.fetch=async (url,options)=>{const response=await window.variantFetch(url,options);if(url==='/api/morpion/position' && JSON.parse(options.body).variant==='5D')await new Promise(r=>setTimeout(r,150));return response};document.getElementById('morpion-variant').value='5D';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await new Promise(resolve=>setTimeout(resolve,50));
  await evaluate("document.getElementById('morpion-variant').value='5T';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-variant')?.value==='5T' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "A newer variant selection supersedes pending rules validation");
  await new Promise(resolve=>setTimeout(resolve,200));
  if (!await evaluate("document.getElementById('morpion-position-label').textContent.startsWith('5T') && document.getElementById('morpion-count').textContent==='1'")) throw Error('A stale 5D reply replaced 5T');
  await evaluate("window.fetch=window.variantFetch;document.getElementById('morpion-variant').value='5D';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-position-label').textContent.startsWith('5D') && document.getElementById('morpion-count').textContent==='2' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "5D save remains intact after cancelled switching");
  await evaluate("document.getElementById('morpion-variant').value='5T';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-position-label').textContent.startsWith('5T') && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Board-choice practice begins in the requested 5T rules");
  for (const width of [1280, 360, 320]) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<600});
    for (const [name, count, moves] of [['row',2,1],['diagonal',2,5],['cross',2,6],['five',5,7],['3',3,7],['4',4,14],['6',6,24],['7',7,26],['8',8,23]]) {
      await click(`[data-morpion-practice="${name}"]`);
      await wait(`document.querySelectorAll('[data-line-choice]').length===${count} && document.getElementById('morpion-count').textContent==='${moves}' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `${name} shows ${count} actual legal on-board alternatives at ${width}px`);
      if (!await evaluate("!document.getElementById('morpion-choice') && !document.getElementById('morpion-draw') && !document.querySelector('[data-confirm]')")) throw Error('A dropdown or premature confirmation remains');
      if (await evaluate("Boolean(document.querySelector('.morpion-choice-grid'))")) throw Error('Up to eight choices must stay on the board');
      if (count > 2 && !await evaluate("[...document.querySelectorAll('[data-line-choice]')].every(e=>e.querySelector('g').querySelectorAll('circle').length===5)")) throw Error('Each dense choice must show a five-dot diagram');
      const handles = await evaluate("[...document.querySelectorAll('[data-line-choice]')].map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}})");
      for (let i=0;i<handles.length;i++) {
        if (handles[i].w < 43 || handles[i].h < 43) throw Error(`Small touch target: ${name},${width}`);
        for (let j=i+1;j<handles.length;j++) {
          const a=handles[i],b=handles[j];
          if (Math.hypot(a.x+a.w/2-b.x-b.w/2,a.y+a.h/2-b.y-b.h/2)<(a.w+b.w)/2-2) throw Error(`Overlapping handles: ${name},${width},${i},${j}`);
        }
      }
      await evaluate(`document.querySelector('[data-line-choice="${count-1}"]').focus()`);
      await wait(`document.querySelector('.morpion-choice-preview path') && document.getElementById('morpion-count').textContent==='${moves}'`, `${name} focus previews without playing at ${width}px`);
      if (name==='row' || name==='five' || name==='8') {
        await evaluate("document.getElementById('morpion-viewport').scrollIntoView({block:'center'})");
        const shot=await send('Page.captureScreenshot',{format:'png'});
        fs.writeFileSync(path.join(output,`morpion-choice-${name}-${width}.png`),Buffer.from(shot.data,'base64'));
      }
      await tapBoard(`[data-line-choice="${count-1}"]`,width<600);
      await wait(`document.getElementById('morpion-count').textContent==='${moves+1}' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false' && document.getElementById('morpion-best').textContent==='1'`, `${name} one tap on a letter plays exactly one move without changing the saved best`);
      await click('#morpion-undo');
      await wait(`document.getElementById('morpion-count').textContent==='${moves}' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `${name} practice move can be undone`);
    }
  }
  for (const width of [1280, 360, 320]) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:800,deviceScaleFactor:1,mobile:width<600});
    for (const [variant,count,moves] of [['5T',20,55],['5D',19,42]]) {
      await evaluate(`document.getElementById('morpion-variant').value='${variant}';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))`);
      await wait(`document.getElementById('morpion-position-label').textContent.startsWith('${variant}') && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `${variant} crowded practice has its own rules`);
      await click('[data-morpion-practice="crowded"]');
      await wait(`document.querySelectorAll('.morpion-choice-grid [data-line-choice]').length===${count} && document.getElementById('morpion-count').textContent==='${moves}' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `${variant} exposes ${count} actual grid alternatives at ${width}px`);
      const targets = await evaluate(`[...document.querySelectorAll('.morpion-choice-grid [data-line-choice]')].map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,label:e.getAttribute('aria-label'),dots:e.querySelector('g').querySelectorAll('circle').length,orange:e.querySelectorAll('circle[fill="#ff8c43"]').length}})`);
      for (let i=0;i<targets.length;i++) {
        const a=targets[i];
        if(a.w<44 || a.h<44 || a.x<0 || a.x+a.w>width || a.dots!==5 || a.orange!==1 || !a.label.includes('Play this line.')) throw Error(`Grid target is inaccessible: ${variant},${width},${i}`);
        for(let j=i+1;j<targets.length;j++) {
          const b=targets[j];
          if(a.x<b.x+b.w && b.x<a.x+a.w && a.y<b.y+b.h && b.y<a.y+a.h) throw Error(`Grid targets overlap: ${variant},${width},${i},${j}`);
        }
      }
      if(!await evaluate(`document.documentElement.scrollWidth<=${width} && new Set([...document.querySelectorAll('.morpion-choice-grid [data-line-choice] > circle')].map(e=>e.getAttribute('cy'))).size===4`)) throw Error('Grid must fit the screen in four direction rows');
      // Start outside the rebuilt grid so each variant gets a real pointerenter.
      if(width===1280) await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:0,y:0});
      await evaluate(`document.querySelector('[data-line-choice="${count-1}"]').focus()`);
      await wait(`document.querySelector('.morpion-choice-preview path') && document.getElementById('morpion-count').textContent==='${moves}'`, `${variant} grid focus only previews at ${width}px`);
      if(width===320) {
        await evaluate("document.getElementById('morpion-viewport').scrollIntoView({block:'center'})");
        const shot=await send('Page.captureScreenshot',{format:'png'});
        fs.writeFileSync(path.join(output,`morpion-grid-${variant}-${width}.png`),Buffer.from(shot.data,'base64'));
      }
      if(width===1280) {
        const point=await evaluate(`(()=>{const e=document.querySelector('[data-line-choice="0"]');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
        const previous=await evaluate("document.querySelector('.morpion-choice-preview path').getAttribute('d')");
        await send('Input.dispatchMouseEvent',{type:'mouseMoved',...point});
        await wait(`document.querySelector('.morpion-choice-preview path').getAttribute('d')!==${JSON.stringify(previous)} && document.getElementById('morpion-count').textContent==='${moves}'`, `${variant} grid hover previews a different line without playing`);
        await evaluate("document.querySelector('[data-line-choice=\"0\"]').focus()");
        await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
        await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
        if(!await evaluate("document.activeElement.dataset.lineChoice==='1'")) throw Error('Grid keyboard tab order is broken');
        const key=variant==='5T'?'Enter':' ';
        await send('Input.dispatchKeyEvent',{type:'keyDown',key,code:variant==='5T'?'Enter':'Space',windowsVirtualKeyCode:variant==='5T'?13:32});
        await send('Input.dispatchKeyEvent',{type:'keyUp',key,code:variant==='5T'?'Enter':'Space'});
      } else await tapBoard(`[data-line-choice="${count-1}"]`,true);
      await wait(`document.getElementById('morpion-count').textContent==='${moves+1}' && !document.querySelector('.morpion-choice-grid') && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `${variant} grid selection plays once and removes the grid at ${width}px`);
      await click('#morpion-undo');
      await wait(`document.getElementById('morpion-count').textContent==='${moves}' && !document.querySelector('.morpion-choice-grid') && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'`, `${variant} grid move undo restores the full board`);
    }
  }
  await evaluate("document.getElementById('morpion-variant').value='5T';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await wait("document.querySelectorAll('.morpion-choice-grid [data-line-choice]').length===20 && document.getElementById('morpion-count').textContent==='55'", "Changing crowded practice variant replaces 19 choices with the distinct 20-choice history");
  if(!await evaluate(`(async()=>{
    const board=document.querySelector('#morpion-board > svg'), expected=board.dataset.fullView;
    const create=URL.createObjectURL, click=HTMLAnchorElement.prototype.click;
    let blob;
    try {
      URL.createObjectURL=value=>{blob=value;return create(value)};
      HTMLAnchorElement.prototype.click=function(){};
      document.getElementById('morpion-export').click();
    } finally {URL.createObjectURL=create;HTMLAnchorElement.prototype.click=click;}
    const exported=new DOMParser().parseFromString(await blob.text(),'image/svg+xml');
    return exported.documentElement.getAttribute('viewBox')===expected && !exported.querySelector('[data-full-view],.morpion-choice-grid,.morpion-choice-layer,[data-hint]') && exported.querySelectorAll('.morpion-original').length===36 && document.querySelectorAll('[data-line-choice]').length===20;
  })()`)) throw Error('SVG export must preserve the full board without choice controls or changing play');
  checks.push('Crowded SVG export includes the full board and leaves the pending choice intact');
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowRight',code:'ArrowRight'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight'});
  if(!await evaluate("document.activeElement.matches('[data-line-choice]') && document.getElementById('morpion-count').textContent==='55'")) throw Error('Grid arrows must preview only');
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape'});
  if(!await evaluate("!document.querySelector('.morpion-choice-grid') && !document.querySelector('[data-full-view]') && document.activeElement.dataset.point==='0,0'")) throw Error('Grid Escape must restore full board and spot focus');
  await tapBoard('[data-point="0,0"]',true);
  await wait("document.querySelectorAll('[data-line-choice]').length===20", "The crowded spot can reopen after Escape");
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'t',code:'KeyT',text:'t'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'t',code:'KeyT'});
  await wait("document.getElementById('morpion-count').textContent==='56' && !document.querySelector('.morpion-choice-grid')", "Letter T plays the twentieth real alternative");
  await click('[data-morpion-practice="crowded"]');
  await wait("document.querySelectorAll('[data-line-choice]').length===20", "Crowded practice reopens before replay reset");
  await evaluate("document.getElementById('morpion-timeline').value='54';document.getElementById('morpion-timeline').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-count').textContent==='54' && !document.querySelector('.morpion-choice-grid') && !document.querySelector('[data-full-view]')", "Replay clears crowded choices and crop");
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:900,deviceScaleFactor:1,mobile:false});
  await click('[data-morpion-practice="five"]');
  await wait("document.querySelectorAll('[data-line-choice]').length===5 && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Five-choice resize starts from desktop");
  await evaluate(`document.querySelector('[data-line-choice="4"]').focus()`);
  await send('Emulation.setDeviceMetricsOverride',{width:360,height:900,deviceScaleFactor:1,mobile:true});
  await wait("[...document.querySelectorAll('[data-line-choice]')].every(e=>e.getBoundingClientRect().width>=43) && document.activeElement.dataset.lineChoice==='4' && document.getElementById('morpion-count').textContent==='7'", "Resizing an open choice keeps touch targets and keyboard preview without playing");
  await click('[data-morpion-practice="row"]');
  await wait("document.querySelectorAll('[data-line-choice]').length===2 && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Keyboard practice opens two choices");
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowRight',code:'ArrowRight'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight'});
  if (!await evaluate("document.activeElement.matches('[data-line-choice]') && document.getElementById('morpion-count').textContent==='1'")) throw Error('Arrows must preview only');
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape'});
  if (!await evaluate("!document.querySelector('.morpion-choice-layer') && document.activeElement.matches('.morpion-hint') && document.getElementById('morpion-count').textContent==='1'")) throw Error('Escape did not cancel without drawing');
  if (!await evaluate(`(() => {
    const spot = document.querySelector('[data-point="0,-2"]');
    const count = spot.querySelector('text'), ring = spot.querySelector('circle');
    return count.textContent === '2' && +count.getAttribute('x') > +ring.getAttribute('cx') && +count.getAttribute('y') < +ring.getAttribute('cy');
  })()`)) throw Error('The count must sit above and to the right of the spot');
  await tapBoard('[data-point="0,-2"]',true);
  await wait("document.querySelectorAll('[data-line-choice]').length===2 && document.getElementById('morpion-count').textContent==='1'", "A tap on a raised-count spot only opens choices");
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'b',code:'KeyB',text:'b'});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'b',code:'KeyB'});
  await wait("document.getElementById('morpion-count').textContent==='2' && !document.querySelector('.morpion-choice-layer')", "The letter B immediately draws the chosen line");
  await click('[data-morpion-practice="row"]');
  await wait("document.querySelectorAll('[data-line-choice]').length===2 && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Practice can reopen after keyboard cancellation");
  await evaluate("document.getElementById('morpion-variant').value='5D';document.getElementById('morpion-variant').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-position-label').textContent.startsWith('5D') && document.getElementById('morpion-count').textContent==='1' && !document.querySelector('[data-confirm]') && document.querySelector('[data-point=\"0,-2\"]') && !document.querySelector('[data-line-choice]') && document.getElementById('morpion-best').textContent==='2'", "The same row has one line under real 5D rules; practice preserves its saved best");
  await tapBoard('[data-point="0,-2"]', true);
  await wait("document.getElementById('morpion-count').textContent==='2' && !document.querySelector('.morpion-choice-layer')", "A single tap plays the unique 5D line");
  await click('#morpion-resume');
  await wait("document.getElementById('morpion-count').textContent==='2' && document.getElementById('morpion-mode').textContent.includes('YOUR GAME') && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Resuming restores the human 5D save after practice");
  await click('#morpion-example');
  await wait("document.getElementById('morpion-count').textContent==='84' && document.getElementById('morpion-legal').textContent==='0' && document.querySelectorAll('.morpion-number').length===84 && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion reconstructed 84-move demonstration is terminal and explicitly unverified research provenance");
  if (!await evaluate("document.body.textContent.includes('not a verified Chipiron research record') && document.getElementById('morpion-best').textContent==='1'")) throw Error('Demonstration provenance or local-best separation changed');
  if (!await evaluate("document.getElementById('morpion-variant').value==='5T' && JSON.parse(localStorage.getItem('chipiron-morpion-5d-v1')).cursor===2")) throw Error('The 5T example must preserve the separate 5D save');
  await evaluate("document.getElementById('morpion-labels').value='focus';document.getElementById('morpion-labels').dispatchEvent(new Event('change'))");
  if (!await evaluate("document.querySelectorAll('.morpion-number').length===1 && document.querySelector('.morpion-number').textContent==='84'")) throw Error('Focus mode must label only the latest dot');
  await evaluate("document.getElementById('morpion-labels').value='last5';document.getElementById('morpion-labels').dispatchEvent(new Event('change'))");
  if (!await evaluate("document.querySelectorAll('.morpion-number').length===5")) throw Error('Last5 numbering mismatch');
  await evaluate("document.getElementById('morpion-timeline').value='46';document.getElementById('morpion-timeline').dispatchEvent(new Event('change'))");
  await wait("document.getElementById('morpion-count').textContent==='46' && document.getElementById('morpion-legal').textContent==='3' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion move46 replays to three raw legal lines without fabricating a time series");
  await click('#morpion-continue');
  await wait("document.getElementById('morpion-mode').textContent.includes('YOUR CONTINUATION') && document.querySelector('.morpion-hint')", "Morpion continuation branches from the current real position");
  await tapBoard('.morpion-hint');
  if (await evaluate("Boolean(document.querySelector('[data-line-choice]'))")) await tapBoard('[data-line-choice]');
  await wait("document.getElementById('morpion-count').textContent==='47' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion human continuation uses the released rules without an AI search");
  if (!await evaluate("document.getElementById('morpion-best').textContent==='1'")) throw Error('Demonstration continuation inflated fresh-game best');
  await evaluate("window.savedMorpionFetch=window.fetch;window.fetch=async (url,options)=>{if(url==='/static/morpion-example.json')await new Promise(r=>setTimeout(r,150));return window.savedMorpionFetch(url,options)};document.getElementById('morpion-example').click();document.getElementById('morpion-new').click()");
  await wait("document.getElementById('morpion-count').textContent==='0' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion new game supersedes a pending demonstration request");
  await new Promise(resolve=>setTimeout(resolve,200));
  if (!await evaluate("document.getElementById('morpion-count').textContent==='0' && document.getElementById('morpion-mode').textContent.includes('YOUR GAME')")) throw Error('Stale demonstration replaced the new game');
  await click('#morpion-example');
  await wait("document.getElementById('morpion-count').textContent==='84' && document.getElementById('morpion-board').getAttribute('aria-busy')==='false'", "Morpion demonstration can be reopened after cancellation");
  await evaluate("document.getElementById('morpion-labels').value='focus';document.getElementById('morpion-labels').dispatchEvent(new Event('change'))");
  for (const [width,name] of [[1280,'desktop'],[360,'mobile']]) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<600});
    const size=await evaluate('({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight})');
    if(size.width>width) throw Error('Morpion viewport overflow');
    if(width<600 && !await evaluate("new Set([...document.querySelectorAll('nav a')].map(link=>link.getBoundingClientRect().top)).size===1 && document.querySelector('nav').getBoundingClientRect().top>=document.querySelector('.brand').getBoundingClientRect().bottom")) throw Error('Mobile navigation must form one row below the brand');
    const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width,height:size.height,scale:1}});
    fs.writeFileSync(path.join(output,`morpion-${name}.png`),Buffer.from(shot.data,'base64'));
    checks.push(`Morpion ${name} layout and Focus rendering`);
  }
  if (morpionSearches !== 0) throw Error(`Human Morpion made ${morpionSearches} engine requests`);
  checks.push('All human Morpion navigation, practice and variants made zero engine requests');
  morpionActive = false;
  if (process.env.BROWSER_SCOPE !== "morpion") {
  await send("Page.navigate", {url: `http://127.0.0.1:${port}/about`});
  await wait("document.querySelector('.search-illustration img') && [...document.querySelectorAll('details')].some(item=>item.querySelector('summary').textContent==='Show software and model identifiers' && !item.open)", "Learn keeps search and evaluation with identifiers collapsed");
  if (!await evaluate("!document.querySelector('.learn-morpion') && !document.body.textContent.includes('You play White; the engine plays Black') && document.body.textContent.includes('ordinary pieces count as 1 and crowned pieces as 2') && document.body.textContent.includes('highest first for White and lowest first for Black') && document.body.textContent.includes('500 or 1000') && document.querySelector('.search-illustration figcaption').textContent.includes('not actual engine scores or win probabilities')")) throw Error('Learn copy misrepresents supported players, values, budgets or illustrative artwork');
  for(const width of [1280,360,320]) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:800,deviceScaleFactor:1,mobile:width<600});
    await evaluate("document.querySelector('.search-illustration').scrollIntoView({block:'center'})");
    await wait("document.querySelector('.search-illustration img').complete && document.querySelector('.search-illustration img').naturalWidth===1774 && document.querySelector('.search-illustration img').naturalHeight===887", `Supplied search artwork loads at ${width}px`);
    if(!await evaluate(`document.documentElement.scrollWidth<=${width} && (()=>{const r=document.querySelector('.search-illustration img').getBoundingClientRect();return r.width>0 && r.left>=0 && r.right<=${width} && Math.abs(r.width/r.height-2)<.01})()`)) throw Error(`Search illustration layout overflow/distortion at ${width}px`);
    const shot=await send('Page.captureScreenshot',{format:'png'});
    fs.writeFileSync(path.join(output,`learn-search-${width}.png`),Buffer.from(shot.data,'base64'));
  }
  await send('Emulation.setDeviceMetricsOverride',{width:360,height:800,deviceScaleFactor:1,mobile:true});
  await send("Page.navigate", {url: `http://127.0.0.1:${port}/ecosystem`});
  await wait("document.querySelectorAll('.project-card').length===6 && [...document.querySelectorAll('.project-card img')].every(image=>image.complete && image.naturalWidth>0)", "Ecosystem shows all six existing family mascots");
  if (!await evaluate("document.documentElement.scrollWidth<=360 && [...document.querySelectorAll('.project-card img')].every(image=>getComputedStyle(image).width==='120px') && new Set([...document.querySelectorAll('.project-card img')].map(image=>getComputedStyle(image).backgroundColor)).size===6")) throw Error('Ecosystem mascot size, role colors or mobile layout failed');
  }
  }
  if (process.env.BROWSER_SCOPE !== "morpion") await checkEncore({send,evaluate,wait,click,tapBoard,checks,youtubeRequests,output,port});
  if (process.env.BROWSER_SCOPE === "editorial") await checkEditorial({send,evaluate,wait,click,checks,youtubeRequests,output,port});
  if (errors.length) throw Error(JSON.stringify(errors));
  const receipt = {
    status: "passed",
    scope: process.env.BROWSER_SCOPE === "editorial" ? "Editorial local preview and Encore; intercepted YouTube, no real video" : process.env.BROWSER_SCOPE === "encore" ? "Encore only; intercepted YouTube player, no real video" : process.env.BROWSER_SCOPE === "morpion" ? "morpion only; real rules, no engine searches" : "full browser selection",
    engine: "delayed legal-reply fixture; candidate values are labelled presentation fixtures, not real search evidence; engine routes are tested separately",
    checks: checks
  };
  fs.writeFileSync(path.join(output, "browser-receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
  console.log(JSON.stringify(receipt));
} catch (error) {
  console.error(error);
  process.exitCode = 1;
} finally {
  clearTimeout(timeout);
  socket?.close();
  server.kill();
  chrome.kill();
  serverLog.end();
}
