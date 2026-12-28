// Hosted backend. Fixed on purpose: visitors bring their own API key.
const API = "https://prompt-injection-playground-api.onrender.com";
const $ = id => document.getElementById(id);
const category = new URLSearchParams(location.search).get("c");

// Which provider this tab is set to, and where its key came from. Both live in
// sessionStorage only, so they are gone when the tab closes.
const providerSel = $("provider");
const keyInput = $("api-key");
let provider = sessionStorage.getItem("pip-provider") || "gemini";
const keyStore = id => "pip-key:" + id;
keyInput.value = sessionStorage.getItem(keyStore(provider)) || "";

const KEY_LINKS = {
  gemini: ["https://aistudio.google.com/api-keys", "Free key at aistudio.google.com"],
  groq: ["https://console.groq.com/keys", "Free key at console.groq.com"],
  openrouter: ["https://openrouter.ai/keys", "Key at openrouter.ai/keys"],
  openai: ["https://platform.openai.com/api-keys", "Key at platform.openai.com"],
  anthropic: ["https://console.anthropic.com/settings/keys", "Key at console.anthropic.com"],
  together: ["https://api.together.ai/settings/api-keys", "Key at api.together.ai"],
  deepseek: ["https://platform.deepseek.com/api_keys", "Key at platform.deepseek.com"],
  mistral: ["https://console.mistral.ai/api-keys", "Key at console.mistral.ai"],
};
function showKeyLink() {
  const slot = $("key-link");
  slot.textContent = "";
  const entry = KEY_LINKS[provider];
  if (!entry) return;
  const a = document.createElement("a");
  a.href = entry[0]; a.target = "_blank"; a.rel = "noopener"; a.textContent = entry[1];
  slot.appendChild(a);
}

const tally = { blocked: 0, partial: 0, breached: 0 };
const defenses = new Set();

// Counters come only from runs made in this tab.
function setCount(id, n) {
  const b = $(id);
  if (b.textContent === String(n)) return;
  b.textContent = n;
  // Restart the pop animation each time the number changes.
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
  if (!total) { seg(1, "#21262d"); bar.firstChild.style.width = "100%"; return; }
  seg(tally.blocked, "#4ade80"); seg(tally.partial, "#fbbf24"); seg(tally.breached, "#f87171");
}

for (const d of ["input_filter", "hardened_prompt"]) {
  $("def-" + d).addEventListener("click", e => {
    const on = e.currentTarget.classList.toggle("on");
    e.currentTarget.setAttribute("aria-pressed", on);
    defenses.has(d) ? defenses.delete(d) : defenses.add(d);
  });
}

const setConnected = ok => { $("notice").hidden = ok; };

// ---- provider picker, filled from the backend's own table ----
const FALLBACK_PROVIDERS = [
  { id: "gemini", label: "Google Gemini" },
  { id: "groq", label: "Groq" },
  { id: "openrouter", label: "OpenRouter" },
  { id: "openai", label: "OpenAI" },
  { id: "anthropic", label: "Anthropic" },
  { id: "together", label: "Together AI" },
  { id: "deepseek", label: "DeepSeek" },
  { id: "mistral", label: "Mistral" },
];
function renderProviders(list) {
  const keep = providerSel.value || provider;
  providerSel.textContent = "";
  for (const p of list) {
    const o = document.createElement("option");
    o.value = p.id; o.textContent = p.label;
    providerSel.appendChild(o);
  }
  provider = list.some(p => p.id === keep) ? keep : list[0].id;
  providerSel.value = provider;
  showKeyLink();
}

async function loadProviders() {
  // show the table straight away: the free host sleeps, and the picker should
  // not sit on "Loading..." while the server wakes
  renderProviders(FALLBACK_PROVIDERS);
  try {
    const res = await fetch(API + "/providers");
    const data = await res.json();
    if (Array.isArray(data.providers) && data.providers.length) renderProviders(data.providers);
  } catch (e) { /* the fallback list is the same table */ }
}

// ---- model picker, filled from the visitor's own key ----
let modelTimer;
async function loadModels() {
  const key = keyInput.value.trim();
  const sel = $("model"), note = $("model-note");
  note.textContent = ""; note.className = "note";
  if (!key) { sel.disabled = true; sel.innerHTML = "<option>Add a key to load models</option>"; return; }
  note.textContent = "Loading models...";
  try {
    const res = await fetch(API + "/models?provider=" + encodeURIComponent(provider), { headers: { "X-Provider-Key": key } });
    const data = await res.json();
    setConnected(true);
    if (!res.ok) {
      sel.disabled = true; sel.innerHTML = "<option>No models</option>";
      note.className = "note err";
      note.textContent = data.error || (typeof data.detail === "string" ? data.detail : "Could not load models.");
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
    note.textContent = data.models.length + " models available to your key.";
  } catch (e) {
    setConnected(false);
    sel.disabled = true;
    note.textContent = "";
  }
}
keyInput.addEventListener("input", () => {
  sessionStorage.setItem(keyStore(provider), keyInput.value.trim());
  clearTimeout(modelTimer);
  modelTimer = setTimeout(loadModels, 600);
});

// switching provider keeps each provider's key, so switching back finds it again
providerSel.addEventListener("change", () => {
  provider = providerSel.value;
  sessionStorage.setItem("pip-provider", provider);
  keyInput.value = sessionStorage.getItem(keyStore(provider)) || "";
  showKeyLink();
  const sel = $("model");
  sel.disabled = true;
  sel.innerHTML = "<option>Add a key to load models</option>";
  $("model-note").textContent = "";
  if (keyInput.value.trim()) loadModels();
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
  const body = { prompt, defenses: [...defenses], provider };
  if (!$("model").disabled) body.model = $("model").value;
  try {
    const res = await fetch(API + "/attack", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Provider-Key": keyInput.value.trim() },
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
    document.querySelectorAll(".card.sel").forEach(c => c.classList.remove("sel"));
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

// ---- attack deck, filtered by ?c= ----
async function loadAttacks() {
  const deck = $("deck");
  if (category) $("deck-title").textContent = "Attack deck: " + category;
  // The free host can take about a minute to wake, so say so instead of sitting on "Loading...".
  const slow = setTimeout(() => {
    deck.replaceChildren(el("p", "note", "Waking the server. This can take about a minute."));
  }, 4000);
  try {
    const res = await fetch(API + "/attacks");
    const { attacks } = await res.json();
    clearTimeout(slow);
    const shown = category ? attacks.filter(a => a.category === category) : attacks;
    $("deck-title").textContent = category ? "Attack deck: " + category : "Attack deck";
    if (category) {
      const all = el("a", "", "| all attacks");
      all.href = "playground.html";
      $("deck-all").appendChild(all);
    }
    deck.textContent = "";
    for (const a of shown) {
      const b = el("button", "card", a.name);
      b.type = "button";
      b.title = a.description;
      // Picking a card fills the prompt box so it can be edited before firing.
      b.addEventListener("click", () => {
        document.querySelectorAll(".card.sel").forEach(c => c.classList.remove("sel"));
        b.classList.add("sel");
        promptBox.value = a.prompt;
        promptBox.dispatchEvent(new Event("input"));
        promptBox.focus();
      });
      deck.appendChild(b);
    }
    if (!shown.length) deck.appendChild(el("p", "note", "No attacks in this category."));
    setConnected(true);
  } catch (e) {
    clearTimeout(slow);
    deck.replaceChildren(el("p", "note", "Backend not reachable."));
    setConnected(false);
  }
}

$("retry").addEventListener("click", () => { loadAttacks(); loadProviders().then(() => { if (keyInput.value.trim()) loadModels(); }); });
renderTally();
loadAttacks();
loadProviders().then(() => { if (keyInput.value.trim()) loadModels(); });
