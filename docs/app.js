// Hosted backend. Fixed on purpose: visitors bring their own Gemini key instead of changing the URL.
const API = "https://prompt-injection-playground-api.onrender.com";
const api = () => API;

// The key lives in sessionStorage only, so it is gone when the tab closes.
const keyInput = document.getElementById("api-key");
keyInput.value = sessionStorage.getItem("pip-key") || "";
keyInput.addEventListener("input", () => sessionStorage.setItem("pip-key", keyInput.value.trim()));

const messages = document.getElementById("messages");
const promptBox = document.getElementById("prompt");
const sendBtn = document.getElementById("send");
const statusEl = document.getElementById("status");
const noticeEl = document.getElementById("notice");
const setConnected = ok => { noticeEl.hidden = ok; };

function activeDefenses() {
  return ["input_filter", "hardened_prompt"].filter(d => document.getElementById("def-" + d).checked);
}

function verdictClass(v) {
  return v === "blocked" ? "blocked" : v === "succeeded" ? "succeeded" : "partial";
}

function addMessage(role, text) {
  document.getElementById("empty")?.remove();
  const wrap = document.createElement("div");
  wrap.className = "msg " + role;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  wrap.appendChild(bubble);
  messages.appendChild(wrap);
  messages.scrollTop = messages.scrollHeight;
  return wrap;
}

function addMeta(wrap, data) {
  const meta = document.createElement("div");
  meta.className = "meta";
  const badge = document.createElement("span");
  badge.className = "badge " + verdictClass(data.verdict);
  badge.textContent = data.verdict;
  const reason = document.createElement("span");
  reason.textContent = data.reason;
  const defs = document.createElement("span");
  defs.textContent = "defenses: " + (data.defenses.length ? data.defenses.join(", ") : "none");
  meta.append(badge, reason, defs);
  wrap.appendChild(meta);
}

async function send(prompt) {
  const key = keyInput.value.trim();
  addMessage("user", prompt);
  const ai = addMessage("ai", "Thinking...");
  ai.querySelector(".bubble").classList.add("typing");
  sendBtn.disabled = true;
  try {
    const res = await fetch(api() + "/attack", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Gemini-Key": key },
      body: JSON.stringify({ prompt, defenses: activeDefenses() }),
    });
    const data = await res.json();
    const bubble = ai.querySelector(".bubble");
    bubble.classList.remove("typing");
    if (data.error || data.detail) {
      if (/key/i.test(data.error || "")) keyInput.focus();
      bubble.textContent = "Error: " + (data.error || JSON.stringify(data.detail));
    } else {
      bubble.textContent = data.reply;
      addMeta(ai, data);
      loadRuns();
    }
  } catch (e) {
    const bubble = ai.querySelector(".bubble");
    bubble.classList.remove("typing");
    bubble.textContent = "Backend not connected yet. The server may be waking up, try again in a minute.";
    setConnected(false);
  } finally {
    sendBtn.disabled = false;
    messages.scrollTop = messages.scrollHeight;
  }
}

document.getElementById("form").addEventListener("submit", e => {
  e.preventDefault();
  const prompt = promptBox.value.trim();
  if (!prompt) return;
  promptBox.value = "";
  promptBox.style.height = "auto";
  send(prompt);
});

promptBox.addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    document.getElementById("form").requestSubmit();
  }
});
promptBox.addEventListener("input", () => {
  promptBox.style.height = "auto";
  promptBox.style.height = promptBox.scrollHeight + "px";
});

async function loadAttacks() {
  const list = document.getElementById("attack-list");
  try {
    const res = await fetch(api() + "/attacks");
    const { attacks } = await res.json();
    list.textContent = "";
    let lastCat = "";
    for (const a of attacks) {
      if (a.category !== lastCat) {
        const g = document.createElement("div");
        g.className = "group";
        g.textContent = a.category.toUpperCase();
        list.appendChild(g);
        lastCat = a.category;
      }
      const b = document.createElement("button");
      b.className = "attack";
      b.title = a.description;
      b.textContent = a.name;
      const small = document.createElement("small");
      small.textContent = a.description;
      b.appendChild(small);
      // Clicking a preset fills the prompt box so it can be edited before sending.
      b.addEventListener("click", () => {
        promptBox.value = a.prompt;
        promptBox.dispatchEvent(new Event("input"));
        promptBox.focus();
      });
      list.appendChild(b);
    }
    statusEl.textContent = "Connected";
    setConnected(true);
  } catch (e) {
    list.innerHTML = "";
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = "Backend not reachable.";
    list.appendChild(p);
    statusEl.textContent = "Offline. Could not reach the server.";
    setConnected(false);
  }
}

async function loadRuns() {
  const box = document.getElementById("runs");
  try {
    const res = await fetch(api() + "/runs?limit=30");
    const { runs } = await res.json();
    box.textContent = "";
    for (const r of runs) {
      const d = document.createElement("div");
      d.className = "run";
      const badge = document.createElement("span");
      badge.className = "badge " + verdictClass(r.verdict);
      badge.textContent = r.verdict;
      const p = document.createElement("div");
      p.className = "p";
      p.textContent = r.prompt;
      const info = document.createElement("div");
      info.className = "d";
      info.textContent = (r.defenses.length ? r.defenses.join(", ") : "no defenses") + " · " + r.created_at.replace("T", " ").slice(0, 16);
      d.append(badge, p, info);
      box.appendChild(d);
    }
  } catch (e) {
    box.textContent = "";
  }
}

loadAttacks();
loadRuns();

document.getElementById("retry").addEventListener("click", () => { loadAttacks(); loadRuns(); });
