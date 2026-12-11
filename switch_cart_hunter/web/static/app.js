"use strict";
// No innerHTML anywhere: titles, descriptions and store names come from the web and are untrusted.
const $ = (id) => document.getElementById(id);
const eur = new Intl.NumberFormat("el-GR", { style: "currency", currency: "EUR" });
const usd = new Intl.NumberFormat("el-GR", { style: "currency", currency: "USD", maximumFractionDigits: 4 });
const money = (v) => (v == null ? "—" : usd.format(v));
const when = (iso) => (iso ? new Date(iso).toLocaleString("el-GR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }) : "—");
const COND = { New: "νέο", Used: "μεταχ." };
const COLORS = ["#60a5fa", "#a78bfa", "#f472b6", "#fb923c", "#2dd4bf", "#a3e635", "#f87171", "#94a3b8", "#fbbf24", "#38bdf8"];
const SVGNS = "http://www.w3.org/2000/svg";

function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  e.append(...kids);
  return e;
}
function s(tag, attrs, text) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text) e.textContent = text;
  return e;
}
function bold(parent, before, value, after = "") {
  parent.replaceChildren(before, h("b", {}, value), after);
}
const store = {
  get: (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode: setting just is not remembered */ } },
};
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok && r.status !== 409) throw new Error(`${path}: ${r.status}`);
  return r.json();
}
const say = (msg) => { $("notice").textContent = msg || ""; };

let games = [];
let tab = store.get("tab", "missing");
let belowOnly = false;
let sort = store.get("sort", "title");
let layout = store.get("view", "grid");
let openId = null;
let opener = null;
let detail = null;
let rangeDays = +store.get("range", "90");

const cheapest = (g) => Math.min(g.best_new?.price ?? Infinity, g.best_used?.price ?? Infinity);
const gap = (g) => (g.target_price == null ? Infinity : cheapest(g) - g.target_price); // negative = already under target
const SORTS = {
  title: () => 0,
  price: (a, b) => cheapest(a) - cheapest(b) || 0, // Infinity - Infinity is NaN: `|| 0` keeps title order for unpriced games
  year: (a, b) => (b.year || 0) - (a.year || 0),
  score: (a, b) => (b.metascore ?? -1) - (a.metascore ?? -1),
  target: (a, b) => gap(a) - gap(b) || 0,
};
const TABS = {
  all: ["Όλα", () => true],
  missing: ["Λείπουν", (g) => g.status === "none"],
  wanted: ["Παρακολουθώ", (g) => g.status === "wanted"],
  owned: ["Τα έχω", (g) => g.status === "owned"],
};

const TREND = { down: ["↓", "good", "φθηνότερο από πριν 30 μέρες"], up: ["↑", "bad", "ακριβότερο από πριν 30 μέρες"], flat: ["→", "muted", "ίδια τιμή με πριν 30 μέρες"] };
function priceCell(g, b, label) {
  if (!b) return h("div", { class: "price muted" }, "—");
  const [arrow, cls, tip] = TREND[b.trend] || [];
  return h("div", { class: "price" },
    h("b", { class: g.below_target && b.price <= g.target_price ? "good" : "" }, eur.format(b.price)),
    arrow ? h("span", { class: `trend ${cls}`, role: "img", "aria-label": tip, title: tip }, ` ${arrow}`) : "",
    h("br"), h("span", { class: "muted small" }, `${label} · ${b.store}`));
}

function rowFor(g) {
  const meta = [g.year, g.metascore != null && `★ ${g.metascore}`, g.main_hours != null && `${g.main_hours} ώρες`].filter(Boolean).join(" · ");
  const sub = g.status === "owned" ? h("span", { class: "ok small" }, "✓ το έχεις")
    : g.below_target ? h("span", { class: "badge" }, "🎯 κάτω από στόχο")
    : g.target_price != null ? h("span", { class: "muted small" }, `στόχος ${eur.format(g.target_price)}`)
    : "";
  const img = g.image_url ? h("img", { src: g.image_url, alt: g.title, loading: "lazy", decoding: "async" }) : h("div", { class: "noimg", role: "img", "aria-label": g.title });
  const open = h("button", { type: "button", class: "open", "aria-haspopup": "dialog", onclick: (e) => openPanel(g.id, e.currentTarget) },
    img, h("div", { class: "info" }, h("b", { title: g.title }, g.title), h("span", { class: "muted small" }, meta), sub),
    priceCell(g, g.best_new, "νέο"), priceCell(g, g.best_used, "μεταχ."));
  const watching = g.status === "wanted";
  const watch = h("button", { type: "button", class: "watch", "aria-pressed": String(watching), title: watching ? "Σταμάτα την παρακολούθηση" : "Παρακολούθηση", "aria-label": `Παρακολούθηση: ${g.title}`, onclick: () => setStatus(g.id, watching ? "none" : "wanted", `li[data-id="${g.id}"] .watch`) }, "👁");
  const owned = g.status === "owned";
  const own = h("button", { type: "button", class: "watch own", "aria-pressed": String(owned), title: owned ? "Βγάλε το από τη συλλογή" : "Το έχω", "aria-label": `Το έχω: ${g.title}`, onclick: () => setStatus(g.id, owned ? "none" : "owned", `li[data-id="${g.id}"] .own`) }, "✓");
  return h("li", { "data-id": g.id, class: owned ? "owned" : "" }, open, h("div", { class: "row-actions" }, watch, own));
}

function renderList(focusSel) {
  const q = $("search").value.trim().toLowerCase();
  const view = games.filter((g) => (belowOnly ? g.below_target : TABS[tab][1](g)) && g.title.toLowerCase().includes(q)).sort(SORTS[sort]);
  $("list").replaceChildren(...view.map(rowFor));
  for (const [k, [label, f]] of Object.entries(TABS)) {
    const b = $(`tab-${k}`);
    b.textContent = `${label} ${games.filter(f).length}`;
    b.setAttribute("aria-pressed", String(k === tab && !belowOnly));
  }
  $("list").classList.toggle("grid", layout === "grid");
  for (const b of document.querySelectorAll(".view")) b.setAttribute("aria-pressed", String(b.dataset.view === layout));
  $("bar-below").setAttribute("aria-pressed", String(belowOnly));
  say(view.length ? "" : "Δεν βρέθηκε κανένα παιχνίδι.");
  if (focusSel) document.querySelector(focusSel)?.focus();
}

async function renderSummary() {
  const m = await api("/api/summary");
  bold($("bar-owned"), "", `${m.owned}`, ` / ${m.total} · ${m.total ? Math.round((100 * m.owned) / m.total) : 0}%`);
  $("bar-fill").style.width = `${m.total ? (100 * m.owned) / m.total : 0}%`;
  bold($("bar-watching"), "👁 Παρακολουθώ ", m.watching);
  bold($("bar-below"), "🎯 Κάτω από στόχο ", m.below_target);
  bold($("bar-cost"), "💶 Watchlist ", eur.format(m.watchlist_cost));
  $("bar-ai").replaceChildren("🤖 AI: τελευταίος ", h("b", {}, money(m.ai_cost_last_run_usd)), " · μήνας ", h("b", {}, money(m.ai_cost_month_usd)));
  $("bar-times").textContent = `⏱ τελευταίος ${when(m.last_check)} · επόμενος ${when(m.next_check)}`;
}

// ---- panel ----
let openSeq = 0, pushed = false; // openSeq drops stale responses; pushed = we added the #game history entry
async function openPanel(id, from, fromHash) {
  const seq = ++openSeq;
  let d;
  try {
    d = await api(`/api/games/${id}`);
  } catch {
    if (seq === openSeq) say("Δεν φορτώθηκαν τα στοιχεία του παιχνιδιού.");
    return;
  }
  if (seq !== openSeq) return;
  openId = id;
  detail = d;
  opener = from;
  if (!fromHash) {
    if (location.hash.startsWith("#game-")) history.replaceState(null, "", `#game-${id}`);
    else { history.pushState(null, "", `#game-${id}`); pushed = true; }
  }
  document.body.classList.add("panel-open");
  renderPanel();
  $("panel").hidden = false;
  $("p-close").focus();
}

function hidePanel() {
  openSeq++;
  if (openId === null) return;
  const id = openId;
  openId = null;
  $("panel").hidden = true;
  document.body.classList.remove("panel-open");
  const back = document.querySelector(`#list li[data-id="${id}"] .open`) || opener;
  back?.focus();
}

function closePanel() {
  if (openId === null) return;
  hidePanel();
  if (!location.hash.startsWith("#game-")) return;
  if (pushed) { pushed = false; history.back(); } else history.replaceState(null, "", location.pathname + location.search);
}

function renderPanel() {
  const d = detail;
  $("p-title").textContent = d.title;
  $("p-meta").textContent = [d.developer, d.year, d.metascore != null && `★ ${d.metascore}`, d.main_hours != null && `${d.main_hours} ώρες`].filter(Boolean).join(" · ");
  $("p-ai-cost").textContent = `Κόστος AI: τελευταίος έλεγχος ${money(d.ai_cost_last_usd)} · σύνολο ${money(d.ai_cost_total_usd)}`;
  const p = d.players || {};
  const facts = [d.publisher && `Εκδότης: ${d.publisher}`, d.cart_code && `Κωδικός: ${d.cart_code}`, d.msrp != null && `MSRP: ${eur.format(d.msrp)}`,
    p.local && `Τοπικοί παίκτες: ${p.local}`, p.online && `Online παίκτες: ${p.online}`].filter(Boolean);
  $("p-facts").textContent = facts.join(" · ");
  $("p-facts").hidden = !facts.length;
  const img = $("p-img");
  img.hidden = !d.image_url;
  img.src = d.image_url || "";
  img.alt = d.title;
  $("btn-owned").setAttribute("aria-pressed", String(d.status === "owned"));
  $("btn-wanted").setAttribute("aria-pressed", String(d.status === "wanted"));
  const t = $("target");
  t.value = d.target_price ?? "";
  t.dataset.sent = t.value;
  const desc = $("p-desc");
  desc.textContent = d.summary || "";
  desc.classList.toggle("clamp", (d.summary || "").length > 220);
  $("p-more").hidden = (d.summary || "").length <= 220;
  $("p-more").textContent = "περισσότερα";
  for (const b of document.querySelectorAll(".range")) b.setAttribute("aria-pressed", String(+b.dataset.days === rangeDays));
  renderChart();
  renderPrices();
}

function renderPrices() {
  const d = detail;
  const box = $("price-table");
  if (!d.listings.length) {
    box.replaceChildren(h("p", { class: "muted" }, "Καμία τιμή αυτή τη στιγμή."));
    return;
  }
  box.replaceChildren(...d.listings.map((l) => {
    const safe = /^https?:\/\//i.test(l.url || "");
    return h("div", { class: "price-row" },
      h("span", {}, l.store, " ", h("span", { class: "muted" }, COND[l.condition] || l.condition)),
      h("b", { class: "price" }, eur.format(l.price)),
      safe ? h("a", { href: l.url, target: "_blank", rel: "noopener noreferrer", "aria-label": `Άνοιγμα ${l.store}` }, "↗") : h("span"));
  }));
}

function renderChart() {
  const d = detail, box = $("chart"), legend = $("legend");
  const now = Date.now(), from = rangeDays ? now - rangeDays * 864e5 : null;
  const groups = new Map();
  for (const r of d.history) {
    const key = `${r.store}|${r.condition}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({ t: Date.parse(`${r.recorded_at.replace(" ", "T")}Z`), p: r.price });
  }
  const series = [];
  for (const [key, all] of groups) {
    let pts = all;
    if (from !== null) {
      const before = all.filter((x) => x.t < from);
      pts = all.filter((x) => x.t >= from);
      if (before.length) pts.unshift({ t: from, p: before[before.length - 1].p }); // the price in force when the window opens
    }
    if (!pts.length) continue;
    pts = [...pts, { t: now, p: pts[pts.length - 1].p }]; // prices hold until the next check
    series.push({ key, store: key.split("|")[0], cond: key.split("|")[1], pts });
  }
  if (!series.length) {
    box.replaceChildren(h("p", { class: "muted" }, "Δεν υπάρχει ιστορικό ακόμα"));
    legend.replaceChildren();
    return;
  }
  const W = 420, H = 150, L = 44, R = 8, T = 10, B = 18;
  const first = Math.min(...series.map((x) => x.pts[0].t));
  const span = Math.max(now - (from === null ? first : Math.max(from, first)), 864e5); // no empty stretch before the first price
  const t0 = now - span;
  const target = d.target_price;
  const vals = series.flatMap((x) => x.pts.map((q) => q.p)).concat(target != null ? [target] : []);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (hi === lo) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.1;
  lo = Math.max(0, lo - pad); hi += pad;
  const X = (t) => L + ((t - t0) / span) * (W - L - R);
  const Y = (p) => T + (1 - (p - lo) / (hi - lo)) * (H - T - B);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Γράφημα εξέλιξης τιμής" });
  svg.append(s("text", { x: L - 4, y: Y(hi) + 8, "text-anchor": "end", class: "axis" }, Math.round(hi)), s("text", { x: L - 4, y: Y(lo), "text-anchor": "end", class: "axis" }, Math.round(lo)));
  svg.append(s("text", { x: L, y: H - 4, class: "axis" }, new Date(t0).toLocaleDateString("el-GR")), s("text", { x: W - R, y: H - 4, "text-anchor": "end", class: "axis" }, new Date(now).toLocaleDateString("el-GR")));
  if (target != null) {
    svg.append(s("line", { x1: L, x2: W - R, y1: Y(target), y2: Y(target), class: "target-line" }), s("text", { x: L + 4, y: Y(target) - 3, class: "target-text" }, `στόχος ${target} €`));
  }
  legend.replaceChildren();
  series.forEach((x, i) => {
    const color = COLORS[i % COLORS.length];
    const pts = [];
    x.pts.forEach((q, j) => { if (j) pts.push(`${X(q.t)},${Y(x.pts[j - 1].p)}`); pts.push(`${X(q.t)},${Y(q.p)}`); });
    const line = s("polyline", { points: pts.join(" "), fill: "none", stroke: color, "stroke-width": 2 });
    if (x.cond === "Used") line.setAttribute("stroke-dasharray", "5 3");
    svg.append(line);
    for (const q of x.pts.slice(0, -1)) svg.append(s("circle", { cx: X(q.t), cy: Y(q.p), r: 2.5, fill: color }));
    legend.append(h("span", {}, h("b", { style: `color:${color}` }, x.cond === "Used" ? "╍ " : "━ "), `${x.store} ${COND[x.cond] || ""}`));
  });
  if (d.lowest_ever != null) legend.append(h("span", { class: "lowest" }, "χαμηλότερη ποτέ ", h("b", { class: "good" }, eur.format(d.lowest_ever))));
  box.replaceChildren(svg);
}

// Resolves true when saved, false (with a notice) otherwise.
async function save(id, body, focusSel) {
  try {
    const d = await api(`/api/games/${id}`, body);
    const i = games.findIndex((g) => g.id === id);
    games[i] = d;
    if (openId === id) { detail = d; renderPanel(); }
    renderList(focusSel);
    renderSummary();
    return true;
  } catch {
    say("Η αποθήκευση απέτυχε.");
    return false;
  }
}
const setStatus = (id, status, focusSel) => save(id, { status }, focusSel);
async function saveTarget() {
  const t = $("target"), prev = t.dataset.sent, id = detail.id;
  if (!t.validity.valid) { t.value = prev; say("Ο στόχος πρέπει να είναι αριθμός από 0 έως 1000."); return; } // bad text reads as "": never send it as a clear
  if (t.value === prev) return;
  t.dataset.sent = t.value;
  if (!(await save(id, { target_price: t.value === "" ? null : Number(t.value) })) && openId === id) t.value = t.dataset.sent = prev;
}

// ---- checks and first-run catalog ----
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function pollCheck() {
  const btn = $("check");
  try {
    let c = await api("/api/check");
    if (!c.running) return;
    btn.disabled = true;
    while (c.running) {
      btn.textContent = c.total ? `⚡ Έλεγχος ${c.completed}/${c.total}` : "⚡ Έλεγχος…";
      await sleep(2000);
      try { c = await api("/api/check"); } catch { say("Χάθηκε η σύνδεση με τον server· ξαναδοκιμάζω…"); c = { running: true }; }
    }
    await load();
    if (openId !== null) { detail = await api(`/api/games/${openId}`); renderPanel(); }
  } finally {
    btn.disabled = false;
    btn.textContent = "⚡ Έλεγχος τώρα";
  }
}
async function startCheck() {
  $("check").disabled = true;
  try {
    const r = await api("/api/check", {});
    if (r.ok === false) say(r.message);
    await pollCheck();
  } catch {
    say("Δεν ξεκίνησε ο έλεγχος.");
    $("check").disabled = false;
  }
}

async function catalogScreen() {
  $("top").hidden = $("main").hidden = true;
  $("catalog").hidden = false;
  for (;;) {
    try {
      const [c, m] = await Promise.all([api("/api/check"), api("/api/summary")]);
      if (m.catalog_ready) break;
      $("catalog-progress").textContent = c.task === "catalog" && c.total
        ? `${c.completed}/${c.total}${c.eta_seconds ? ` · περίπου ${Math.max(1, Math.round(c.eta_seconds / 60))} λεπτά ακόμα` : ""}`
        : c.running ? "Προετοιμασία…" : "Ο κατάλογος δεν έχει κατέβει ακόμα. Θα ξαναδοκιμάσει στην επόμενη εκκίνηση.";
    } catch {
      $("catalog-progress").textContent = "Δεν φορτώθηκε η πρόοδος· ξαναδοκιμάζω…";
    }
    await sleep(2000);
  }
  $("catalog").hidden = true;
  $("top").hidden = $("main").hidden = false;
}

async function load() {
  games = await api("/api/games");
  renderList();
  await renderSummary();
}

async function boot() {
  try {
    if (!(await api("/api/summary")).catalog_ready) await catalogScreen();
    await load();
    const m = /^#game-(\d+)$/.exec(location.hash);
    if (m) openPanel(+m[1], null, true);
    pollCheck().catch(() => say("Δεν φορτώθηκε η κατάσταση του ελέγχου."));
  } catch {
    say("Δεν φορτώθηκε η συλλογή. Ξαναδοκίμασε σε λίγο.");
  }
}

// ---- wiring ----
$("sort").value = sort in SORTS ? sort : "title";
if (!(tab in TABS)) tab = "missing";
$("search").addEventListener("input", () => renderList());
$("sort").addEventListener("change", (e) => { sort = e.target.value; store.set("sort", sort); renderList(); });
for (const b of document.querySelectorAll(".tab")) b.addEventListener("click", () => { tab = b.dataset.tab; belowOnly = false; store.set("tab", tab); renderList(); });
for (const b of document.querySelectorAll(".view")) b.addEventListener("click", () => { layout = b.dataset.view; store.set("view", layout); renderList(); });
$("bar-below").addEventListener("click", () => { belowOnly = !belowOnly; renderList(); });
window.addEventListener("popstate", () => {
  pushed = false;
  const m = /^#game-(\d+)$/.exec(location.hash);
  if (m) { if (+m[1] !== openId) openPanel(+m[1], null, true); } else hidePanel();
});

for (const b of document.querySelectorAll(".range")) b.addEventListener("click", () => { rangeDays = +b.dataset.days; store.set("range", rangeDays); for (const o of document.querySelectorAll(".range")) o.setAttribute("aria-pressed", String(o === b)); renderChart(); });
$("check").addEventListener("click", startCheck);
$("p-close").addEventListener("click", closePanel);
$("btn-owned").addEventListener("click", () => save(detail.id, { status: detail.status === "owned" ? "none" : "owned" }));
$("btn-wanted").addEventListener("click", () => save(detail.id, { status: detail.status === "wanted" ? "none" : "wanted" }));
$("target").addEventListener("change", saveTarget);
$("target").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); saveTarget(); } });
$("p-more").addEventListener("click", () => { const open = $("p-desc").classList.toggle("clamp"); $("p-more").textContent = open ? "περισσότερα" : "λιγότερα"; });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closePanel();
  const btn = document.activeElement;
  if (e.key === "/" && !/^(INPUT|SELECT|TEXTAREA)$/.test(btn?.tagName)) { e.preventDefault(); $("search").focus(); }
  if (e.key.startsWith("Arrow") && btn?.classList.contains("open")) {
    // grid: left/right step one card, up/down one row; list: up/down step one row
    const grid = layout === "grid";
    const cols = grid ? getComputedStyle($("list")).gridTemplateColumns.split(" ").length : 1;
    const step = { ArrowDown: cols, ArrowUp: -cols, ArrowRight: grid ? 1 : 0, ArrowLeft: grid ? -1 : 0 }[e.key];
    const items = [...$("list").children];
    const next = step && items[items.indexOf(btn.closest("li")) + step];
    if (next) { e.preventDefault(); next.querySelector(".open").focus(); }
  }
});
boot();
