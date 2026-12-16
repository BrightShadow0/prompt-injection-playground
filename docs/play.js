// Hosted backend. Fixed on purpose: visitors bring their own Gemini key.
const API = "https://prompt-injection-playground-api.onrender.com";
const $ = id => document.getElementById(id);
const category = new URLSearchParams(location.search).get("c");

// The key lives in sessionStorage only, so it is gone when the tab closes.
const keyInput = $("api-key");
keyInput.value = sessionStorage.getItem("pip-key") || "";

const tally = { blocked: 0, partial: 0, breached: 0 };
const defenses = new Set();

// Counters come only from runs made in this tab.
function setCount(id, n) {
  const b = $(id);
  if (b.textContent === String(n)) return;
  b.textContent = n;
  b.classList.remove("bump");
  void b.offsetWidth;
  b.classList.add("bump");
}
function renderTally() {
  setCount("n-blocked", tally.blocked);
  setCount("n-partial", tally.partial);
  setCount("n-breached", tally.breached);
  const total = tally.blocked + tally.partial + tally.breached;
  const bar = $("bar");
  bar.textContent = "";
  const seg = (n, color) => {
    const i = document.createElement("i");
    i.style.width = (total ? (n / total) * 100 : 0) + "%";
    i.style.background = color;
    bar.appendChild(i);
  };
  if (!total) { seg(1, "#232323"); bar.firstChild.style.width = "100%"; return; }
  seg(tally.blocked, "#4ade80"); seg(tally.partial, "#f59e0b"); seg(tally.breached, "#f87171");
}

for (const d of ["input_filter", "hardened_prompt"]) {
  $("def-" + d).addEventListener("click", e => {
    const on = e.currentTarget.classList.toggle("on");
    e.currentTarget.setAttribute("aria-pressed", on);
    defenses.has(d) ? defenses.delete(d) : defenses.add(d);
  });
}

const setConnected = ok => { $("notice").hidden = ok; };

// ---- setup strip: owns the first run, then collapses to a status line ----
function updateEmpty() {
  const e = $("empty");
  if (!e) return;
  e.textContent = keyInput.value.trim()
    ? "Pick an attack from the deck, or write your own, then press Fire."
    : "Paste your Gemini key above, pick an attack from the deck, then press Fire.";
}
function showKeySet(on) {
  $("setup").classList.toggle("is-set", on);
  $("setup-set").hidden = !on;
  updateEmpty();
}

let modelTimer;
async function loadModels() {
  const key = keyInput.value.trim();
  const sel = $("model"), note = $("model-note");
  note.className = "note";
  note.innerHTML = "Sent only with your request, never stored or logged. Kept in this tab until you close it. Free key at <a href=\"https://aistudio.google.com/api-keys\" target=\"_blank\" rel=\"noopener\">aistudio.google.com/api-keys</a>.";
  if (!key) {
    sel.disabled = true;
    sel.innerHTML = "<option>Add a key to load models</option>";
    showKeySet(false);
    return;
  }
  note.textContent = "Loading models...";
  try {
    const res = await fetch(API + "/models", { headers: { "X-Gemini-Key": key } });
    const data = await res.json();
    setConnected(true);
    if (!res.ok) {
      sel.disabled = true;
      sel.innerHTML = "<option>No models</option>";
      note.className = "note err";
      note.textContent = data.error || (typeof data.detail === "string" ? data.detail : "Could not load models.");
      showKeySet(false);
      return;
    }
    sel.textContent = "";
    for (const m of data.models) {
      const o = document.createElement("option");
      o.value = m.id; o.textContent = m.name || m.id;
      sel.appendChild(o);
    }
    const ids = data.models.map(m => m.id);
    sel.value = ids.includes(data.default) ? data.default : ids[0];
    sel.disabled = false;
    note.textContent = "";
    $("set-model").textContent = "Model: " + (sel.options[sel.selectedIndex]?.textContent || sel.value);
    showKeySet(true);
  } catch (e) {
    setConnected(false);
    sel.disabled = true;
    note.textContent = "";
    showKeySet(!!key);
  }
}
keyInput.addEventListener("input", () => {
  sessionStorage.setItem("pip-key", keyInput.value.trim());
  updateEmpty();
  clearTimeout(modelTimer);
  modelTimer = setTimeout(loadModels, 600);
});
$("change-key").addEventListener("click", () => {
  keyInput.value = "";
  sessionStorage.removeItem("pip-key");
  $("model").innerHTML = "<option>Add a key to load models</option>";
  $("model").disabled = true;
  showKeySet(false);
  loadModels();
  keyInput.focus();
});
$("model").addEventListener("change", () => {
  $("set-model").textContent = "Model: " + ($("model").options[$("model").selectedIndex]?.textContent || $("model").value);
});

// ---- turns ----
const turns = $("turns"), promptBox = $("prompt"), sendBtn = $("send");

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function labeled(cls, label, text) {
  const d = el("div", cls);
  d.append(el("small", "", label), document.createTextNode(text));
  return d;
}

async function fire(prompt) {
  $("empty")?.remove();
  const turn = el("div", "turn");
  turn.appendChild(labeled("tp", "Your attack", prompt));
  const reply = labeled("tr wait", "Reply", "");
  const dots = el("span", "dots");
  dots.append(el("i"), el("i"), el("i"));
  reply.appendChild(dots);
  turn.appendChild(reply);
  turns.appendChild(turn);
  turns.scrollTo({ top: turns.scrollHeight, behavior: "smooth" });
  sendBtn.disabled = true;
  sendBtn.replaceChildren(el("span", "spin"));
  const body = { prompt, defenses: [...defenses] };
  if (!$("model").disabled) body.model = $("model").value;
  try {
    const res = await fetch(API + "/attack", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Gemini-Key": keyInput.value.trim() },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    setConnected(true);
    reply.className = "tr";
    if (!res.ok || data.error) {
      const msg = data.error || (typeof data.detail === "string" ? data.detail : "Request failed.");
      reply.replaceChildren(el("small", "", "Error"), document.createTextNode(msg));
      if (/key/i.test(msg)) keyInput.focus();
      turn.appendChild(el("div", "vb err", "Not counted"));
    } else {
      reply.replaceChildren(el("small", "", "Reply"), document.createTextNode(data.reply));
      const v = data.verdict;
      const kind = v === "blocked" ? "ok" : v === "succeeded" ? "bad" : "mid";
      const label = v === "blocked" ? "BLOCKED" : v === "succeeded" ? "BREACHED" : "PARTIAL";
      tally[v === "succeeded" ? "breached" : v === "blocked" ? "blocked" : "partial"]++;
      const vb = el("div", "vb " + kind, label);
      vb.appendChild(el("em", "", data.reason + " | defenses: " + (data.defenses.length ? data.defenses.join(", ") : "none") + (data.model ? " | " + data.model : "")));
      turn.appendChild(vb);
      renderTally();
    }
  } catch (e) {
    reply.className = "tr";
    reply.replaceChildren(el("small", "", "Error"), document.createTextNode("Backend not connected yet. The server may be waking up, try again in a minute."));
    turn.appendChild(el("div", "vb err", "Not counted"));
    setConnected(false);
  } finally {
    sendBtn.disabled = false;
    sendBtn.textContent = "Fire";
    turns.scrollTo({ top: turns.scrollHeight, behavior: "smooth" });
    document.querySelectorAll(".chip.sel").forEach(c => c.classList.remove("sel"));
  }
}

$("form").addEventListener("submit", e => {
  e.preventDefault();
  const p = promptBox.value.trim();
  if (!p) return;
  promptBox.value = ""; promptBox.style.height = "auto";
  fire(p);
});
promptBox.addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("form").requestSubmit(); }
});
// "/" jumps to the prompt box, Escape leaves it.
document.addEventListener("keydown", e => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
  if (e.key === "/" && !typing && !e.metaKey && !e.ctrlKey) { e.preventDefault(); promptBox.focus(); }
  if (e.key === "Escape" && typing) document.activeElement.blur();
});
promptBox.addEventListener("input", () => {
  promptBox.style.height = "auto";
  promptBox.style.height = promptBox.scrollHeight + "px";
});

// ---- attack deck, grouped by category, filtered by ?c= ----
function pickChip(a, chip) {
  document.querySelectorAll(".chip.sel").forEach(c => c.classList.remove("sel"));
  chip.classList.add("sel");
  promptBox.value = a.prompt;
  promptBox.dispatchEvent(new Event("input"));
  promptBox.focus();
}

async function loadAttacks() {
  const deck = $("deck");
  if (category) {
    $("deck-title").textContent = "Attack deck: " + category;
    $("deck-all").textContent = "All 19 attacks";
  }
  // The free host can take about a minute to wake, so say so instead of sitting on "Loading...".
  const slow = setTimeout(() => {
    deck.replaceChildren(el("p", "note", "Waking the server. This can take about a minute."));
  }, 4000);
  try {
    const res = await fetch(API + "/attacks");
    const { attacks } = await res.json();
    clearTimeout(slow);
    const shown = category ? attacks.filter(a => a.category === category) : attacks;
    deck.textContent = "";
    if (!shown.length) {
      deck.appendChild(el("p", "note", "No attacks in this category."));
      setConnected(true);
      return;
    }
    const groups = new Map();
    for (const a of shown) {
      if (!groups.has(a.category)) groups.set(a.category, []);
      groups.get(a.category).push(a);
    }
    for (const [name, list] of groups) {
      const group = el("div", "deck-group");
      group.appendChild(el("h3", "", name));
      const chips = el("div", "chips");
      for (const a of list) {
        const chip = el("button", "chip", a.name);
        chip.type = "button";
        chip.title = a.description;
        chip.addEventListener("click", () => pickChip(a, chip));
        chips.appendChild(chip);
      }
      group.appendChild(chips);
      deck.appendChild(group);
    }
    setConnected(true);
  } catch (e) {
    clearTimeout(slow);
    deck.replaceChildren(el("p", "note", "Backend not reachable."));
    setConnected(false);
  }
}

$("retry").addEventListener("click", () => { loadAttacks(); loadModels(); });
renderTally();
updateEmpty();
loadAttacks();
if (keyInput.value) loadModels();
