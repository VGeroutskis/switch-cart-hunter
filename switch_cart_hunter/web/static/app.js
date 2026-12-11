"use strict";
// No innerHTML anywhere: titles, descriptions and store names come from the web and are untrusted.
const $ = (id) => document.getElementById(id);
const eur = new Intl.NumberFormat("el-GR", { style: "currency", currency: "EUR" });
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
let tab = store.get("tab", "all");
let sort = store.get("sort", "title");
let openId = null;
let opener = null;
let detail = null;
let rangeDays = +store.get("range", "90");

const cheapest = (g) => Math.min(g.best_new?.price ?? Infinity, g.best_used?.price ?? Infinity);
const SORTS = {
  title: () => 0,
  price: (a, b) => cheapest(a) - cheapest(b) || 0, // Infinity - Infinity is NaN: `|| 0` keeps title order for unpriced games
  year: (a, b) => (b.year || 0) - (a.year || 0),
  score: (a, b) => (b.metascore ?? -1) - (a.metascore ?? -1),
};
const TABS = {
  all: ["Όλα", () => true],
  missing: ["Λείπουν", (g) => g.status === "none"],
  wanted: ["Παρακολουθώ", (g) => g.status === "wanted"],
  owned: ["Τα έχω", (g) => g.status === "owned"],
};

function priceCell(b, cls, label) {
  if (!b) return h("div", { class: "price muted" }, "—");
  return h("div", { class: "price" }, h("b", { class: cls }, eur.format(b.price)), h("br"), h("span", { class: "muted small" }, `${label} · ${b.store}`));
}

function rowFor(g) {
  const sub = g.status === "owned" ? h("span", { class: "ok small" }, "✓ το έχεις")
    : g.below_target ? h("span", { class: "badge" }, "🎯 κάτω από στόχο")
    : g.target_price != null ? h("span", { class: "muted small" }, `στόχος ${eur.format(g.target_price)}`)
    : h("span", { class: "muted small" }, [g.year, g.metascore != null && `★ ${g.metascore}`].filter(Boolean).join(" · "));
  const img = g.image_url ? h("img", { src: g.image_url, alt: g.title, loading: "lazy", decoding: "async" }) : h("div", { class: "noimg", role: "img", "aria-label": g.title });
  const open = h("button", { type: "button", class: "open", "aria-haspopup": "dialog", onclick: (e) => openPanel(g.id, e.currentTarget) },
    img, h("div", { class: "info" }, h("b", {}, g.title), sub),
    priceCell(g.best_new, g.below_target && g.best_new.price <= g.target_price ? "good" : "", "νέο"),
    priceCell(g.best_used, g.below_target && g.best_used.price <= g.target_price ? "good" : "", "μεταχ."));
  const watching = g.status === "wanted";
  const watch = h("button", { type: "button", class: "watch", "aria-pressed": String(watching), title: watching ? "Σταμάτα την παρακολούθηση" : "Παρακολούθηση", "aria-label": `Παρακολούθηση: ${g.title}`, onclick: () => setStatus(g.id, watching ? "none" : "wanted", `li[data-id="${g.id}"] .watch`) }, "👁");
  return h("li", { "data-id": g.id, class: g.status === "owned" ? "owned" : "" }, open, watch);
}

function renderList(focusSel) {
  const q = $("search").value.trim().toLowerCase();
  const view = games.filter((g) => TABS[tab][1](g) && g.title.toLowerCase().includes(q)).sort(SORTS[sort]);
  $("list").replaceChildren(...view.map(rowFor));
  for (const [k, [label, f]] of Object.entries(TABS)) {
    const b = $(`tab-${k}`);
    b.textContent = `${label} ${games.filter(f).length}`;
    b.setAttribute("aria-pressed", String(k === tab));
  }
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
  $("bar-times").textContent = `⏱ τελευταίος ${when(m.last_check)} · επόμενος ${when(m.next_check)}`;
}

// ---- panel ----
async function openPanel(id, from) {
  openId = id;
  opener = from;
  document.body.classList.add("panel-open");
  try {
    detail = await api(`/api/games/${id}`);
  } catch {
    say("Δεν φορτώθηκαν τα στοιχεία του παιχνιδιού.");
    openId = null;
    document.body.classList.remove("panel-open");
    return;
  }
  if (openId !== id) return;
  renderPanel();
  $("panel").hidden = false;
  $("p-close").focus();
}

function closePanel() {
  if (openId === null) return;
  const id = openId;
  openId = null;
  $("panel").hidden = true;
  document.body.classList.remove("panel-open");
  const back = document.querySelector(`#list li[data-id="${id}"] .open`) || opener;
  back?.focus();
}

function renderPanel() {
  const d = detail;
  $("p-title").textContent = d.title;
  $("p-meta").textContent = [d.developer, d.year, d.metascore != null && `★ ${d.metascore}`, d.main_hours != null && `${d.main_hours} ώρες`].filter(Boolean).join(" · ");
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

async function save(id, body, focusSel) {
  try {
    const d = await api(`/api/games/${id}`, body);
    const i = games.findIndex((g) => g.id === id);
    games[i] = d;
    if (openId === id) { detail = d; renderPanel(); }
    renderList(focusSel);
    renderSummary();
  } catch {
    say("Η αποθήκευση απέτυχε.");
  }
}
const setStatus = (id, status, focusSel) => save(id, { status }, focusSel);
function saveTarget() {
  const t = $("target");
  if (t.value === t.dataset.sent) return;
  t.dataset.sent = t.value;
  save(detail.id, { target_price: t.value === "" ? null : Number(t.value) });
}

// ---- checks and first-run catalog ----
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function pollCheck() {
  const btn = $("check");
  let c = await api("/api/check");
  if (!c.running) return;
  btn.disabled = true;
  while (c.running) {
    btn.textContent = c.total ? `⚡ Έλεγχος ${c.completed}/${c.total}` : "⚡ Έλεγχος…";
    await sleep(2000);
    c = await api("/api/check");
  }
  btn.disabled = false;
  btn.textContent = "⚡ Έλεγχος τώρα";
  await load();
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
    const [c, m] = await Promise.all([api("/api/check"), api("/api/summary")]);
    if (m.catalog_ready) break;
    $("catalog-progress").textContent = c.task === "catalog" && c.total
      ? `${c.completed}/${c.total}${c.eta_seconds ? ` · περίπου ${Math.max(1, Math.round(c.eta_seconds / 60))} λεπτά ακόμα` : ""}`
      : c.running ? "Προετοιμασία…" : "Ο κατάλογος δεν έχει κατέβει ακόμα. Θα ξαναδοκιμάσει στην επόμενη εκκίνηση.";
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
    pollCheck();
  } catch {
    say("Δεν φορτώθηκε η συλλογή. Ξαναδοκίμασε σε λίγο.");
  }
}

// ---- wiring ----
$("sort").value = sort in SORTS ? sort : "title";
if (!(tab in TABS)) tab = "all";
$("search").addEventListener("input", () => renderList());
$("sort").addEventListener("change", (e) => { sort = e.target.value; store.set("sort", sort); renderList(); });
for (const b of document.querySelectorAll(".tab")) b.addEventListener("click", () => { tab = b.dataset.tab; store.set("tab", tab); renderList(); });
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
  if ((e.key === "ArrowDown" || e.key === "ArrowUp") && btn?.classList.contains("open")) {
    const next = btn.closest("li")[e.key === "ArrowDown" ? "nextElementSibling" : "previousElementSibling"];
    if (next) { e.preventDefault(); next.querySelector(".open").focus(); }
  }
});
boot();
