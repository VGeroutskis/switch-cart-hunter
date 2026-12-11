
async function openAISettings() {
  document.getElementById('aiSettingsModal').style.display = 'block';
  await refreshAIStatus();
}
function closeAISettings() { document.getElementById('aiSettingsModal').style.display = 'none'; }
async function refreshAIStatus() {
  const box = document.getElementById('aiStatusText');
  try {
    const r = await fetch('/api/ai-status'); const d = await r.json();
    document.getElementById('aiEnabledInput').checked = !!d.enabled;
    document.getElementById('aiModelInput').value = d.model || 'freellmapi:auto,google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:openai/gpt-oss-120b,openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite';
    box.textContent = `PydanticAI: ${d.available ? 'installed' : 'NOT installed'} · Providers: ${JSON.stringify(d.provider_health || d.providers || {})} · Models: ${d.model} · Index: ${d.indexed_games || 0} games / ${d.indexed_listings || 0} listings / ${d.embedded_listings || 0} vectors · Last eval: ${d.last_eval || '—'}${d.last_error ? ' · Error: ' + d.last_error : ''}`;
    if (d.last_eval_summary) document.getElementById('aiEvalOutput').textContent = JSON.stringify(d.last_eval_summary, null, 2);
    if (d.eval_running) setTimeout(refreshAIStatus, 2500);
  } catch(e) { box.textContent = 'Αποτυχία ανάγνωσης AI status: ' + e; }
}
async function saveAISettings() {
  const payload = {enabled: document.getElementById('aiEnabledInput').checked, model: document.getElementById('aiModelInput').value.trim(), api_keys: {google:document.getElementById('aiGoogleKeyInput').value,groq:document.getElementById('aiGroqKeyInput').value,openai:document.getElementById('aiOpenAIKeyInput').value,anthropic:document.getElementById('aiAnthropicKeyInput').value,openrouter:document.getElementById('aiOpenRouterKeyInput').value,cerebras:document.getElementById('aiCerebrasKeyInput').value,freellmapi:document.getElementById('aiFreeLLMAPIKeyInput').value}};
  const r = await fetch('/api/ai-settings', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const d = await r.json(); ['aiGoogleKeyInput','aiGroqKeyInput','aiOpenAIKeyInput','aiAnthropicKeyInput','aiOpenRouterKeyInput','aiCerebrasKeyInput','aiFreeLLMAPIKeyInput'].forEach(id=>document.getElementById(id).value='');
  document.getElementById('aiStatusText').textContent = d.message || (d.ok ? 'Αποθηκεύτηκαν οι ρυθμίσεις.' : 'Σφάλμα ρυθμίσεων.');
  await refreshAIStatus();
}
async function runAIEvals() {
  const out = document.getElementById('aiEvalOutput'); out.textContent = 'Εκτέλεση regression evals...';
  const r = await fetch('/api/ai-evals', {method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}); const d = await r.json();
  out.textContent = d.message || 'Τα evals ξεκίνησαν. Κάνε refresh σε λίγο για τα αποτελέσματα.';
  setTimeout(refreshAIStatus, 1500);
}
async function rebuildAIIndex() {
  const r = await fetch('/api/ai-reindex', {method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}); const d = await r.json();
  document.getElementById('aiStatusText').textContent = d.message || 'Index rebuild ολοκληρώθηκε.';
}
const STORES_MAP = JSON.parse(document.getElementById('stores-map').textContent);
const gamesGrid = document.getElementById('gamesGrid');
const tableBody = document.getElementById('tableBody');
const searchInput = document.getElementById('searchInput');
const clearSearch = document.getElementById('clearSearch');
const platformFilter = document.getElementById('platformFilter');
const cartFilter = document.getElementById('cartFilter');
const releaseFilter = document.getElementById('releaseFilter');
const priceStateFilter = document.getElementById('priceStateFilter');
const metaFilter = document.getElementById('metaFilter');
const maxPriceFilter = document.getElementById('maxPriceFilter');
const sortSelect = document.getElementById('sortSelect');
const tabs = document.querySelectorAll('.tab');
const cards = Array.from(document.querySelectorAll('.card'));
const tableRows = Array.from(document.querySelectorAll('.t-row'));
const selectedIds = new Set();
const customQueue = new Map();
let currentFilter = 'all';
let currentView = 'grid';
let activeDrawerGameId = null;
let toastTimer = null;

function showToast(msg) {
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2800);
}
function normStr(s) {
    return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
}
function setViewMode(mode) {
    currentView = mode;
    document.getElementById('gamesGrid').style.display = mode === 'grid' ? 'grid' : 'none';
    document.getElementById('tableView').style.display = mode === 'table' ? 'block' : 'none';
    document.getElementById('btnViewGrid').classList.toggle('active-view', mode === 'grid');
    document.getElementById('btnViewTable').classList.toggle('active-view', mode === 'table');
    applyFilters();
}
function getSelectedGlobalStoreIds() {
    return Array.from(document.querySelectorAll('.global-store-cb:checked')).map(cb => parseInt(cb.value, 10));
}
function updateGlobalStoreCount() {
    document.getElementById('globalStoreCount').textContent = getSelectedGlobalStoreIds().length;
}
function setGlobalStores(mode) {
    document.querySelectorAll('.global-store-cb').forEach(cb => {
        if (mode === 'all') cb.checked = true;
        else if (mode === 'none') cb.checked = false;
        else if (mode === 'new') cb.checked = (cb.dataset.cond === 'new');
        else if (mode === 'used') cb.checked = (cb.dataset.cond === 'used');
    });
    updateGlobalStoreCount();
}
document.querySelectorAll('.global-store-cb').forEach(cb => cb.addEventListener('change', updateGlobalStoreCount));

function renderQueuePanel() {
    const panel = document.getElementById('queuePanel');
    const summary = document.getElementById('queueSummary');
    const container = document.getElementById('queueItemsContainer');
    cards.forEach(c => c.classList.remove('in-queue'));
    if (customQueue.size === 0) {
        panel.classList.remove('show');
        container.innerHTML = '';
        if (currentFilter === 'queued') applyFilters();
        return;
    }
    panel.classList.add('show');
    let totalChecks = 0;
    const chips = [];
    customQueue.forEach((entry, gid) => {
        const card = document.querySelector(`.card[data-id="${gid}"]`);
        if (card) card.classList.add('in-queue');
        const sIds = Array.from(entry.storeIds);
        totalChecks += sIds.length;
        const names = sIds.map(id => STORES_MAP[String(id)] || `#${id}`).join(', ');
        chips.push(`<div class="q-chip"><strong>${entry.title}</strong><span style="color:#c4b5fd;">${names}</span><button type="button" onclick="removeFromQueue(${gid})">✕</button></div>`);
    });
    summary.textContent = `Queue: ${customQueue.size} παιχνίδια (${totalChecks} checks)`;
    container.innerHTML = chips.join('');
    if (currentFilter === 'queued') applyFilters();
}
function addGameToQueue(gameId) {
    const card = document.querySelector(`.card[data-id="${gameId}"]`);
    if (!card) return;
    let storeIds = Array.from(document.querySelectorAll(`.card-store-cb[data-game-id="${gameId}"]:checked`)).map(cb => parseInt(cb.dataset.storeId, 10));
    if (!storeIds.length) storeIds = getSelectedGlobalStoreIds();
    if (!storeIds.length) { showToast('Επίλεξε καταστήματα πρώτα.'); return; }
    const title = card.dataset.title || `Game #${gameId}`;
    if (customQueue.has(gameId)) storeIds.forEach(sid => customQueue.get(gameId).storeIds.add(sid));
    else customQueue.set(gameId, { title, storeIds: new Set(storeIds) });
    document.querySelectorAll(`.card-store-cb[data-game-id="${gameId}"]:checked`).forEach(cb => cb.checked = false);
    updateCardStoreSelectionButton(gameId);
    renderQueuePanel();
    showToast(`Προστέθηκε στο Queue: ${title}`);
}
function removeFromQueue(gameId) { customQueue.delete(gameId); renderQueuePanel(); }
function clearCustomQueue() { customQueue.clear(); renderQueuePanel(); }
async function runCustomQueue(forceRefresh = false) {
    if (!customQueue.size) return;
    const entries = [], gameIds = [];
    customQueue.forEach((val, gid) => { entries.push({ game_id: gid, store_ids: Array.from(val.storeIds) }); gameIds.push(gid); });
    const res = await fetch('/api/scan-queue', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ entries, force_refresh: !!forceRefresh }) });
    const data = await res.json();
    if (!data.ok) { showToast(data.message); return; }
    clearCustomQueue();
    await waitUntilIdleAndRefresh(gameIds);
}
async function toggleAutoWatch() {
    const res = await fetch('/api/auto-watch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    const data = await res.json();
    if (data.ok) {
        const btn = document.getElementById('btnAutoWatch');
        btn.textContent = `Auto-Watch: ${data.enabled ? 'ON' : 'OFF'}`;
        btn.classList.toggle('on', data.enabled);
        btn.classList.toggle('off', !data.enabled);
        showToast(`Auto-Watch ${data.enabled ? 'ενεργοποιήθηκε' : 'απενεργοποιήθηκε'}`);
    }
}
function updateSelectionUI() {
    const count = selectedIds.size;
    const panel = document.getElementById('bulkPanel');
    const summary = document.getElementById('bulkSummary');
    if (count > 0) { panel.classList.add('show'); summary.textContent = `Επιλεγμένα: ${count} παιχνίδια`; }
    else panel.classList.remove('show');
}
async function bulkSetStatus(statusVal) {
    const ids = Array.from(selectedIds);
    if (!ids.length) return;
    await fetch('/api/bulk-update', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game_ids: ids, status: statusVal }) });
    ids.forEach(gid => {
        document.querySelectorAll(`[data-id="${gid}"]`).forEach(el => {
            el.dataset.status = statusVal;
            el.classList.remove('st-owned', 'st-wanted');
            if (statusVal === 'owned') el.classList.add('st-owned');
            if (statusVal === 'wanted') el.classList.add('st-wanted');
            el.querySelectorAll('.seg-btn.own, .t-btn.own').forEach(b => b.classList.toggle('on', statusVal === 'owned'));
            el.querySelectorAll('.seg-btn.want, .t-btn.want').forEach(b => b.classList.toggle('on', statusVal === 'wanted'));
        });
    });
    await refreshCardsData(ids);
    showToast(`Ενημερώθηκαν ${ids.length} παιχνίδια`);
}
async function bulkSetTarget() {
    const ids = Array.from(selectedIds);
    if (!ids.length) return;
    const raw = document.getElementById('bulkTargetInput').value;
    const val = raw !== '' ? parseFloat(raw) : null;
    await fetch('/api/bulk-update', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game_ids: ids, target_price: val, has_target: true }) });
    ids.forEach(gid => {
        const card = document.querySelector(`.card[data-id="${gid}"]`);
        if (card) card.querySelector('.inp-target').value = val !== null && !isNaN(val) ? String(val) : '';
    });
    await refreshCardsData(ids);
    showToast(`Ορίστηκε Target € σε ${ids.length} παιχνίδια`);
}
function selectAllVisible() {
    const sourceEls = currentView === 'table' ? tableRows : cards;
    sourceEls.forEach(el => {
        if (el.style.display !== 'none') {
            const gid = parseInt(el.dataset.id, 10);
            selectedIds.add(gid);
            syncSelectionForId(gid, true);
        }
    });
    updateSelectionUI();
}
function clearSelection() {
    selectedIds.clear();
    document.querySelectorAll('.game-select-cb').forEach(cb => cb.checked = false);
    cards.forEach(c => c.classList.remove('is-selected'));
    updateSelectionUI();
    if (currentFilter === 'selected') applyFilters();
}
function syncSelectionForId(gid, checked) {
    document.querySelectorAll(`.game-select-cb[data-id="${gid}"]`).forEach(cb => cb.checked = checked);
    const card = document.querySelector(`.card[data-id="${gid}"]`);
    if (card) card.classList.toggle('is-selected', checked);
}
function resetFilters() {
    searchInput.value = '';
    platformFilter.value = 'all';
    cartFilter.value = 'all';
    releaseFilter.value = 'all';
    priceStateFilter.value = 'all';
    metaFilter.value = 'all';
    maxPriceFilter.value = '';
    sortSelect.value = 'title_asc';
    currentFilter = 'all';
    tabs.forEach(b => b.classList.toggle('active', b.dataset.filter === 'all'));
    applySort();
    applyFilters();
}
function compareItems(a, b) {
    const mode = sortSelect.value;
    if (mode === 'price_asc') return parseFloat(a.dataset.minprice) - parseFloat(b.dataset.minprice);
    if (mode === 'meta_desc') return parseInt(b.dataset.meta, 10) - parseInt(a.dataset.meta, 10);
    if (mode === 'date_desc') {
        const da = a.dataset.reldate === 'TBA' ? '0000-00-00' : a.dataset.reldate;
        const db = b.dataset.reldate === 'TBA' ? '0000-00-00' : b.dataset.reldate;
        return db.localeCompare(da);
    }
    if (mode === 'msrp_asc') return parseFloat(a.dataset.msrp) - parseFloat(b.dataset.msrp);
    return (a.dataset.title || '').localeCompare(b.dataset.title || '');
}
function applySort() {
    [...cards].sort(compareItems).forEach(c => gamesGrid.appendChild(c));
    [...tableRows].sort(compareItems).forEach(r => tableBody.appendChild(r));
}
function matchesCurrentFilters(el) {
    const gid = parseInt(el.dataset.id, 10);
    const q = normStr(searchInput.value.trim());
    const plat = platformFilter.value;
    const cart = cartFilter.value;
    const rel = releaseFilter.value;
    const pState = priceStateFilter.value;
    const minMeta = metaFilter.value === 'all' ? -1 : parseInt(metaFilter.value, 10);
    const maxPrice = maxPriceFilter.value !== '' ? parseFloat(maxPriceFilter.value) : null;
    const cStatus = el.dataset.status;
    const cPlat = el.dataset.platform;
    const cCart = el.dataset.cart;
    const cRel = el.dataset.release;
    const cDeal = el.dataset.deal === '1';
    const cDrop = el.dataset.drop === '1';
    const cFresh = el.dataset.fresh === '1';
    const cMeta = parseInt(el.dataset.meta, 10);
    const cMinPrice = parseFloat(el.dataset.minprice);
    const cHasPrice = el.dataset.hasprice === '1';
    const cHasNew = el.dataset.hasnew === '1';
    const cHasUsed = el.dataset.hasused === '1';
    const cText = normStr(el.dataset.search);

    let matchStatus = true;
    if (currentFilter === 'owned') matchStatus = (cStatus === 'owned');
    else if (currentFilter === 'wanted') matchStatus = (cStatus === 'wanted');
    else if (currentFilter === 'missing') matchStatus = (cStatus !== 'owned');
    else if (currentFilter === 'deals') matchStatus = cDeal;
    else if (currentFilter === 'drops') matchStatus = cDrop;
    else if (currentFilter === 'fresh') matchStatus = cFresh;
    else if (currentFilter === 'queued') matchStatus = customQueue.has(gid);
    else if (currentFilter === 'selected') matchStatus = selectedIds.has(gid);

    const matchPlat = (plat === 'all') || (cPlat === plat) || (plat === 'sw2' && cPlat === 'sw2e');
    const matchCart = (cart === 'all') || (cCart === cart);
    const matchRel = (rel === 'all') || (cRel === rel);
    let matchPriceState = true;
    if (pState === 'any_price') matchPriceState = cHasPrice;
    else if (pState === 'has_new') matchPriceState = cHasNew;
    else if (pState === 'has_used') matchPriceState = cHasUsed;
    else if (pState === 'no_price') matchPriceState = !cHasPrice;

    const matchMeta = (minMeta === -1) || (cMeta >= minMeta);
    const matchMaxPrice = (maxPrice === null || isNaN(maxPrice)) || (cHasPrice && cMinPrice <= maxPrice);
    const matchText = !q || cText.includes(q);
    return matchStatus && matchPlat && matchCart && matchRel && matchPriceState && matchMeta && matchMaxPrice && matchText;
}
function applyFilters() {
    let visibleCount = 0;
    cards.forEach(card => {
        const show = matchesCurrentFilters(card);
        card.style.display = show ? 'flex' : 'none';
        if (currentView === 'grid' && show) visibleCount++;
    });
    tableRows.forEach(row => {
        const show = matchesCurrentFilters(row);
        row.style.display = show ? 'table-row' : 'none';
        if (currentView === 'table' && show) visibleCount++;
    });
    document.getElementById('st-visible').textContent = visibleCount;
    const emptyState = document.getElementById('emptyState');
    if (emptyState) emptyState.hidden = visibleCount !== 0;
}
function updateStats() {
    const total = cards.length;
    const owned = cards.filter(c => c.dataset.status === 'owned').length;
    const wanted = cards.filter(c => c.dataset.status === 'wanted').length;
    const deals = cards.filter(c => c.dataset.deal === '1').length;
    const drops = cards.filter(c => c.dataset.drop === '1').length;
    document.getElementById('st-owned').textContent = owned;
    document.getElementById('st-wanted').textContent = wanted;
    document.getElementById('st-deals').textContent = deals;
    document.getElementById('st-drops').textContent = drops;
    document.getElementById('st-pct').textContent = total ? ((owned / total) * 100).toFixed(1) + '%' : '0%';
}
function updateCardStoreSelectionButton(gameId) {
    const checked = document.querySelectorAll(`.card-store-cb[data-game-id="${gameId}"]:checked`);
    const card = document.querySelector(`.card[data-id="${gameId}"]`);
    if (card) {
        const cntSpan = card.querySelector('.sel-st-cnt');
        if (cntSpan) cntSpan.textContent = checked.length;
    }
    const btn = document.getElementById(`card-scan-btn-${gameId}`);
    if (!btn) return;
    if (checked.length > 0) { btn.style.display = 'inline-block'; btn.textContent = `↻ Τώρα (${checked.length})`; }
    else btn.style.display = 'none';
}
async function refreshCardsData(gameIds) {
    if (!gameIds || !gameIds.length) return;
    const res = await fetch('/api/games-data', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game_ids: gameIds }) });
    const payload = await res.json();
    if (!payload.ok) return;
    payload.games.forEach(g => {
        document.querySelectorAll(`[data-id="${g.id}"]`).forEach(el => {
            el.dataset.deal = g.has_deal ? '1' : '0';
            el.dataset.drop = g.has_price_drop ? '1' : '0';
            el.dataset.fresh = g.has_fresh_cache ? '1' : '0';
            el.dataset.minprice = g.min_price !== null ? g.min_price : 999999;
            el.dataset.hasprice = g.min_price !== null ? '1' : '0';
            el.dataset.hasnew = g.has_new ? '1' : '0';
            el.dataset.hasused = g.has_used ? '1' : '0';
            const dealSlot = el.querySelector('.deal-slot');
            if (dealSlot) {
                let badges = '';
                if (g.has_deal) badges += '<span class="deal-badge">DEAL</span>';
                if (g.has_price_drop && !g.has_deal) badges += '<span class="drop-pill">DROP</span>';
                dealSlot.innerHTML = badges;
            }
        });
        const sumWrap = document.getElementById(`summary-${g.id}`);
        if (sumWrap && g.summary_html) sumWrap.innerHTML = g.summary_html;
        const storeList = document.getElementById(`stores-${g.id}`);
        if (storeList && g.stores_html) storeList.innerHTML = g.stores_html;
        const tNew = document.getElementById(`t-new-${g.id}`);
        if (tNew) tNew.textContent = g.best_new_text || '—';
        const tUsed = document.getElementById(`t-used-${g.id}`);
        if (tUsed) tUsed.textContent = g.best_used_text || '—';
        updateCardStoreSelectionButton(g.id);
    });
    updateStats();
    applySort();
    applyFilters();
    if (activeDrawerGameId && gameIds.includes(activeDrawerGameId)) await openDetailDrawer(activeDrawerGameId, true);
}
async function persistCard(card) {
    const id = parseInt(card.dataset.id, 10);
    const status = card.dataset.status;
    const targetRaw = card.querySelector('.inp-target').value;
    const target_price = targetRaw !== '' ? parseFloat(targetRaw) : null;
    const notes = card.querySelector('.inp-notes').value;
    await fetch('/api/update', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game_id: id, status, target_price, notes }) });
    await refreshCardsData([id]);
}
async function quickToggleStatus(gameId, statusName) {
    const card = document.querySelector(`.card[data-id="${gameId}"]`);
    if (!card) return;
    const nextStatus = card.dataset.status === statusName ? 'none' : statusName;
    card.dataset.status = nextStatus;
    document.querySelectorAll(`[data-id="${gameId}"]`).forEach(el => {
        el.dataset.status = nextStatus;
        el.classList.remove('st-owned', 'st-wanted');
        if (nextStatus === 'owned') el.classList.add('st-owned');
        if (nextStatus === 'wanted') el.classList.add('st-wanted');
        el.querySelectorAll('.seg-btn.own, .t-btn.own').forEach(b => b.classList.toggle('on', nextStatus === 'owned'));
        el.querySelectorAll('.seg-btn.want, .t-btn.want').forEach(b => b.classList.toggle('on', nextStatus === 'wanted'));
    });
    await persistCard(card);
}
function renderPriceChartSvg(historyItems) {
    const pts = [...historyItems].reverse().filter(h => typeof h.price_eur === 'number' && h.price_eur > 0);
    if (pts.length < 2) return '<div style="font-size:0.78rem;color:var(--muted);">Απαιτούνται τουλάχιστον 2 καταγραφές τιμής για διάγραμμα.</div>';
    const w = 600, h = 145, pad = 22;
    const prices = pts.map(p => p.price_eur);
    const minP = Math.min(...prices), maxP = Math.max(...prices);
    const span = Math.max(1, maxP - minP);
    const coords = pts.map((p, idx) => {
        const x = pad + (idx / (pts.length - 1)) * (w - pad * 2);
        const y = h - pad - ((p.price_eur - minP) / span) * (h - pad * 2);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    return `<div style="display:flex;justify-content:space-between;font-size:0.72rem;color:var(--muted);margin-bottom:6px;"><span>Min: <strong style="color:#86efac;">${minP.toFixed(2)}€</strong></span><span>Max: <strong style="color:#93c5fd;">${maxP.toFixed(2)}€</strong></span></div><svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block;"><polyline fill="none" stroke="#4f7cff" stroke-width="2.5" points="${coords.join(' ')}" /></svg>`;
}
async function openDetailDrawer(gameId, silent = false) {
    activeDrawerGameId = gameId;
    const res = await fetch(`/api/history?game_id=${gameId}`);
    const data = await res.json();
    if (!data.ok || !data.game) { if (!silent) showToast('Δεν βρέθηκαν λεπτομέρειες.'); return; }
    const g = data.game;
    document.getElementById('drawerTitle').textContent = g.title;
    document.getElementById('drawerSub').textContent = `${g.developer || 'Unknown'} · ${g.platforms || 'Switch 1'} · ${g.release_date || 'TBA'}`;
    document.getElementById('drawerForceBtn').onclick = () => scanSingleGame(gameId, true);
    const specPairs = [
        ['Metascore', g.metascore ?? '—'],
        ['MSRP', g.msrp_amount ? `${Number(g.msrp_amount).toFixed(2)}€` : '—'],
        ['Target', g.target_price ? `${Number(g.target_price).toFixed(2)}€` : '—'],
        ['Cart / Code', `${g.cart_type || '—'} (${g.cart_code || '—'})`],
        ['Main Story', g.playtime_main_hours ? `${g.playtime_main_hours}h` : '—'],
        ['Players', g.local_players || '—'],
    ];
    document.getElementById('drawerSpecs').innerHTML = specPairs.map(([k, v]) => `<div class="spec-item"><span>${k}</span><strong>${v}</strong></div>`).join('');
    if (g.summary) { document.getElementById('drawerSummaryWrap').style.display = 'block'; document.getElementById('drawerSummary').textContent = g.summary; }
    else document.getElementById('drawerSummaryWrap').style.display = 'none';
    const activeListings = (data.listings || []).filter(l => Number(l.price_eur) > 0);
    if (!activeListings.length) document.getElementById('drawerListings').innerHTML = '<div style="font-size:0.78rem;color:var(--muted);">Δεν υπάρχουν ενεργές καταχωρήσεις τιμών.</div>';
    else {
        const lRows = activeListings.map(l => `<tr><td><strong>${l.store_name}</strong> (${l.condition_type})</td><td style="max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${l.listing_title || ''}">${l.listing_title || '—'}</td><td><strong style="color:#86efac;">${Number(l.price_eur).toFixed(2)}€</strong></td><td>${l.listing_url ? `<a href="${l.listing_url}" target="_blank" rel="noopener">Άνοιγμα</a>` : '—'}</td></tr>`).join('');
        document.getElementById('drawerListings').innerHTML = `<table class="hist-table"><thead><tr><th>Κατάστημα</th><th>Αγγελία</th><th>Τιμή</th><th>Link</th></tr></thead><tbody>${lRows}</tbody></table>`;
    }
    document.getElementById('drawerChart').innerHTML = renderPriceChartSvg(data.history || []);
    if (!data.history || !data.history.length) document.getElementById('drawerHistoryTable').innerHTML = '<div style="font-size:0.78rem;color:var(--muted);">Δεν υπάρχουν ιστορικές καταγραφές τιμής.</div>';
    else {
        const hRows = data.history.map(h => `<tr><td>${h.recorded_at || ''}</td><td>${h.store_name} (${h.condition_type})</td><td><strong>${Number(h.price_eur).toFixed(2)}€</strong></td><td>${h.listing_url ? `<a href="${h.listing_url}" target="_blank" rel="noopener">Αγγελία</a>` : '—'}</td></tr>`).join('');
        document.getElementById('drawerHistoryTable').innerHTML = `<table class="hist-table"><thead><tr><th>Ημερομηνία</th><th>Κατάστημα</th><th>Τιμή</th><th>Πηγή</th></tr></thead><tbody>${hRows}</tbody></table>`;
    }
    document.getElementById('detailDrawer').classList.add('open');
}
function closeDetailDrawer() { activeDrawerGameId = null; document.getElementById('detailDrawer').classList.remove('open'); }
async function triggerCatalog() {
    const res = await fetch('/api/trigger', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ target: 'catalog' }) });
    const data = await res.json();
    showToast(data.message || 'Εκκίνηση');
}
async function scanSingleGame(gameId, forceRefresh = false) {
    const storeIds = getSelectedGlobalStoreIds();
    if (!storeIds.length) { showToast('Επίλεξε καταστήματα πρώτα.'); return; }
    const res = await fetch('/api/scan-batch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scope: 'custom', game_ids: [gameId], store_ids: storeIds, force_refresh: !!forceRefresh }) });
    const data = await res.json();
    if (!data.ok) { showToast(data.message); return; }
    await waitUntilIdleAndRefresh([gameId]);
}
async function scanGames(scope, forceRefresh = false) {
    const storeIds = getSelectedGlobalStoreIds();
    if (!storeIds.length) { showToast('Επίλεξε καταστήματα πρώτα.'); return; }
    let gameIds = [];
    if (scope === 'selected') { gameIds = Array.from(selectedIds); if (!gameIds.length) return; }
    else if (scope === 'wanted') { gameIds = cards.filter(c => c.dataset.status === 'wanted').map(c => parseInt(c.dataset.id, 10)); if (!gameIds.length) { showToast('Η Watchlist είναι άδεια.'); return; } }
    else if (scope === 'all') {
        const label = forceRefresh ? 'FORCE έλεγχος χωρίς cache' : 'έλεγχος (με cache)';
        if (!confirm(`Να ξεκινήσει ${label} για ${cards.length} games σε ${storeIds.length} καταστήματα;`)) return;
        gameIds = cards.map(c => parseInt(c.dataset.id, 10));
    }
    const res = await fetch('/api/scan-batch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scope, game_ids: gameIds, store_ids: storeIds, force_refresh: !!forceRefresh }) });
    const data = await res.json();
    if (!data.ok) { showToast(data.message); return; }
    await waitUntilIdleAndRefresh(gameIds);
}
async function waitUntilIdleAndRefresh(gameIds) {
    while (true) {
        await new Promise(r => setTimeout(r, 1200));
        const stRes = await fetch('/api/status');
        const st = await stRes.json();
        updateProgressUI(st);
        if (!st.prices_running) { await refreshCardsData(gameIds); showToast('Ο έλεγχος ολοκληρώθηκε.'); break; }
    }
}
function updateProgressUI(st) {
    const panel = document.getElementById('progressPanel');
    const lbl = document.getElementById('progressLabel');
    const eta = document.getElementById('progressEta');
    const fill = document.getElementById('progressFill');
    const isRunning = (st.prices_running || st.catalog_running) && st.progress_total > 0;
    if (!isRunning) { panel.classList.remove('show'); fill.style.width = '0%'; return; }
    panel.classList.add('show');
    const comp = st.progress_completed, tot = st.progress_total;
    const pct = Math.min(100, Math.round((comp / tot) * 100));
    lbl.textContent = `${st.active_task} · ${comp}/${tot} (${pct}%)`;
    fill.style.width = `${pct}%`;
    eta.textContent = (comp > 0 && st.eta_text) ? `ETA ${st.eta_text}` : '';
}
document.addEventListener('change', e => { const cb = e.target.closest('.card-store-cb'); if (cb) updateCardStoreSelectionButton(parseInt(cb.dataset.gameId, 10)); });
document.addEventListener('click', async e => {
    const qBtn = e.target.closest('.btn-add-queue');
    if (qBtn) { addGameToQueue(parseInt(qBtn.dataset.gameId, 10)); return; }
    const sBtn = e.target.closest('.btn-store-scan, .btn-store-force');
    if (sBtn) {
        const gid = parseInt(sBtn.dataset.gameId, 10), sid = parseInt(sBtn.dataset.storeId, 10);
        const forceRefresh = sBtn.classList.contains('btn-store-force');
        sBtn.classList.add('spinning');
        try {
            const res = await fetch('/api/scan-batch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scope: 'custom', game_ids: [gid], store_ids: [sid], force_refresh: forceRefresh }) });
            const data = await res.json();
            if (!data.ok) { showToast(data.message); sBtn.classList.remove('spinning'); return; }
            await waitUntilIdleAndRefresh([gid]);
        } catch (err) { sBtn.classList.remove('spinning'); }
        return;
    }
    const mBtn = e.target.closest('.btn-card-selected-stores');
    if (mBtn) {
        const gid = parseInt(mBtn.dataset.gameId, 10);
        const storeIds = Array.from(document.querySelectorAll(`.card-store-cb[data-game-id="${gid}"]:checked`)).map(cb => parseInt(cb.dataset.storeId, 10));
        if (!storeIds.length) return;
        mBtn.disabled = true;
        try {
            const res = await fetch('/api/scan-batch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scope: 'custom', game_ids: [gid], store_ids: storeIds, force_refresh: false }) });
            const data = await res.json();
            if (!data.ok) { showToast(data.message); return; }
            await waitUntilIdleAndRefresh([gid]);
        } finally { mBtn.disabled = false; updateCardStoreSelectionButton(gid); }
    }
});
setInterval(async () => {
    try {
        const res = await fetch('/api/status');
        const st = await res.json();
        document.getElementById('syncStatus').textContent = `Cat ${st.last_catalog_run} · Prc ${st.last_prices_run}`;
        updateProgressUI(st);
    } catch (e) {}
}, 1500);
tabs.forEach(btn => { btn.addEventListener('click', () => { tabs.forEach(b => b.classList.remove('active')); btn.classList.add('active'); currentFilter = btn.dataset.filter; applyFilters(); }); });
searchInput.addEventListener('input', applyFilters);
clearSearch.addEventListener('click', () => { searchInput.value = ''; applyFilters(); searchInput.focus(); });
platformFilter.addEventListener('change', applyFilters);
cartFilter.addEventListener('change', applyFilters);
releaseFilter.addEventListener('change', applyFilters);
priceStateFilter.addEventListener('change', applyFilters);
metaFilter.addEventListener('change', applyFilters);
maxPriceFilter.addEventListener('input', applyFilters);
sortSelect.addEventListener('change', () => { applySort(); applyFilters(); });
document.addEventListener('keydown', e => {
    if (e.key === '/' && document.activeElement !== searchInput) { e.preventDefault(); searchInput.focus(); }
    if (e.key === 'Escape') closeDetailDrawer();
});
document.querySelectorAll('.game-select-cb').forEach(cb => {
    cb.addEventListener('change', () => {
        const gid = parseInt(cb.dataset.id, 10);
        if (cb.checked) selectedIds.add(gid); else selectedIds.delete(gid);
        syncSelectionForId(gid, cb.checked);
        updateSelectionUI();
        if (currentFilter === 'selected') applyFilters();
    });
});
cards.forEach(card => {
    const btnOwn = card.querySelector('.own');
    const btnWant = card.querySelector('.want');
    const inpTarget = card.querySelector('.inp-target');
    const inpNotes = card.querySelector('.inp-notes');
    function setStatus(newStatus) {
        const finalStatus = (card.dataset.status === newStatus) ? 'none' : newStatus;
        const gid = parseInt(card.dataset.id, 10);
        card.dataset.status = finalStatus;
        card.classList.remove('st-owned', 'st-wanted');
        btnOwn.classList.remove('on'); btnWant.classList.remove('on');
        if (finalStatus === 'owned') { card.classList.add('st-owned'); btnOwn.classList.add('on'); }
        else if (finalStatus === 'wanted') { card.classList.add('st-wanted'); btnWant.classList.add('on'); }
        document.querySelectorAll(`.t-row[data-id="${gid}"]`).forEach(r => {
            r.dataset.status = finalStatus;
            r.classList.remove('st-owned', 'st-wanted');
            if (finalStatus === 'owned') r.classList.add('st-owned');
            if (finalStatus === 'wanted') r.classList.add('st-wanted');
            r.querySelectorAll('.t-btn.own').forEach(b => b.classList.toggle('on', finalStatus === 'owned'));
            r.querySelectorAll('.t-btn.want').forEach(b => b.classList.toggle('on', finalStatus === 'wanted'));
        });
        persistCard(card);
    }
    btnOwn.addEventListener('click', () => setStatus('owned'));
    btnWant.addEventListener('click', () => setStatus('wanted'));
    inpTarget.addEventListener('change', () => persistCard(card));
    inpNotes.addEventListener('change', () => persistCard(card));
});
