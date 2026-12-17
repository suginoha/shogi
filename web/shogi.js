const byId = (id) => document.getElementById(id);
const board = byId("board");
const status = byId("status");
const modeSetting = byId("mode");
const sideSetting = byId("side");
const preset = byId("preset");
const showAttacks = byId("show-attacks");
const moveDialog = byId("move-choice-dialog");
const resign = byId("resign-dialog");
const files = "９８７６５４３２１";
const ranks = "一二三四五六七八九";
const sideName = ["先手", "後手"];
const sideMark = ["▲", "△"];
const headingNames = {U: "上", R: "右", D: "下", L: "左"};
const headingArrows = {U: "↑", R: "→", D: "↓", L: "←"};
const oppositeHeading = {U: "D", R: "L", D: "U", L: "R"};
const results = {
  mate: "詰み",
  king_capture: "玉を取った",
  no_legal_move: "合法手なし",
  perpetual_check: "連続王手の千日手",
  repetition: "千日手",
  declaration: "入玉宣言",
  move_limit: "持将棋",
  resign: "投了",
};

let game;
let human = 0;
const seats = new Map();
let pending = false;
let aiFailed = false;
let selection = null;
let choices = [];
let focusSquare = 76;
let metrics;
let replay = null;
let replayTimer = null;
let renderedRecord;

function order(values, flipped) {
  return flipped ? [...values].reverse() : values;
}

function squareIndex(usi) {
  return (usi.charCodeAt(1) - 97) * 9 + 9 - Number(usi[0]);
}

function usiSquare(index) {
  return `${9 - index % 9}${String.fromCharCode(97 + Math.floor(index / 9))}`;
}

function usi(move) {
  if (move.drop) {
    const heading = move.orientation ? `@${move.orientation}` : "";
    return `${move.drop}*${usiSquare(move.target)}${heading}`;
  }
  const suffix = move.promote === true ? "+" : (move.promote || "");
  return usiSquare(move.source) + usiSquare(move.target) + suffix;
}

function visibleHeading(heading) {
  return human === 1 ? oppositeHeading[heading] : heading;
}

function cellName(index) {
  return files[index % 9] + ranks[Math.floor(index / 9)];
}

function shownBoard() {
  return replay ? replay.frames[replay.ply] : game;
}

function shownPly() {
  return replay?.ply ?? game.record.length;
}

function historyMoves() {
  return game.record.map((entry) => entry.usi);
}

function canPlay() {
  return game && !game.result && !pending && (human === "local" || game.turn === human);
}

function availableMoves() {
  if (!selection || !canPlay()) return [];
  if ("drop" in selection) return game.moves.filter((move) => move.drop === selection.drop);
  return game.moves.filter((move) => move.source === selection.square);
}

function renderHand(container, side, position) {
  container.replaceChildren();
  container.classList.toggle("active", !game.result && game.turn === side);
  const owner = document.createElement("span");
  const player = human === "local" ? "" : side === human ? " / あなた" : " / AI";
  owner.className = "hand-owner";
  owner.textContent = `${sideMark[side]} ${sideName[side]}${player}`;
  container.append(owner);
  const hand = position.hands[side];
  const held = Object.entries(hand ?? {}).filter(([, count]) => count > 0);
  if (!held.length) {
    const empty = document.createElement("span");
    empty.className = "hand-empty";
    empty.textContent = hand === null ? "持ち駒は非公開" : "持ち駒なし";
    container.append(empty);
  }
  for (const [kind, count] of held) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "hand-piece";
    const selected = side === position.turn && selection?.drop === kind;
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-pressed", String(selected));
    button.setAttribute("aria-label", `${sideName[side]}の持ち駒 ${game.pieces[kind]} ${count}枚`);
    button.disabled = side !== position.turn || !canPlay();
    button.append(game.pieces[kind]);
    const quantity = document.createElement("small");
    quantity.textContent = `×${count}`;
    button.append(quantity);
    button.addEventListener("click", () => {
      selection = selected ? null : {drop: kind};
      render();
      container.querySelector(`[data-kind="${kind}"]`)?.focus();
    });
    button.dataset.kind = kind;
    container.append(button);
  }
}

function renderBoard() {
  const position = shownBoard();
  const flipped = human === 1;
  const ownBottom = flipped ? 1 : 0;
  renderHand(byId("top-hand"), 1 - ownBottom, position);
  renderHand(byId("bottom-hand"), ownBottom, position);
  for (const [id, labels] of [["files", files], ["ranks", ranks]]) {
    byId(id).replaceChildren(...order([...labels], flipped).map((label) => {
      const element = document.createElement("span");
      element.textContent = label;
      return element;
    }));
  }
  const targets = new Set(availableMoves().map((move) => move.target));
  const attacks = new Set(showAttacks.checked ? position.board[selection?.square]?.attacks : []);
  const last = game.record[shownPly() - 1]?.usi;
  const previous = new Set(last ? [squareIndex(last.slice(2, 4))] : []);
  if (last && last[1] !== "*") previous.add(squareIndex(last.slice(0, 2)));

  const focused = board.contains(document.activeElement);
  const forest = new Set(game.forest);
  const tideRanks = new Set(game.mode === "shiome" ? game.boostedRanks : []);
  const guarding = new Set(position.guarding);
  const litSquares = position.visible ? new Set(position.visible) : null;
  const cells = order(position.board.map((_, index) => index), flipped).map((index, visualIndex) => {
    const cell = document.createElement("button");
    cell.type = "button";
    cell.className = "square";
    cell.dataset.square = index;
    cell.tabIndex = index === focusSquare ? 0 : -1;
    const piece = position.board[index];
    const heading = piece?.facing ? visibleHeading(piece.facing) : null;
    const unlit = litSquares !== null && !litSquares.has(index);
    const selected = selection?.square === index;
    const target = targets.has(index);
    const attacked = attacks.has(index);
    const onTide = tideRanks.has(Math.floor(index / 9) + 1);
    cell.classList.toggle("occupied", Boolean(piece));
    cell.classList.toggle("selected", selected);
    cell.classList.toggle("target", target);
    cell.classList.toggle("attack", attacked);
    cell.classList.toggle("last", previous.has(index));
    cell.classList.toggle("checked", position.check === index);
    cell.classList.toggle("star", [20, 23, 47, 50].includes(visualIndex));
    cell.classList.toggle("forest", forest.has(index));
    cell.classList.toggle("tide", onTide);
    cell.classList.toggle("unlit", unlit);
    cell.setAttribute("aria-pressed", String(selected));
    cell.setAttribute("aria-label", [
      cellName(index),
      piece ? sideName[piece.side] + (piece.kind === "+H" && game.mode === "kintsugi" ? "横銀" : game.pieces[piece.kind])
        : unlit ? "見えないマス" : "空き",
      forest.has(index) ? "森" : "",
      onTide ? "潮目" : "",
      guarding.has(index) ? "玉の隣で利きが広がる" : "",
      heading ? `${headingNames[heading]}向き` : "",
      target ? "着手可能" : "",
      attacked ? "利きあり" : "",
    ].filter(Boolean).join("、"));
    if (piece) {
      const tile = document.createElement("span");
      tile.className = "piece";
      tile.classList.toggle("opponent", piece.side !== ownBottom);
      tile.classList.toggle("promoted", piece.kind.startsWith("+"));
      tile.classList.toggle("guarding", guarding.has(index));
      tile.dataset.kind = piece.kind;
      tile.textContent = game.pieces[piece.kind];
      cell.append(tile);
      if (heading) {
        const arrow = document.createElement("span");
        arrow.className = "gear-heading";
        arrow.setAttribute("aria-hidden", "true");
        arrow.textContent = headingArrows[heading];
        cell.append(arrow);
      }
    }
    return cell;
  });
  board.replaceChildren(...cells);
  if (focused) board.querySelector(`[data-square="${focusSquare}"]`)?.focus({preventScroll: true});
}

function syncSettings() {
  const localOnly = !game.aiModes.includes(modeSetting.value);
  sideSetting.querySelector('[value="local"]').disabled = game.fogModes.includes(modeSetting.value);
  modeSetting.disabled = pending;
  sideSetting.disabled = pending || localOnly;
  preset.disabled = pending || localOnly || sideSetting.value === "local";
}

function resumable() {
  return game.result && (shownPly() < game.record.length || ["resign", "declaration"].includes(game.result.reason));
}

function renderRecord() {
  const ply = shownPly();
  const total = game.record.length;
  byId("replay").hidden = !game.result;
  byId("replay-count").textContent = `${ply} / ${total} 手`;
  byId("replay-first").disabled = byId("replay-prev").disabled = pending || ply === 0;
  byId("replay-next").disabled = byId("replay-last").disabled = pending || ply === total;
  byId("replay-play").disabled = pending || total === 0;
  byId("replay-play").textContent = replayTimer === null ? "自動再生" : "一時停止";
  byId("resume").disabled = pending || !resumable();
  const resumeNote = resumable()
    ? "再開すると、この局面より後の指し手が消えます。"
    : "前の局面に戻ると、そこから対局を再開できます。";
  byId("resume-note").textContent = game.fog && game.visible === null
    ? `${resumeNote} 対局を再開すると、自分の駒の利きの範囲だけが見えます。`
    : resumeNote;
  byId("empty-record").hidden = total !== 0;

  const list = byId("record");
  if (renderedRecord !== game.record) {
    renderedRecord = game.record;
    list.replaceChildren(...game.record.map(({label, usi: move}, index) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      const number = document.createElement("span");
      number.className = "move-number";
      number.textContent = index + 1;
      button.type = "button";
      button.className = "record-move";
      button.dataset.ply = index + 1;
      button.append(number, `${sideMark[index % 2]} ${label}`);
      item.title = move ?? "";
      item.append(button);
      return item;
    }));
    list.scrollTop = list.scrollHeight;
  }
  for (const button of list.querySelectorAll(".record-move")) {
    button.disabled = !game.result || pending;
    if (game.result && Number(button.dataset.ply) === ply) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
  }
}

function render() {
  if (!game) return;
  document.body.dataset.mode = game.mode;
  renderBoard();
  const modeName = game.modes[game.mode];
  byId("engine-name").textContent = human !== "local" ? game.engineLabel
    : `${modeName}・二人対局`;
  byId("star-rule").hidden = game.mode !== "hoshiwatari";
  byId("forest-rule").hidden = game.mode !== "morinokyo";
  byId("tide-rule").hidden = game.mode !== "shiome";
  byId("shield-rule").hidden = game.mode !== "shirasagijo";
  byId("kintsugi-rule").hidden = game.mode !== "kintsugi";
  byId("gear-rule").hidden = game.mode !== "karakuri";
  byId("lantern-rule").hidden = !game.fog;
  const position = shownBoard();
  const reviewing = shownPly() < game.record.length;
  let message = `${sideMark[position.turn]} ${sideName[position.turn]}の手番`;
  if (reviewing) {
    message = `再生中 · ${message}${position.check === null ? "" : "・王手"}`;
  } else if (game.result) {
    const verdict = game.result.winner === null ? "指し直し" : `${sideName[game.result.winner]}の勝ち`;
    message = `${verdict}（${results[game.result.reason]}）`;
  } else if (human !== "local" && game.turn !== human) {
    message = aiFailed ? "AIの着手を再試行できます" : "AIが思考中…";
  } else if (game.check !== null) {
    message += "・王手";
  }
  status.textContent = message;
  byId("move-count").textContent = `${shownPly()} 手`;
  byId("engine-stats").hidden = reviewing || !(metrics?.book || metrics?.nodes);
  if (metrics?.book) {
    byId("engine-stats").textContent = `定跡案 · ${metrics.book}`;
  } else if (metrics?.nodes) {
    byId("engine-stats").textContent = `直前のAI着手 · 深さ ${metrics.depth} / ${metrics.nodes.toLocaleString("ja-JP")} 局面`;
  }
  byId("new-game").disabled = pending;
  syncSettings();
  byId("retry").hidden = !aiFailed;
  byId("retry").disabled = pending;
  byId("resign").disabled = !canPlay();
  byId("declare").hidden = !game.declare;
  byId("declare").disabled = !canPlay();
  renderRecord();
}

function displayError(message) {
  const error = byId("error");
  error.hidden = !message;
  error.textContent = message ?? "";
}

const worker = new Worker("ai-worker.js");

// runTurn と seekReplay は同時に１件だけリクエストを送る。
function browserRequest(payload) {
  return new Promise((resolve, reject) => {
    worker.onmessage = ({data}) => data.error ? reject(new Error(data.error)) : resolve(data);
    worker.onerror = () => reject(new Error("対局の読み込みに失敗しました。再読み込みしてください。"));
    worker.postMessage(payload);
  });
}

async function request(action, extra = {}, history = historyMoves(), mode = game.mode) {
  const payload = {action, mode};
  if (game.fogModes.includes(mode)) {
    if (mode === game.mode && action !== "new") {
      payload.session = game.session;
      payload.revision = game.revision;
    }
  } else {
    payload.history = history;
  }
  return browserRequest({...payload, ...extra});
}

function saveGame() {
  if (game.fog) return;
  try {
    const ending = game.result?.reason;
    const saved = game.fog ? {session: game.session, human, preset: preset.value}
      : {moves: historyMoves(), human, preset: preset.value, ending};
    sessionStorage.setItem(`shogi:${game.mode}`, JSON.stringify(saved));
  } catch {
    // 保存できないブラウザでも、開いたタブ内では対局と再生を続けられる。
  }
}

async function runTurn(work) {
  if (pending) return;
  pending = true;
  aiFailed = false;
  selection = null;
  displayError();
  render();
  try {
    await work();
    saveGame();
    if (!game.result && human !== "local" && game.turn !== human) {
      render();
      game = await request("ai", {preset: preset.value});
      metrics = game.metrics;
      saveGame();
    }
  } catch (error) {
    aiFailed = human !== "local" && game.turn !== human && !game.result;
    displayError(error.message);
  } finally {
    pending = false;
    render();
  }
}

function act(action, extra) {
  return runTurn(async () => {
    game = await request(action, extra);
    if (action === "ai") metrics = game.metrics;
  });
}

function pauseReplay() {
  if (replayTimer !== null) clearInterval(replayTimer);
  replayTimer = null;
}

async function seekReplay(ply, autoplay = false) {
  if (!game.result || pending) return;
  pauseReplay();
  const total = game.record.length;
  if (!replay) {
    pending = true;
    displayError();
    render();
    try {
      const {frames} = await request("replay");
      replay = {frames, ply: total};
    } catch (error) {
      displayError(error.message);
    } finally {
      pending = false;
      if (!replay) render();
    }
    if (!replay) return;
  }
  replay.ply = Math.max(0, Math.min(ply, total));
  selection = null;
  if (autoplay && replay.ply < total) {
    replayTimer = setInterval(() => {
      replay.ply += 1;
      selection = null;
      if (replay.ply === total) pauseReplay();
      render();
    }, 650);
  }
  render();
}

byId("replay-first").addEventListener("click", () => seekReplay(0));
byId("replay-prev").addEventListener("click", () => seekReplay(shownPly() - 1));
byId("replay-next").addEventListener("click", () => seekReplay(shownPly() + 1));
byId("replay-last").addEventListener("click", () => seekReplay(game.record.length));
byId("replay-play").addEventListener("click", () => {
  if (replayTimer !== null) {
    pauseReplay();
    render();
  } else {
    const ply = shownPly() === game.record.length ? 0 : shownPly();
    seekReplay(ply, true);
  }
});
byId("record").addEventListener("click", (event) => {
  const button = event.target.closest("[data-ply]");
  if (button) seekReplay(Number(button.dataset.ply));
});
byId("resume").addEventListener("click", () => {
  if (!resumable() || pending) return;
  const ply = shownPly();
  pauseReplay();
  runTurn(async () => {
    const resumed = game.fog ? await request("resume", {ply}) : await request("position", {}, historyMoves().slice(0, ply));
    if (resumed.result) throw new Error("対局を続けられる局面を選んでください。");
    game = resumed;
    replay = null;
    metrics = null;
    modeSetting.value = game.mode;
    sideSetting.value = String(human);
  });
});

function showMoveChoices(moves, title, describe, stacked = false) {
  choices = moves;
  const options = byId("move-choice-options");
  byId("move-choice-title").textContent = title;
  options.classList.toggle("stacked-choices", stacked);
  options.replaceChildren(...moves.map((move, index) => {
    const button = document.createElement("button");
    button.type = "submit";
    button.value = String(index);
    if (index === 0) {
      button.autofocus = true;
      button.className = "primary";
    }
    button.textContent = describe(move);
    return button;
  }));
  const cancel = document.createElement("button");
  cancel.type = "submit";
  cancel.value = "cancel";
  cancel.textContent = "取消";
  options.append(cancel);
  moveDialog.returnValue = "cancel";
  moveDialog.showModal();
}

function showOrientation(moves) {
  const headings = ["U", "R", "D", "L"];
  const arranged = [...moves].sort((a, b) =>
    headings.indexOf(visibleHeading(a.orientation)) - headings.indexOf(visibleHeading(b.orientation))
  );
  showMoveChoices(arranged, "歯車の向きを選ぶ", (move) => {
    const heading = visibleHeading(move.orientation);
    return `${headingArrows[heading]} ${headingNames[heading]}向き`;
  });
}

function showPromotion(moves) {
  const promoted = moves.filter((move) => move.promote);
  const multipleForms = promoted.length > 1;
  const title = multipleForms ? "成り方を選ぶ" : "駒を成りますか？";
  showMoveChoices([...promoted, ...moves.filter((move) => !move.promote)], title, (move) => {
    if (!move.promote) return "成らない";
    if (!multipleForms) return "成る";
    if (game.mode === "kintsugi") {
      return move.promote === true ? "全に成る · 金と同じ動き" : "横銀に成る · 前に１マス、横に走る";
    }
    const form = move.promote === true ? "+" + game.board[move.source].kind : move.promote;
    return `${game.pieces[form]}に成る`;
  }, multipleForms);
}

board.addEventListener("click", (event) => {
  const button = event.target.closest("[data-square]");
  if (!button || !game || pending) return;
  const square = Number(button.dataset.square);
  focusSquare = square;
  const matching = availableMoves().filter((move) => move.target === square);
  if (matching[0]?.orientation) {
    showOrientation(matching);
  } else if (matching.length > 1) {
    showPromotion(matching);
  } else if (matching.length === 1) {
    act("move", {move: usi(matching[0])});
  } else {
    const position = shownBoard();
    const piece = position.board[square];
    const selectable = piece && (showAttacks.checked || (canPlay() && piece.side === position.turn));
    selection = selectable && selection?.square !== square ? {square} : null;
    render();
  }
});

board.addEventListener("keydown", (event) => {
  const direction = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -9, ArrowDown: 9}[event.key];
  if (!direction || !event.target.matches("[data-square]")) return;
  event.preventDefault();
  const current = Number(event.target.dataset.square);
  const delta = human === 1 ? -direction : direction;
  const next = current + delta;
  if (next < 0 || next > 80 || (Math.abs(delta) === 1 && Math.floor(current / 9) !== Math.floor(next / 9))) return;
  const target = board.querySelector(`[data-square="${next}"]`);
  event.target.tabIndex = -1;
  target.tabIndex = 0;
  focusSquare = next;
  target.focus();
});

moveDialog.addEventListener("close", () => {
  const move = choices[Number(moveDialog.returnValue)];
  choices = [];
  if (move && canPlay()) act("move", {move: usi(move)});
});
byId("resign").addEventListener("click", () => {
  resign.returnValue = "cancel";
  resign.showModal();
});
resign.addEventListener("close", () => {
  if (resign.returnValue === "resign" && canPlay()) act("resign");
});
byId("declare").addEventListener("click", () => act("declare"));
byId("retry").addEventListener("click", () => act("ai", {preset: preset.value}));
showAttacks.addEventListener("change", render);
modeSetting.addEventListener("change", () => {
  const mode = modeSetting.value;
  sideSetting.value = game.aiModes.includes(mode) ? (seats.get(mode) ?? "0") : "local";
  if (game.fogModes.includes(mode) && sideSetting.value === "local") sideSetting.value = "0";
  syncSettings();
});
sideSetting.addEventListener("change", () => {
  seats.set(modeSetting.value, sideSetting.value);
  syncSettings();
});

byId("new-game").addEventListener("click", () => {
  if (!game || pending) return;
  const selectedSide = sideSetting.value;
  const selectedMode = modeSetting.value;
  pauseReplay();
  runTurn(async () => {
    if (game.fogModes.includes(selectedMode)) {
      game = await request("new", {human: Number(selectedSide)}, [], selectedMode);
    } else {
      game = await request("position", {}, [], selectedMode);
    }
    replay = null;
    human = game.fog ? game.human : game.engine && selectedSide !== "local" ? Number(selectedSide) : "local";
    sideSetting.value = String(human);
    focusSquare = human === 1 ? 4 : 76;
    metrics = null;
    const url = new URL(location.href);
    if (game.mode !== "custom") url.searchParams.set("mode", game.mode);
    else url.searchParams.delete("mode");
    window.history.replaceState(null, "", url);
  });
});

try {
  const requestedMode = new URLSearchParams(location.search).get("mode");
  status.textContent = "対局用のプログラムを読み込んでいます…";
  game = await browserRequest({action: "position", mode: requestedMode});
  if (game.mode !== requestedMode) location.replace("../");
  byId("lantern-rule").append(" 一覧への移動や再読み込みで対局は終了します。");
  for (const [mode, name] of Object.entries(game.modes)) {
    modeSetting.add(new Option(name, mode));
  }
  modeSetting.value = game.mode;
  byId("mode-label").hidden = modeSetting.options.length === 1;
  byId("back-label").hidden = game.mode === "custom";
  try {
    const saved = JSON.parse(sessionStorage.getItem(`shogi:${game.mode}`));
    if (!game.fog && saved && Array.isArray(saved.moves) && ["local", 0, 1].includes(saved.human)) {
      const action = ["resign", "declaration"].includes(saved.ending)
        ? (saved.ending === "resign" ? "resign" : "declare") : "position";
      game = await request(action, {}, saved.moves);
      human = saved.human;
      if (Array.from(preset.options).some((option) => option.value === saved.preset)) preset.value = saved.preset;
    }
  } catch {
    displayError("保存された棋譜を読み込めなかったため、初期局面を表示しています。");
  }
  if (game.fog) human = game.human;
  sideSetting.value = String(human);
  seats.set(game.mode, sideSetting.value);
  focusSquare = human === 1 ? 4 : 76;
  render();
  if (!game.result && human !== "local" && game.turn !== human) act("ai", {preset: preset.value});
} catch (error) {
  status.textContent = "盤面を読み込めませんでした";
  displayError(error.message);
}
