"use strict";
const STEPS = ["Καλωσόρισμα", "Telegram", "AI", "Πρόγραμμα", "Καταστήματα και login", "Σύνοψη"];
const PROVIDERS = [
  ["openai", "OPENAI_API_KEY", "OpenAI (gpt-6-luna)", "https://platform.openai.com/api-keys", "κύριο μοντέλο, πληρωμένο"],
  ["google", "GOOGLE_API_KEY", "Google AI Studio", "https://aistudio.google.com/apikey", "έχει δωρεάν επίπεδο"],
  ["groq", "GROQ_API_KEY", "Groq", "https://console.groq.com/keys", "έχει δωρεάν επίπεδο"],
  ["openrouter", "OPENROUTER_API_KEY", "OpenRouter", "https://openrouter.ai/keys", "έχει δωρεάν μοντέλα"],
  ["cerebras", "CEREBRAS_API_KEY", "Cerebras", "https://cloud.cerebras.ai", "έχει δωρεάν επίπεδο"],
  ["anthropic", "ANTHROPIC_API_KEY", "Anthropic", "https://console.anthropic.com", "πληρωμένο"],
  ["freellmapi", "FREELLMAPI_API_KEY", "FreeLLMAPI (τοπικό gateway)", "http://localhost:3001", "το unified key από το dashboard του δικού σου gateway"],
];
const $ = (id) => document.getElementById(id);
let step = 1;
let DEFAULT_MODELS = "", FALLBACKS = {};

function el(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids);
  return e;
}

async function post(path, body) {
  try {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return await r.json();
  } catch (e) {
    return { ok: false, message: "Αποτυχία επικοινωνίας με την εφαρμογή" };
  }
}

function buildAiRows() {
  const box = $("ai-rows");
  const more = el("details", {}, el("summary", { textContent: "Προαιρετικοί πάροχοι" }),
    el("p", { className: "hint", textContent: "Χρησιμοποιούνται μόνο αν τους προσθέσεις στη «Σειρά μοντέλων», π.χ. openai:gpt-6-luna,groq:openai/gpt-oss-120b (πρώτο το κύριο, μετά οι εφεδρικοί)." }));
  for (const [id, env, name, url, note] of PROVIDERS) {
    const input = el("input", { id: "key-" + id, type: "password", autocomplete: "off", spellcheck: false });
    input.dataset.env = env;
    input.addEventListener("input", refresh);
    const msg = el("span", { id: "msg-" + id, role: "status" });
    const reveal = el("button", { type: "button", textContent: "εμφάνιση" });
    reveal.setAttribute("aria-label", "Εμφάνιση κλειδιού " + name);
    reveal.addEventListener("click", () => { input.type = input.type === "password" ? "text" : "password"; });
    const test = el("button", { type: "button", textContent: "Δοκίμασε" });
    test.addEventListener("click", async () => {
      msg.className = ""; msg.textContent = "…";
      const base = id === "freellmapi" ? $("base-freellmapi").value : undefined;
      const r = await post("/api/setup/ai/test", { provider: id, key: input.value, base_url: base });
      msg.className = r.ok ? "ok" : "err"; msg.textContent = r.message;
    });
    const link = el("a", { href: url, target: "_blank", rel: "noopener noreferrer", textContent: "πού βγαίνει" });
    const row = el("div", { className: "ai-row" },
      el("label", { htmlFor: input.id, textContent: name }),
      el("div", { className: "hint" }, link, ` · ${note}`),
      el("div", { className: "row" }, input, reveal, test), msg);
    if (id === "freellmapi") {
      row.append(el("label", { htmlFor: "base-freellmapi", textContent: "Base URL" }), el("input", { id: "base-freellmapi", type: "text", autocomplete: "off" }));
    }
    (id === "openai" ? box : more).append(row);
  }
  box.append(more);
}

// Same rule as setup_wizard._chain: what the server will write as SWITCH_AI_MODELS.
function chain() {
  const key = (p) => (document.querySelector(`#key-${p}`) || {}).value?.trim();
  const chosen = $("ai-models").value.trim();
  if ((chosen && chosen !== DEFAULT_MODELS) || key("openai")) return chosen || DEFAULT_MODELS;
  return Object.entries(FALLBACKS).find(([p]) => key(p))?.[1] || DEFAULT_MODELS;
}

function values() {
  const v = {
    TELEGRAM_BOT_TOKEN: $("tg-token").value, TELEGRAM_CHAT_ID: $("tg-chat").value,
    SWITCH_DAILY_AT: $("daily-at").value, TZ: $("tz").value, SWITCH_CATALOG_EVERY_DAYS: $("catalog-days").value,
    SWITCH_AI_MODELS: chain(), FREELLMAPI_BASE_URL: $("base-freellmapi").value,
  };
  for (const input of document.querySelectorAll("#ai-rows input[data-env]")) v[input.dataset.env] = input.value;
  return v;
}

const mask = (s) => "••••" + s.trim().slice(-4);
const SECRET = /KEY|TOKEN/;
const hasAi = () => [...document.querySelectorAll("#ai-rows input[data-env]")].some((i) => i.value.trim());
// AI works only if some model in the saved chain has its provider's key.
const aiOk = () => chain().split(",").some((m) => (document.querySelector(`#key-${m.trim().split(":")[0]}`) || {}).value?.trim());
const hasTg = () => $("tg-token").value.trim() && $("tg-chat").value.trim();

function refresh() {
  document.querySelectorAll("section[data-step]").forEach((s) => { s.hidden = Number(s.dataset.step) !== step; });
  $("indicator").textContent = `Βήμα ${step} από 6 — ${STEPS[step - 1]}`;
  $("bar").value = step;
  $("back").hidden = step === 1;
  $("next").hidden = step === 6;
  $("ai-warning-step").hidden = aiOk();
  $("tg-warning").hidden = !!hasTg();
  $("ai-warning").hidden = aiOk();
  $("tg-warning-summary").hidden = !!hasTg();
  if (step === 6) {
    const dl = $("summary");
    dl.replaceChildren();
    for (const [k, val] of Object.entries(values())) {
      if (val.trim()) dl.append(el("dt", { textContent: k }), el("dd", { textContent: SECRET.test(k) ? mask(val) : val.trim() }));
    }
  }
}

function go(n) { step = Math.min(6, Math.max(1, n)); refresh(); window.scrollTo(0, 0); }

async function init() {
  buildAiRows();
  const r = await fetch("/api/setup/state");
  if (!r.ok) { location.href = "/"; return; }
  const { defaults, fallback_models } = await r.json();
  DEFAULT_MODELS = defaults.SWITCH_AI_MODELS; FALLBACKS = fallback_models;
  $("daily-at").value = defaults.SWITCH_DAILY_AT;
  $("tz").value = defaults.TZ;
  $("catalog-days").value = defaults.SWITCH_CATALOG_EVERY_DAYS;
  $("ai-models").value = defaults.SWITCH_AI_MODELS;
  $("base-freellmapi").value = defaults.FREELLMAPI_BASE_URL;
  $("next").addEventListener("click", () => go(step + 1));
  $("back").addEventListener("click", () => go(step - 1));
  for (const id of ["tg-token", "tg-chat"]) $(id).addEventListener("input", refresh);
  document.querySelectorAll(".reveal").forEach((b) => b.addEventListener("click", () => {
    const i = $(b.dataset.for); i.type = i.type === "password" ? "text" : "password";
  }));
  $("find-chat").addEventListener("click", async () => {
    $("tg-msg").className = ""; $("tg-msg").textContent = "…";
    const r = await post("/api/setup/telegram/chat-id", { token: $("tg-token").value });
    if (r.chat_id) { $("tg-chat").value = r.chat_id; refresh(); }
    $("tg-msg").className = r.chat_id ? "ok" : "err"; $("tg-msg").textContent = r.message;
  });
  $("tg-test").addEventListener("click", async () => {
    $("tg-msg").className = ""; $("tg-msg").textContent = "…";
    const r = await post("/api/setup/telegram/test", { token: $("tg-token").value, chat_id: $("tg-chat").value });
    $("tg-msg").className = r.ok ? "ok" : "err"; $("tg-msg").textContent = r.message;
  });
  $("save").addEventListener("click", async () => {
    $("save").disabled = true; $("save-error").hidden = true;
    const r = await post("/api/setup/save", values());
    if (r.ok) { location.href = "/"; return; }
    $("save-error").textContent = r.message || "Η αποθήκευση απέτυχε"; $("save-error").hidden = false;
    $("save").disabled = false;
  });
  refresh();
}

init();
