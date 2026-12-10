import html
import json

from switch_watch.config import DEFAULT_CACHE_TTL_SECONDS, DEFAULT_STORES_CHECKED, os
from switch_watch import db
from switch_watch import state

def render_price_summary_html(game: dict) -> str:
    new_p = f"{game['best_new_price']:.2f}€" if game.get("best_new_price") is not None else "—"
    used_p = f"{game['best_used_price']:.2f}€" if game.get("best_used_price") is not None else "—"
    disc = game.get("discount_pct")
    disc_badge = f'<span class="msrp-save">-{disc}% MSRP</span>' if disc and disc > 0 else ""
    drop_badge = '<span class="drop-badge">↓ DROP</span>' if game.get("has_price_drop") else ""
    return f"""
    <div class="price-summary">
        <div class="price-box">
            <div class="pb-top"><span>Best New</span>{disc_badge}</div>
            <strong>{new_p}</strong>
        </div>
        <div class="price-box">
            <div class="pb-top"><span>Best Used</span>{drop_badge}</div>
            <strong>{used_p}</strong>
        </div>
    </div>
    """


def render_store_rows_html(game_id: int, stores: list[dict]) -> str:
    rows = []
    for st in stores:
        sid = st["store_id"]
        sname = html.escape(st["store_name"])
        cond = st["condition_type"]
        cond_cls = "new" if cond == "New" else "used"

        age_html = ""
        if st.get("cache_age"):
            age_cls = "fresh" if st.get("is_fresh") else "stale"
            age_html = f'<span class="age {age_cls}">{html.escape(st["cache_age"])}</span>'

        if st["price_eur"] is not None:
            url = html.escape(st["listing_url"])
            ltitle = html.escape(st["listing_title"] or "")
            p_str = f"{st['price_eur']:.2f}€"
            link_cls = "price-link"
            if st["is_deal"]:
                link_cls += " deal"
            elif st["is_best"]:
                link_cls += " best"
            drop_tag = '<span class="mini-drop" title="Πτώση τιμής σε σχέση με προηγούμενο έλεγχο">↓</span>' if st.get("price_dropped") else ""
            right_html = f'{age_html}{drop_tag}<a href="{url}" target="_blank" rel="noopener" class="{link_cls}" title="{ltitle}">{p_str}</a>'
        else:
            err_tag = '<span class="err-tag" title="Σφάλμα ή timeout κατά τον έλεγχο">err</span>' if st.get("last_status") == "error" else ""
            right_html = f'{age_html}{err_tag}<span class="price-none">—</span>'

        rows.append(f"""
        <div class="s-row" data-store-id="{sid}">
            <label class="s-left">
                <input type="checkbox" class="card-store-cb" data-game-id="{game_id}" data-store-id="{sid}">
                <span class="dot {cond_cls}"></span>
                <span class="s-name">{sname}</span>
            </label>
            <div class="s-right">
                {right_html}
                <button type="button" class="btn-mini-refresh btn-store-scan" data-game-id="{game_id}" data-store-id="{sid}" title="Έλεγχος {sname} (Cache TTL)">↻</button>
                <button type="button" class="btn-mini-refresh btn-store-force" data-game-id="{game_id}" data-store-id="{sid}" title="Άμεσος έλεγχος χωρίς cache (Force)">⚡</button>
            </div>
        </div>
        """)
    return "".join(rows)


def render_html(games: list[dict], all_stores: list[dict]) -> str:
    total_games = len(games)
    owned_count = sum(1 for g in games if g["user_status"] == "owned")
    wanted_count = sum(1 for g in games if g["user_status"] == "wanted")
    deals_count = sum(1 for g in games if g["has_deal"])
    drops_count = sum(1 for g in games if g["has_price_drop"])
    pct = round((owned_count / total_games * 100), 1) if total_games else 0

    with state.STATE_LOCK:
        last_cat_str = db.fmt_ts(state.RUNTIME_STATE["last_catalog_run"])
        last_prc_str = db.fmt_ts(state.RUNTIME_STATE["last_prices_run"])
        auto_watch = state.RUNTIME_STATE["auto_watch_enabled"]
        ttl_hours = round(int(state.RUNTIME_STATE.get("cache_ttl_seconds", DEFAULT_CACHE_TTL_SECONDS)) / 3600, 1)

    stores_dict_json = json.dumps({str(s["id"]): s["name"] for s in all_stores}, ensure_ascii=False)
    checked_attr = "checked" if DEFAULT_STORES_CHECKED else ""
    initial_checked_count = len(all_stores) if DEFAULT_STORES_CHECKED else 0

    global_store_pills = []
    for st in all_stores:
        sid = st["id"]
        sname = html.escape(st["name"])
        cond = st["condition_type"].lower()
        global_store_pills.append(f"""
        <label class="store-chip {cond}">
            <input type="checkbox" class="global-store-cb" value="{sid}" data-cond="{cond}" {checked_attr}>
            <span>{sname}</span>
        </label>
        """)

    cards_html = []
    table_rows_html = []

    for g in games:
        gid = g["id"]
        title = html.escape(g["title"] or "")
        dev = html.escape(g["developer"] or "Unknown")
        rel_status = (g["release_status"] or "Unknown").lower()
        rel_date = html.escape(g["release_date"] or "TBA")
        platforms = g["platforms"] or "Switch 1"
        tags = g["tags"] or ""
        cart_type = g["cart_type"] or "Physical"
        cart_code = html.escape(g["cart_code"] or "—")
        msrp_num = g["msrp_amount"]
        msrp = f"{msrp_num:.2f}€" if msrp_num else "—"
        meta = g["metascore"]
        u_status = g["user_status"]
        target_val = f"{g['target_price']}" if g["target_price"] is not None else ""
        notes_val = html.escape(g["notes"] or "")

        img_src = f"/{g['image_local_path']}" if g["image_local_path"] and os.path.exists(g["image_local_path"]) else (g["image_url"] or "")

        is_sw2_ed = "Switch 2 Edition" in platforms
        is_sw2 = "Switch 2" in platforms
        plat_key = "sw2e" if is_sw2_ed else ("sw2" if is_sw2 else "sw1")
        plat_label = "Switch 2 Ed." if is_sw2_ed else ("Switch 2" if is_sw2 else "Switch 1")

        is_key_card = "key card" in cart_type.lower()
        is_deal = g["has_deal"]
        has_drop = g["has_price_drop"]
        deal_badge = '<span class="deal-badge">DEAL</span>' if is_deal else ""
        drop_flag = '<span class="drop-pill">DROP</span>' if has_drop and not is_deal else ""

        min_p = g["min_price"]
        has_new = g["best_new_price"] is not None
        has_used = g["best_used_price"] is not None
        has_fresh = g["has_fresh_cache"]
        new_p_txt = f"{g['best_new_price']:.2f}€" if has_new else "—"
        used_p_txt = f"{g['best_used_price']:.2f}€" if has_used else "—"
        checked_meta_txt = f" · Ελέγχθηκε {g['last_checked_age']}" if g.get("last_checked_age") else ""

        price_summary = render_price_summary_html(g)
        store_rows = render_store_rows_html(gid, g["stores"])
        search_blob = html.escape(f"{g['title']} {g['cart_code'] or ''} {g['developer'] or ''} {g['publisher'] or ''} {tags} {g['notes'] or ''}")

        common_attrs = f"""
            data-id="{gid}"
            data-title="{title}"
            data-status="{u_status}"
            data-release="{rel_status}"
            data-reldate="{rel_date}"
            data-platform="{plat_key}"
            data-cart="{'keycard' if is_key_card else 'fullcart'}"
            data-deal="{'1' if is_deal else '0'}"
            data-drop="{'1' if has_drop else '0'}"
            data-fresh="{'1' if has_fresh else '0'}"
            data-meta="{meta if meta is not None else -1}"
            data-minprice="{min_p if min_p is not None else 999999}"
            data-hasprice="{'1' if min_p is not None else '0'}"
            data-hasnew="{'1' if has_new else '0'}"
            data-hasused="{'1' if has_used else '0'}"
            data-msrp="{msrp_num if msrp_num is not None else 999999}"
            data-search="{search_blob}"
        """

        cards_html.append(f"""
        <article class="card st-{u_status}" {common_attrs}>
            <div class="cover" onclick="openDetailDrawer({gid})" style="cursor:pointer;">
                <img src="{html.escape(img_src)}" alt="{title}" loading="lazy">
                <div class="cover-overlay">
                    <div class="tags-left">
                        <span class="pill plat-{plat_key}">{plat_label}</span>
                        {f'<span class="pill meta">★ {meta}</span>' if meta else ''}
                    </div>
                    <label class="chk" title="Επιλογή" onclick="event.stopPropagation();">
                        <input type="checkbox" class="game-select-cb" data-id="{gid}">
                    </label>
                </div>
            </div>

            <div class="content">
                <div class="head-row">
                    <h3 title="{title}" onclick="openDetailDrawer({gid})" style="cursor:pointer;">{title}</h3>
                    <span class="deal-slot">{deal_badge}{drop_flag}</span>
                </div>
                <div class="meta-line">{dev} · {rel_date} · MSRP {msrp}</div>
                <div class="meta-line subtle">{html.escape(cart_type)} · {cart_code}{html.escape(checked_meta_txt)}</div>

                <div class="price-summary-wrap" id="summary-{gid}">
                    {price_summary}
                </div>

                <details class="stores-drawer">
                    <summary>Καταστήματα ({len(g['stores'])})</summary>
                    <div class="stores-body">
                        <div class="s-list" id="stores-{gid}">{store_rows}</div>
                        <div class="s-actions">
                            <button type="button" class="btn-q btn-add-queue" data-game-id="{gid}">
                                + Queue (<span class="sel-st-cnt">0</span>)
                            </button>
                            <button type="button" class="btn-now btn-card-selected-stores" id="card-scan-btn-{gid}" data-game-id="{gid}" style="display:none;">
                                ↻ Τώρα (0)
                            </button>
                            <button type="button" class="btn-force-game" onclick="scanSingleGame({gid}, true)" title="Ανανέωση όλων των επιλεγμένων καταστημάτων χωρίς cache">
                                ⚡ Force
                            </button>
                        </div>
                    </div>
                </details>

                <div class="seg-btns">
                    <button type="button" class="seg-btn own {'on' if u_status == 'owned' else ''}" data-action="owned">Owned</button>
                    <button type="button" class="seg-btn want {'on' if u_status == 'wanted' else ''}" data-action="wanted">Watchlist</button>
                </div>

                <div class="inputs-row">
                    <input type="number" step="0.5" min="0" placeholder="Target €" class="inp-target" value="{target_val}">
                    <input type="text" placeholder="Σημείωση..." class="inp-notes" value="{notes_val}">
                </div>

                <button type="button" class="btn-hist" onclick="openDetailDrawer({gid})">Λεπτομέρειες &amp; Ιστορικό</button>
            </div>
        </article>
        """)

        table_rows_html.append(f"""
        <tr class="t-row st-{u_status}" {common_attrs}>
            <td><input type="checkbox" class="game-select-cb" data-id="{gid}"></td>
            <td>
                <div class="t-title-wrap">
                    <span class="t-title" onclick="openDetailDrawer({gid})" style="cursor:pointer;">{title}</span>
                    <span class="deal-slot">{deal_badge}{drop_flag}</span>
                </div>
                <div class="t-sub">{plat_label} · {dev}</div>
            </td>
            <td class="t-num">{meta if meta is not None else '—'}</td>
            <td class="t-num" id="t-new-{gid}">{new_p_txt}</td>
            <td class="t-num" id="t-used-{gid}">{used_p_txt}</td>
            <td class="t-num">{target_val + '€' if target_val else '—'}</td>
            <td>
                <div class="t-actions">
                    <button type="button" class="t-btn own {'on' if u_status == 'owned' else ''}" onclick="quickToggleStatus({gid}, 'owned')">Owned</button>
                    <button type="button" class="t-btn want {'on' if u_status == 'wanted' else ''}" onclick="quickToggleStatus({gid}, 'wanted')">Watch</button>
                    <button type="button" class="t-btn" onclick="openDetailDrawer({gid})">Details</button>
                </div>
            </td>
        </tr>
        """)

    return f"""<!DOCTYPE html>
<html lang="el">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Collection &amp; Price Watcher</title>
<link rel="stylesheet" href="/static/app.css">
</head>
<body>
<header class="topbar">
    <div class="row-main">
        <div class="brand">
            <span class="logo">VAULT</span>
            <span>Price &amp; Collection</span>
            <span class="cache-badge">Cache {ttl_hours}h</span>
        </div>
        <div class="metrics">
            <span>Εμφάνιση: <b id="st-visible">{total_games}</b>/{total_games}</span>
            <span>Owned: <b id="st-owned">{owned_count}</b> (<span id="st-pct">{pct}%</span>)</span>
            <span>Watchlist: <b id="st-wanted">{wanted_count}</b></span>
            <span>Deals: <b id="st-deals">{deals_count}</b></span>
            <span>Drops: <b id="st-drops">{drops_count}</b></span>
            <span id="syncStatus">Cat {last_cat_str} · Prc {last_prc_str}</span>
        </div>
        <div class="toolbar-actions">
            <button type="button" class="btn active-view" id="btnViewGrid" onclick="setViewMode('grid')">Grid</button>
            <button type="button" class="btn" id="btnViewTable" onclick="setViewMode('table')">Table</button>
            <button type="button" class="btn" onclick="openAISettings()">✦ AI Agent / Evals</button>
            <button type="button" class="btn {'on' if auto_watch else 'off'}" id="btnAutoWatch" onclick="toggleAutoWatch()">
                Auto-Watch: {'ON' if auto_watch else 'OFF'}
            </button>
            <button type="button" class="btn" onclick="scanGames('wanted', false)">↻ Watchlist</button>
            <button type="button" class="btn" onclick="scanGames('wanted', true)" title="Αγνόηση cache για Watchlist">⚡ Force Watch</button>
            <button type="button" class="btn" onclick="scanGames('all', false)">↻ Όλα</button>
            <button type="button" class="btn" onclick="triggerCatalog()">↻ Κατάλογος</button>
            <a class="btn" href="/api/export.csv" download="collection_prices.csv">↓ CSV</a>
        </div>
    </div>
    <div class="banner" id="progressPanel">
        <div class="banner-head">
            <span id="progressLabel">Εκτέλεση...</span>
            <span id="progressEta" style="color:#60a5fa;"></span>
        </div>
        <div class="progress-bar"><div class="progress-val" id="progressFill"></div></div>
    </div>
    <div class="banner bulk-banner" id="bulkPanel">
        <div class="banner-head">
            <strong id="bulkSummary" style="color:#93c5fd;">Επιλεγμένα: 0</strong>
            <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
                <button type="button" class="btn" onclick="bulkSetStatus('owned')">Mark Owned</button>
                <button type="button" class="btn" onclick="bulkSetStatus('wanted')">Mark Watchlist</button>
                <button type="button" class="btn" onclick="bulkSetStatus('none')">Clear Status</button>
                <input type="number" step="0.5" min="0" id="bulkTargetInput" class="num-in" placeholder="Target €">
                <button type="button" class="btn" onclick="bulkSetTarget()">Set Target</button>
                <button type="button" class="btn primary" onclick="scanGames('selected', false)">↻ Έλεγχος</button>
                <button type="button" class="btn" onclick="scanGames('selected', true)">⚡ Force</button>
                <button type="button" class="btn" onclick="clearSelection()">✕</button>
            </div>
        </div>
    </div>
    <div class="banner queue-banner" id="queuePanel">
        <div class="banner-head">
            <strong id="queueSummary" style="color:#ddd6fe;">Queue: 0</strong>
            <div style="display:flex;gap:6px;">
                <button type="button" class="btn primary" onclick="runCustomQueue(false)">▶ Εκτέλεση</button>
                <button type="button" class="btn" onclick="runCustomQueue(true)">⚡ Force Queue</button>
                <button type="button" class="btn" onclick="clearCustomQueue()">Καθαρισμός</button>
            </div>
        </div>
        <div class="queue-chips" id="queueItemsContainer"></div>
    </div>
    <div class="filter-row">
        <div class="search-box">
            <input type="text" id="searchInput" placeholder="Αναζήτηση τίτλου, code, studio, tag ή σημείωση (/)...">
            <button type="button" id="clearSearch">✕</button>
        </div>
        <div class="tabs">
            <button type="button" class="tab active" data-filter="all">Όλα</button>
            <button type="button" class="tab" data-filter="owned">Owned</button>
            <button type="button" class="tab" data-filter="wanted">Watchlist</button>
            <button type="button" class="tab" data-filter="missing">Missing</button>
            <button type="button" class="tab" data-filter="deals">Deals</button>
            <button type="button" class="tab" data-filter="drops">Price Drops</button>
            <button type="button" class="tab" data-filter="fresh">Cached</button>
            <button type="button" class="tab" data-filter="queued">Queue</button>
            <button type="button" class="tab" data-filter="selected">Επιλεγμένα</button>
        </div>
        <select id="platformFilter">
            <option value="all">Κονσόλα</option>
            <option value="sw1">Switch 1</option>
            <option value="sw2">Switch 2</option>
            <option value="sw2e">Switch 2 Ed.</option>
        </select>
        <select id="cartFilter">
            <option value="all">Κασέτα</option>
            <option value="fullcart">Full Card</option>
            <option value="keycard">Key Card</option>
        </select>
        <select id="releaseFilter">
            <option value="all">Κυκλοφορία</option>
            <option value="released">Released</option>
            <option value="upcoming">Upcoming</option>
        </select>
        <select id="priceStateFilter">
            <option value="all">Τιμή</option>
            <option value="any_price">Με τιμή</option>
            <option value="has_new">Με New</option>
            <option value="has_used">Με Used</option>
            <option value="no_price">Χωρίς τιμή</option>
        </select>
        <select id="metaFilter">
            <option value="all">Meta</option>
            <option value="90">90+</option>
            <option value="85">85+</option>
            <option value="80">80+</option>
            <option value="75">75+</option>
        </select>
        <input type="number" id="maxPriceFilter" class="num-in" min="0" step="1" placeholder="Max €">
        <select id="sortSelect">
            <option value="title_asc">A–Z</option>
            <option value="price_asc">Τιμή ↑</option>
            <option value="meta_desc">Meta ↓</option>
            <option value="date_desc">Νεότερα</option>
            <option value="msrp_asc">MSRP ↑</option>
        </select>
        <button type="button" class="btn" onclick="selectAllVisible()">☑ Ορατά</button>
        <button type="button" class="btn" onclick="resetFilters()">↺ Reset</button>
    </div>
    <details class="stores-bar-wrap">
        <summary>Μαζικά καταστήματα (<span id="globalStoreCount">{initial_checked_count}</span>/{len(all_stores)})</summary>
        <div class="stores-bar-inner">
            <button type="button" class="mini-act" onclick="setGlobalStores('all')">Όλα</button>
            <button type="button" class="mini-act" onclick="setGlobalStores('none')">Κανένα</button>
            <button type="button" class="mini-act" onclick="setGlobalStores('new')">New</button>
            <button type="button" class="mini-act" onclick="setGlobalStores('used')">Used</button>
            {''.join(global_store_pills)}
        </div>
    </details>
    <div class="header-footnote">
        <span><kbd>/</kbd> για αναζήτηση</span>
        <span>Κλικ σε εξώφυλλο ή τίτλο για λεπτομέρειες και ιστορικό</span>
    </div>
</header>

<div id="aiSettingsModal" style="display:none;position:fixed;inset:0;z-index:200;background:rgba(0,0,0,.72);padding:20px;overflow:auto;">
  <div style="max-width:680px;margin:5vh auto;background:#151b29;border:1px solid #334155;border-radius:14px;padding:20px;color:#f1f5f9;box-shadow:0 20px 70px #0009;">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;"><h2 style="margin:0;">Multi-Model AI Agent · Search, Parsing &amp; Evals</h2><button class="btn" onclick="closeAISettings()">✕</button></div>
    <p style="color:#94a3b8;font-size:.85rem;line-height:1.5;">Ο AI agent σχεδιάζει αναζητήσεις ανά marketplace, επιλέγει υποψήφιες αγγελίες και σελίδες, εξάγει τίτλους και τιμές και αποφασίζει αν πρόκειται για το σωστό φυσικό παιχνίδι Switch 1 προς πώληση. Δεν εκτελούνται ντετερμινιστικοί κανόνες σημασιολογικού parsing. Παραμένουν μόνο τεχνικοί έλεγχοι προέλευσης URL/αποδεικτικών στοιχείων και πρόσβασης. Το AI είναι απαραίτητο για το scraping. Τα αποσπάσματα σελίδων αποστέλλονται στα model providers με τη σειρά προτεραιότητας. Αν ένα provider αποτύχει ή εξαντλήσει quota, γίνεται failover στο επόμενο.</p>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:14px 0;">
      <label style="font-size:.8rem;grid-column:1/-1;">Models σε σειρά προτεραιότητας (comma separated)<input id="aiModelInput" type="text" placeholder="freellmapi:auto,google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:openai/gpt-oss-120b,openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite" style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
      <label style="font-size:.8rem;">Google Gemini API key<input id="aiGoogleKeyInput" type="password" placeholder="AIza..." style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
      <label style="font-size:.8rem;">Groq API key<input id="aiGroqKeyInput" type="password" placeholder="gsk_..." style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
      <label style="font-size:.8rem;">OpenAI API key<input id="aiOpenAIKeyInput" type="password" placeholder="sk-..." style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
      <label style="font-size:.8rem;">Anthropic API key<input id="aiAnthropicKeyInput" type="password" placeholder="sk-ant-..." style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
      <label style="font-size:.8rem;">OpenRouter API key<input id="aiOpenRouterKeyInput" type="password" placeholder="sk-or-v1-..." style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
      <label style="font-size:.8rem;">Cerebras API key<input id="aiCerebrasKeyInput" type="password" placeholder="Cerebras API key" style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
      <label style="font-size:.8rem;grid-column:1/-1;">FreeLLMAPI unified API key<input id="aiFreeLLMAPIKeyInput" type="password" placeholder="freellmapi-..." style="display:block;width:100%;margin-top:5px;padding:9px;background:#0b0e14;color:#fff;border:1px solid #334155;border-radius:7px;"></label>
    </div>
    <label style="display:flex;align-items:center;gap:8px;font-size:.85rem;margin:10px 0;"><input type="checkbox" id="aiEnabledInput"> Ενεργοποίηση AI Agent (απαραίτητο για το scraping· αυξάνει χρόνο και κόστος API)</label>
    <div id="aiStatusText" style="font-size:.82rem;color:#94a3b8;margin:10px 0;">Φόρτωση κατάστασης...</div>
    <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;">
      <button class="btn primary" onclick="saveAISettings()">Αποθήκευση ρυθμίσεων</button>
      <button class="btn" onclick="runAIEvals()">▶ Run Evals</button>
      <button class="btn" onclick="rebuildAIIndex()">↻ Rebuild Index</button>
    </div>
    <pre id="aiEvalOutput" style="white-space:pre-wrap;max-height:260px;overflow:auto;background:#0b0e14;border:1px solid #253047;border-radius:8px;padding:12px;font-size:.76rem;color:#cbd5e1;margin-top:14px;"></pre>
    <p style="font-size:.72rem;color:#64748b;">Μπορείς να αποθηκεύσεις μόνιμα τα API keys σε αρχείο .env δίπλα στο .py. Το πρόγραμμα το φορτώνει αυτόματα στην εκκίνηση (οι μεταβλητές του shell έχουν προτεραιότητα). Υποστηρίζονται GOOGLE_API_KEY, GROQ_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY, OPENROUTER_API_KEY, CEREBRAS_API_KEY, FREELLMAPI_API_KEY, FREELLMAPI_BASE_URL, FREELLMAPI_MODEL, SWITCH_AI_MODELS και SWITCH_AI_*_RPM. Τα keys που εισάγονται από το UI ισχύουν μόνο μέχρι να κλείσει η διεργασία. Μην ανεβάζεις το .env στο GitHub.</p>
  </div>
</div>

<main class="grid" id="gamesGrid">
    {''.join(cards_html)}
</main>
<div class="empty-state" id="emptyState" hidden>
    <div class="empty-icon">⌕</div>
    <h2>Δεν βρέθηκαν παιχνίδια</h2>
    <p>Δοκίμασε διαφορετική αναζήτηση ή αφαίρεσε κάποια φίλτρα.</p>
    <button type="button" class="btn primary" onclick="resetFilters()">Καθαρισμός φίλτρων</button>
</div>
<section class="table-wrap" id="tableView" style="display:none;">
    <table class="data-table">
        <thead>
            <tr>
                <th style="width:34px;"></th>
                <th>Τίτλος</th>
                <th>Meta</th>
                <th>Best New</th>
                <th>Best Used</th>
                <th>Target</th>
                <th>Ενέργειες</th>
            </tr>
        </thead>
        <tbody id="tableBody">
            {''.join(table_rows_html)}
        </tbody>
    </table>
</section>
<div class="drawer-backdrop" id="detailDrawer" onclick="if(event.target===this)closeDetailDrawer()">
    <aside class="drawer">
        <div class="drawer-head">
            <div>
                <h2 id="drawerTitle">Λεπτομέρειες</h2>
                <div id="drawerSub" style="font-size:0.78rem;color:var(--muted);margin-top:4px;"></div>
            </div>
            <div style="display:flex;gap:6px;">
                <button type="button" class="btn" id="drawerForceBtn">⚡ Force Scan</button>
                <button type="button" class="btn" onclick="closeDetailDrawer()">✕</button>
            </div>
        </div>
        <div class="specs-grid" id="drawerSpecs"></div>
        <div class="drawer-section" id="drawerSummaryWrap" style="display:none;">
            <h3>Σύνοψη</h3>
            <div class="summary-box" id="drawerSummary"></div>
        </div>
        <div class="drawer-section">
            <h3>Τρέχουσες καταχωρήσεις καταστημάτων</h3>
            <div id="drawerListings"></div>
        </div>
        <div class="drawer-section">
            <h3>Διάγραμμα ιστορικού τιμών</h3>
            <div class="chart-box" id="drawerChart"></div>
        </div>
        <div class="drawer-section">
            <h3>Πρόσφατες καταγραφές τιμών</h3>
            <div id="drawerHistoryTable"></div>
        </div>
    </aside>
</div>
<div class="toast" id="toast"></div>
<script type="application/json" id="stores-map">{stores_dict_json}</script>
<script src="/static/app.js"></script>
</body>
</html>"""
