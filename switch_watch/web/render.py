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
<style>
:root {{
    --bg: #0b0e14;
    --panel: #111622;
    --card: #151b29;
    --card-2: #1c2436;
    --line: #253047;
    --line-soft: #1b2334;
    --text: #f1f5f9;
    --muted: #8a96ad;
    --accent: #4f7cff;
    --accent-2: #8b5cf6;
    --green: #22c55e;
    --amber: #eab308;
    --red: #ef4444;
    --cyan: #38bdf8;
}}
* {{ box-sizing: border-box; }}
body {{
    margin: 0;
    font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
}}
.topbar {{
    position: sticky;
    top: 0;
    z-index: 50;
    background: rgba(11, 14, 20, 0.94);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--line);
    padding: 12px 24px;
    display: flex;
    flex-direction: column;
    gap: 10px;
}}
.row-main {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
}}
.brand {{
    display: flex;
    align-items: center;
    gap: 9px;
    font-size: 0.98rem;
    font-weight: 700;
}}
.logo {{
    background: linear-gradient(135deg, var(--accent), var(--accent-2));
    color: #fff;
    font-size: 0.7rem;
    font-weight: 800;
    padding: 3px 7px;
    border-radius: 6px;
    letter-spacing: 0.04em;
}}
.cache-badge {{
    font-size: 0.7rem;
    color: #86efac;
    background: rgba(34, 197, 94, 0.12);
    border: 1px solid rgba(34, 197, 94, 0.28);
    padding: 2px 8px;
    border-radius: 999px;
}}
.metrics {{
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    font-size: 0.78rem;
    color: var(--muted);
}}
.metrics b {{ color: var(--text); font-weight: 700; }}
.toolbar-actions {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
}}
.btn {{
    background: var(--panel);
    border: 1px solid var(--line);
    color: var(--text);
    padding: 6px 11px;
    border-radius: 8px;
    font-size: 0.77rem;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    transition: background 0.15s, border-color 0.15s;
}}
.btn:hover {{ background: var(--card-2); border-color: #3b4a69; }}
.btn.primary {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
.btn.primary:hover {{ background: #3f6cf5; }}
.btn.on {{ background: rgba(34, 197, 94, 0.14); border-color: rgba(34, 197, 94, 0.45); color: #86efac; }}
.btn.off {{ color: var(--muted); }}
.btn.active-view {{ background: var(--card-2); border-color: var(--accent); color: #93c5fd; }}
.banner {{
    display: none;
    flex-direction: column;
    gap: 7px;
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 9px 14px;
}}
.banner.show {{ display: flex; }}
.banner-head {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    font-size: 0.79rem;
    gap: 10px;
}}
.progress-bar {{
    height: 6px;
    background: var(--card-2);
    border-radius: 999px;
    overflow: hidden;
}}
.progress-val {{
    height: 100%;
    width: 0%;
    background: var(--accent);
    transition: width 0.25s ease;
}}
.queue-banner {{
    border-color: rgba(139, 92, 246, 0.45);
    background: rgba(139, 92, 246, 0.08);
}}
.bulk-banner {{
    border-color: rgba(79, 124, 255, 0.5);
    background: rgba(79, 124, 255, 0.08);
}}
.queue-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.q-chip {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--card);
    border: 1px solid rgba(139, 92, 246, 0.4);
    padding: 4px 8px;
    border-radius: 7px;
    font-size: 0.73rem;
}}
.q-chip button {{
    background: none;
    border: none;
    color: #f87171;
    cursor: pointer;
    font-weight: 700;
    padding: 0;
}}
.filter-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 7px;
    align-items: center;
}}
.search-box {{
    position: relative;
    flex: 1;
    min-width: 210px;
}}
.search-box input {{
    width: 100%;
    background: var(--panel);
    border: 1px solid var(--line);
    color: var(--text);
    padding: 7px 28px 7px 11px;
    border-radius: 8px;
    font-size: 0.82rem;
}}
.search-box input:focus {{ outline: none; border-color: var(--accent); }}
.search-box button {{
    position: absolute;
    right: 6px;
    top: 50%;
    transform: translateY(-50%);
    background: none;
    border: none;
    color: var(--muted);
    cursor: pointer;
}}
.tabs {{ display: flex; flex-wrap: wrap; gap: 3px; }}
.tab {{
    background: transparent;
    border: 1px solid transparent;
    color: var(--muted);
    padding: 5px 9px;
    border-radius: 8px;
    font-size: 0.76rem;
    font-weight: 600;
    cursor: pointer;
}}
.tab:hover {{ color: var(--text); background: var(--panel); }}
.tab.active {{
    background: var(--card-2);
    border-color: var(--line);
    color: var(--text);
}}
select, .num-in {{
    background: var(--panel);
    border: 1px solid var(--line);
    color: var(--text);
    padding: 6px 8px;
    border-radius: 8px;
    font-size: 0.76rem;
}}
.num-in {{ width: 78px; }}
.stores-bar-wrap {{ font-size: 0.75rem; }}
.stores-bar-wrap summary {{
    cursor: pointer;
    color: var(--muted);
    font-weight: 600;
    user-select: none;
}}
.stores-bar-inner {{
    margin-top: 7px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    background: var(--panel);
    border: 1px solid var(--line-soft);
    padding: 8px 10px;
    border-radius: 9px;
}}
.mini-act {{
    background: var(--card);
    border: 1px solid var(--line);
    color: var(--text);
    border-radius: 6px;
    padding: 3px 7px;
    font-size: 0.7rem;
    font-weight: 600;
    cursor: pointer;
}}
.store-chip {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    background: var(--card);
    border: 1px solid var(--line-soft);
    padding: 3px 8px;
    border-radius: 6px;
    cursor: pointer;
    user-select: none;
}}
.store-chip input {{ margin: 0; accent-color: var(--accent); }}
.store-chip.new {{ border-bottom: 2px solid var(--accent); }}
.store-chip.used {{ border-bottom: 2px solid var(--amber); }}
.grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: 18px;
    padding: 20px 24px 48px;
}}
.card {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 14px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    transition: border-color 0.15s, transform 0.15s;
}}
.card:hover {{ border-color: #3a4a69; transform: translateY(-2px); }}
.card.st-owned {{ border-color: rgba(34, 197, 94, 0.55); }}
.card.st-wanted {{ border-color: rgba(234, 179, 8, 0.55); }}
.card.is-selected {{ box-shadow: 0 0 0 2px var(--accent); }}
.card.in-queue {{ box-shadow: 0 0 0 2px var(--accent-2); }}
.cover {{
    position: relative;
    aspect-ratio: 16 / 9;
    background: #07090e;
    overflow: hidden;
}}
.cover img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
}}
.cover-overlay {{
    position: absolute;
    inset: 8px 8px auto 8px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}}
.tags-left {{ display: flex; gap: 5px; pointer-events: none; }}
.pill {{
    font-size: 0.67rem;
    font-weight: 700;
    padding: 3px 7px;
    border-radius: 6px;
    color: #fff;
    background: rgba(11, 14, 20, 0.84);
    backdrop-filter: blur(4px);
}}
.pill.plat-sw2, .pill.plat-sw2e {{ background: rgba(239, 68, 68, 0.92); }}
.pill.meta {{ color: #86efac; }}
.chk {{
    background: rgba(11, 14, 20, 0.84);
    border: 1px solid rgba(255, 255, 255, 0.2);
    border-radius: 6px;
    padding: 4px 5px;
    display: flex;
    cursor: pointer;
}}
.chk input {{ width: 14px; height: 14px; margin: 0; accent-color: var(--accent); cursor: pointer; }}
.content {{
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 9px;
    flex: 1;
}}
.head-row {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 8px;
}}
.head-row h3 {{
    margin: 0;
    font-size: 0.95rem;
    line-height: 1.3;
    font-weight: 700;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
}}
.deal-slot {{ display: inline-flex; gap: 4px; flex-shrink: 0; }}
.deal-badge {{
    background: rgba(34, 197, 94, 0.16);
    border: 1px solid rgba(34, 197, 94, 0.5);
    color: #86efac;
    font-size: 0.64rem;
    font-weight: 800;
    padding: 2px 6px;
    border-radius: 6px;
}}
.drop-pill {{
    background: rgba(56, 189, 248, 0.16);
    border: 1px solid rgba(56, 189, 248, 0.45);
    color: #7dd3fc;
    font-size: 0.64rem;
    font-weight: 800;
    padding: 2px 6px;
    border-radius: 6px;
}}
.meta-line {{
    font-size: 0.74rem;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}
.meta-line.subtle {{ font-size: 0.7rem; color: #6f7c94; }}
.price-summary {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
}}
.price-box {{
    background: var(--panel);
    border: 1px solid var(--line-soft);
    border-radius: 8px;
    padding: 7px 9px;
    display: flex;
    flex-direction: column;
    gap: 3px;
}}
.pb-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 4px;
}}
.price-box span {{ font-size: 0.69rem; color: var(--muted); }}
.price-box strong {{ font-size: 0.88rem; color: var(--text); }}
.msrp-save {{
    font-size: 0.62rem;
    font-weight: 700;
    color: #86efac !important;
    background: rgba(34, 197, 94, 0.12);
    padding: 1px 5px;
    border-radius: 4px;
}}
.drop-badge {{
    font-size: 0.62rem;
    font-weight: 800;
    color: #7dd3fc !important;
    background: rgba(56, 189, 248, 0.14);
    padding: 1px 5px;
    border-radius: 4px;
}}
.stores-drawer {{
    background: var(--panel);
    border: 1px solid var(--line-soft);
    border-radius: 9px;
    padding: 7px 9px;
}}
.stores-drawer summary {{
    font-size: 0.74rem;
    font-weight: 600;
    color: var(--muted);
    cursor: pointer;
    user-select: none;
}}
.stores-body {{ margin-top: 8px; }}
.s-list {{ display: flex; flex-direction: column; gap: 3px; }}
.s-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 3px 4px;
    border-radius: 5px;
    font-size: 0.74rem;
}}
.s-row:hover {{ background: rgba(255, 255, 255, 0.03); }}
.s-left {{ display: flex; align-items: center; gap: 6px; min-width: 0; cursor: pointer; }}
.s-left input {{ margin: 0; accent-color: var(--accent-2); }}
.dot {{ width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }}
.dot.new {{ background: var(--accent); }}
.dot.used {{ background: var(--amber); }}
.s-name {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: #dce3f0; }}
.s-right {{ display: flex; align-items: center; gap: 4px; flex-shrink: 0; }}
.age {{ font-size: 0.63rem; padding: 1px 4px; border-radius: 4px; font-weight: 600; }}
.age.fresh {{ background: rgba(34, 197, 94, 0.15); color: #86efac; }}
.age.stale {{ background: rgba(148, 163, 184, 0.14); color: #8b96ab; }}
.mini-drop {{ font-size: 0.72rem; font-weight: 800; color: #38bdf8; }}
.err-tag {{ font-size: 0.62rem; font-weight: 700; color: #fca5a5; background: rgba(239, 68, 68, 0.16); padding: 1px 4px; border-radius: 4px; }}
.price-link {{ color: #93c5fd; text-decoration: none; font-weight: 600; }}
.price-link:hover {{ text-decoration: underline; }}
.price-link.best {{ color: var(--cyan); font-weight: 700; }}
.price-link.deal {{ color: #4ade80; font-weight: 800; }}
.price-none {{ color: #4b5568; }}
.btn-mini-refresh {{
    background: var(--card);
    border: 1px solid var(--line);
    color: var(--muted);
    border-radius: 5px;
    width: 20px;
    height: 20px;
    padding: 0;
    cursor: pointer;
    font-size: 0.7rem;
}}
.btn-mini-refresh:hover {{ color: var(--text); border-color: var(--accent); }}
.btn-mini-refresh.spinning {{ animation: spin 0.9s linear infinite; color: var(--amber); pointer-events: none; }}
@keyframes spin {{ 100% {{ transform: rotate(360deg); }} }}
.s-actions {{ margin-top: 7px; display: flex; gap: 5px; }}
.btn-q {{
    flex: 1;
    background: rgba(139, 92, 246, 0.14);
    border: 1px solid rgba(139, 92, 246, 0.4);
    color: #ddd6fe;
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 0.72rem;
    font-weight: 700;
    cursor: pointer;
}}
.btn-q:hover {{ background: var(--accent-2); color: #fff; }}
.btn-now {{
    background: rgba(79, 124, 255, 0.16);
    border: 1px solid var(--accent);
    color: #93c5fd;
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 0.72rem;
    font-weight: 700;
    cursor: pointer;
}}
.btn-force-game {{
    background: rgba(234, 179, 8, 0.12);
    border: 1px solid rgba(234, 179, 8, 0.35);
    color: #fde047;
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 0.72rem;
    font-weight: 700;
    cursor: pointer;
}}
.seg-btns {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 7px;
    margin-top: auto;
}}
.seg-btn {{
    background: var(--panel);
    border: 1px solid var(--line);
    color: var(--text);
    padding: 7px;
    border-radius: 8px;
    font-size: 0.77rem;
    font-weight: 600;
    cursor: pointer;
}}
.seg-btn.own.on {{ background: var(--green); border-color: var(--green); color: #07130b; font-weight: 700; }}
.seg-btn.want.on {{ background: var(--amber); border-color: var(--amber); color: #191202; font-weight: 700; }}
.inputs-row {{
    display: grid;
    grid-template-columns: 82px 1fr;
    gap: 6px;
}}
.inputs-row input {{
    width: 100%;
    background: var(--panel);
    border: 1px solid var(--line);
    color: var(--text);
    padding: 6px 8px;
    border-radius: 7px;
    font-size: 0.75rem;
}}
.btn-hist {{
    background: transparent;
    border: 1px dashed var(--line);
    color: var(--muted);
    border-radius: 8px;
    padding: 6px 8px;
    font-size: 0.72rem;
    font-weight: 600;
    cursor: pointer;
}}
.btn-hist:hover {{ color: var(--text); border-color: var(--accent); background: rgba(79, 124, 255, 0.08); }}
.table-wrap {{
    padding: 20px 24px 48px;
    overflow-x: auto;
}}
.data-table {{
    width: 100%;
    border-collapse: collapse;
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 12px;
    overflow: hidden;
    font-size: 0.81rem;
}}
.data-table th {{
    text-align: left;
    padding: 10px 12px;
    background: var(--panel);
    color: var(--muted);
    font-size: 0.73rem;
    border-bottom: 1px solid var(--line);
}}
.data-table td {{
    padding: 9px 12px;
    border-bottom: 1px solid var(--line-soft);
    vertical-align: middle;
}}
.data-table tr.st-owned td:first-child {{ border-left: 3px solid var(--green); }}
.data-table tr.st-wanted td:first-child {{ border-left: 3px solid var(--amber); }}
.t-title-wrap {{ display: flex; align-items: center; gap: 6px; }}
.t-title {{ font-weight: 700; color: var(--text); }}
.t-sub {{ font-size: 0.71rem; color: var(--muted); }}
.t-num {{ font-variant-numeric: tabular-nums; font-weight: 600; white-space: nowrap; }}
.t-actions {{ display: flex; gap: 5px; }}
.t-btn {{
    background: var(--panel);
    border: 1px solid var(--line);
    color: var(--text);
    padding: 4px 8px;
    border-radius: 6px;
    font-size: 0.71rem;
    font-weight: 600;
    cursor: pointer;
}}
.t-btn.own.on {{ background: var(--green); border-color: var(--green); color: #07130b; }}
.t-btn.want.on {{ background: var(--amber); border-color: var(--amber); color: #191202; }}
.drawer-backdrop {{
    position: fixed;
    inset: 0;
    z-index: 150;
    background: rgba(4, 6, 10, 0.75);
    backdrop-filter: blur(5px);
    display: none;
    justify-content: flex-end;
}}
.drawer-backdrop.open {{ display: flex; }}
.drawer {{
    width: 100%;
    max-width: 660px;
    height: 100%;
    overflow-y: auto;
    background: var(--card);
    border-left: 1px solid var(--line);
    padding: 22px;
    display: flex;
    flex-direction: column;
    gap: 16px;
}}
.drawer-head {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    border-bottom: 1px solid var(--line-soft);
    padding-bottom: 12px;
}}
.drawer-head h2 {{ margin: 0; font-size: 1.12rem; line-height: 1.3; }}
.specs-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(135px, 1fr));
    gap: 8px;
}}
.spec-item {{
    background: var(--panel);
    border: 1px solid var(--line-soft);
    border-radius: 8px;
    padding: 8px 10px;
}}
.spec-item span {{ display: block; font-size: 0.68rem; color: var(--muted); }}
.spec-item strong {{ font-size: 0.84rem; }}
.drawer-section h3 {{ margin: 0 0 8px 0; font-size: 0.88rem; color: #cbd5e1; }}
.summary-box {{
    background: var(--panel);
    border: 1px solid var(--line-soft);
    border-radius: 10px;
    padding: 11px 13px;
    font-size: 0.8rem;
    line-height: 1.55;
    color: #cbd5e1;
}}
.chart-box {{
    background: var(--panel);
    border: 1px solid var(--line-soft);
    border-radius: 10px;
    padding: 12px;
}}
.hist-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.77rem;
}}
.hist-table th, .hist-table td {{
    padding: 7px 9px;
    border-bottom: 1px solid var(--line-soft);
    text-align: left;
}}
.hist-table th {{ color: var(--muted); font-size: 0.71rem; }}
.hist-table a {{ color: #93c5fd; text-decoration: none; }}
.hist-table a:hover {{ text-decoration: underline; }}
.toast {{
    position: fixed;
    right: 20px;
    bottom: 20px;
    z-index: 200;
    background: var(--card-2);
    border: 1px solid var(--line);
    color: var(--text);
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 0.8rem;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
    opacity: 0;
    transform: translateY(8px);
    transition: opacity 0.2s, transform 0.2s;
    pointer-events: none;
}}
.toast.show {{ opacity: 1; transform: translateY(0); }}

/* ---------- UI/UX refinement layer ---------- */
:root {{
    --bg: #090d16;
    --panel: #101827;
    --card: #121d2e;
    --card-2: #1a2940;
    --line: #293a55;
    --line-soft: #1d2b40;
    --text: #edf4ff;
    --muted: #9aaac1;
    --accent: #6d8dff;
    --accent-2: #9b7bff;
}}
html {{ scroll-behavior: smooth; }}
body {{
    min-height: 100vh;
    background:
        radial-gradient(ellipse at 12% -12%, rgba(80, 112, 220, .16), transparent 38rem),
        radial-gradient(ellipse at 94% 8%, rgba(129, 83, 211, .10), transparent 32rem),
        var(--bg);
    line-height: 1.45;
}}
button, input, select {{ font: inherit; }}
button, a, input, select, summary {{ -webkit-tap-highlight-color: transparent; }}
:focus-visible {{
    outline: 2px solid #9bb4ff !important;
    outline-offset: 2px;
}}
.topbar {{
    padding: 14px clamp(14px, 2.4vw, 34px);
    gap: 12px;
    background: rgba(9, 13, 22, .92);
    border-bottom-color: rgba(105, 132, 180, .24);
    box-shadow: 0 12px 30px rgba(0,0,0,.18);
}}
.row-main {{ gap: 14px 20px; }}
.brand {{ font-size: .98rem; letter-spacing: -.015em; }}
.logo {{
    padding: 5px 9px;
    border-radius: 8px;
    box-shadow: 0 5px 18px rgba(79,124,255,.25);
}}
.cache-badge {{ padding: 4px 10px; }}
.metrics {{
    gap: 8px 16px;
    align-items: center;
}}
.metrics > span {{
    padding: 5px 8px;
    border: 1px solid rgba(105,132,180,.14);
    border-radius: 8px;
    background: rgba(20,31,49,.55);
    white-space: nowrap;
}}
.metrics b {{ font-variant-numeric: tabular-nums; }}
.toolbar-actions {{ gap: 7px; }}
.btn {{
    min-height: 34px;
    padding: 7px 11px;
    border-radius: 9px;
    border-color: rgba(105,132,180,.25);
}}
.btn.primary {{
    box-shadow: 0 5px 15px rgba(79,124,255,.18);
}}
.filter-row {{
    gap: 8px;
    padding-top: 2px;
}}
.search-box {{ min-width: min(100%, 280px); }}
.search-box input {{
    min-height: 38px;
    padding: 9px 34px 9px 12px;
    border-radius: 10px;
    background: rgba(17,27,43,.95);
}}
.filter-row select, .filter-row .num-in {{
    min-height: 36px;
    border-radius: 9px;
}}
.tabs {{ gap: 4px; }}
.tab {{
    padding: 7px 10px;
    border-radius: 9px;
}}
.tab.active {{
    color: #dce7ff;
    background: rgba(91,124,220,.19);
    border-color: rgba(109,141,255,.35);
}}
.header-footnote {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 5px 14px;
    color: #8394ad;
    font-size: .69rem;
    padding-top: 1px;
}}
.header-footnote kbd {{
    display: inline-block;
    min-width: 20px;
    text-align: center;
    color: #dce7ff;
    background: #1a2940;
    border: 1px solid #344763;
    border-radius: 5px;
    padding: 1px 5px;
    font: inherit;
}}
.grid {{
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 290px), 1fr));
    gap: clamp(12px, 1.5vw, 20px);
    padding: 22px clamp(14px, 2.4vw, 34px) 48px;
    max-width: 1900px;
    margin: 0 auto;
}}
.card {{
    border-color: rgba(105,132,180,.22);
    border-radius: 16px;
    background: linear-gradient(155deg, rgba(23,35,55,.98), rgba(15,24,39,.99));
    box-shadow: 0 8px 24px rgba(0,0,0,.16);
}}
.card:hover {{
    border-color: rgba(123,153,235,.65);
    transform: translateY(-3px);
    box-shadow: 0 14px 32px rgba(0,0,0,.27);
}}
.card.st-owned {{ border-color: rgba(34,197,94,.42); }}
.card.st-wanted {{ border-color: rgba(234,179,8,.42); }}
.card.is-selected {{ box-shadow: 0 0 0 2px var(--accent), 0 12px 28px rgba(0,0,0,.22); }}
.cover {{
    background:
        radial-gradient(ellipse at center, rgba(70,94,140,.18), transparent 70%),
        #080d17;
}}
.cover img {{ transition: transform .35s ease; }}
.card:hover .cover img {{ transform: scale(1.025); }}
.content {{ padding: 15px; gap: 10px; }}
.head-row h3 {{ font-size: .98rem; line-height: 1.38; }}
.meta-line {{ line-height: 1.45; }}
.price-box {{
    border-color: rgba(105,132,180,.16);
    border-radius: 10px;
    padding: 9px 10px;
}}
.price-box strong {{
    font-size: 1rem;
    font-variant-numeric: tabular-nums;
}}
.stores-drawer {{
    border: 1px solid rgba(105,132,180,.17);
    border-radius: 10px;
    overflow: hidden;
    background: rgba(9,15,25,.35);
}}
.stores-drawer > summary {{
    padding: 9px 10px;
    font-weight: 650;
}}
.stores-body {{ padding: 0 9px 9px; }}
.s-row {{
    min-height: 38px;
    border-bottom-color: rgba(105,132,180,.11);
}}
.s-name {{ font-size: .77rem; }}
.price-link {{ font-variant-numeric: tabular-nums; }}
.seg-btn {{ min-height: 36px; border-radius: 9px; }}
.inputs-row input {{
    min-height: 36px;
    border-radius: 9px;
    padding: 8px 9px;
}}
.btn-hist {{ min-height: 34px; border-radius: 9px; }}
.banner {{
    border-radius: 12px;
    padding: 11px 13px;
    box-shadow: 0 8px 20px rgba(0,0,0,.12);
}}
.progress-bar {{ height: 7px; }}
.stores-bar-wrap {{
    padding: 8px 10px;
    border: 1px solid rgba(105,132,180,.15);
    border-radius: 10px;
    background: rgba(17,27,43,.55);
}}
.stores-bar-wrap summary {{ padding: 2px 0; }}
.stores-bar-inner {{ margin-top: 10px; }}
.store-chip {{ padding: 5px 8px; border-radius: 8px; }}
.table-wrap {{ padding: 22px clamp(14px, 2.4vw, 34px) 48px; }}
.data-table {{
    border-radius: 13px;
    border-color: rgba(105,132,180,.22);
}}
.data-table th {{
    position: sticky;
    top: 0;
    z-index: 1;
    letter-spacing: .02em;
}}
.data-table tbody tr:hover {{ background: rgba(109,141,255,.06); }}
.drawer {{
    max-width: 720px;
    padding: clamp(16px, 2.4vw, 26px);
    box-shadow: -20px 0 55px rgba(0,0,0,.3);
}}
.drawer-head {{
    position: sticky;
    top: -1px;
    z-index: 3;
    background: var(--card);
    padding: 4px 0 13px;
}}
.toast {{
    max-width: min(440px, calc(100vw - 28px));
    border-radius: 12px;
    box-shadow: 0 14px 40px rgba(0,0,0,.35);
}}
.empty-state {{
    max-width: 520px;
    margin: 70px auto;
    padding: 34px 24px;
    text-align: center;
    border: 1px dashed rgba(125,151,194,.35);
    border-radius: 18px;
    background: rgba(17,27,43,.62);
}}
.empty-state[hidden] {{ display: none !important; }}
.empty-icon {{
    width: 52px;
    height: 52px;
    display: grid;
    place-items: center;
    margin: 0 auto 12px;
    border-radius: 15px;
    color: #b7c8ff;
    background: rgba(109,141,255,.14);
    font-size: 1.8rem;
}}
.empty-state h2 {{ margin: 0 0 6px; font-size: 1.05rem; }}
.empty-state p {{ margin: 0 0 16px; color: var(--muted); font-size: .84rem; }}
@media (max-width: 900px) {{
    .topbar {{ position: relative; }}
    .row-main {{ align-items: flex-start; }}
    .metrics {{ width: 100%; }}
    .toolbar-actions {{ width: 100%; }}
    .toolbar-actions .btn {{ flex: 1 1 auto; justify-content: center; }}
    .filter-row {{ align-items: stretch; }}
    .search-box {{ flex: 1 1 100%; }}
    .tabs {{ flex: 1 1 100%; }}
    .filter-row select {{ flex: 1 1 135px; }}
    .filter-row .num-in {{ flex: 1 1 100px; }}
}}
@media (max-width: 560px) {{
    .topbar {{ padding: 12px; }}
    .brand {{ flex-wrap: wrap; }}
    .metrics {{ gap: 6px; }}
    .metrics > span {{ font-size: .7rem; }}
    .toolbar-actions .btn {{ flex: 1 1 calc(50% - 6px); }}
    .tabs {{ overflow-x: auto; flex-wrap: nowrap; padding-bottom: 4px; }}
    .tab {{ flex: 0 0 auto; white-space: nowrap; }}
    .grid {{ grid-template-columns: 1fr; padding: 14px 12px 34px; }}
    .cover {{ aspect-ratio: 16 / 10; }}
    .table-wrap {{ padding: 14px 10px 34px; }}
    .drawer {{ padding: 14px; }}
    .drawer-head {{ flex-direction: column; }}
    .drawer-head > div:last-child {{ width: 100%; }}
    .drawer-head > div:last-child .btn {{ flex: 1; justify-content: center; }}
    .header-footnote {{ font-size: .65rem; }}
}}
@media (prefers-reduced-motion: reduce) {{
    *, *::before, *::after {{
        scroll-behavior: auto !important;
        transition-duration: .01ms !important;
        animation-duration: .01ms !important;
        animation-iteration-count: 1 !important;
    }}
}}

</style>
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
<script>
async function openAISettings() {{
  document.getElementById('aiSettingsModal').style.display = 'block';
  await refreshAIStatus();
}}
function closeAISettings() {{ document.getElementById('aiSettingsModal').style.display = 'none'; }}
async function refreshAIStatus() {{
  const box = document.getElementById('aiStatusText');
  try {{
    const r = await fetch('/api/ai-status'); const d = await r.json();
    document.getElementById('aiEnabledInput').checked = !!d.enabled;
    document.getElementById('aiModelInput').value = d.model || 'freellmapi:auto,google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:openai/gpt-oss-120b,openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite';
    box.textContent = `PydanticAI: ${{d.available ? 'installed' : 'NOT installed'}} · Providers: ${{JSON.stringify(d.provider_health || d.providers || {{}})}} · Models: ${{d.model}} · Index: ${{d.indexed_games || 0}} games / ${{d.indexed_listings || 0}} listings / ${{d.embedded_listings || 0}} vectors · Last eval: ${{d.last_eval || '—'}}${{d.last_error ? ' · Error: ' + d.last_error : ''}}`;
    if (d.last_eval_summary) document.getElementById('aiEvalOutput').textContent = JSON.stringify(d.last_eval_summary, null, 2);
    if (d.eval_running) setTimeout(refreshAIStatus, 2500);
  }} catch(e) {{ box.textContent = 'Αποτυχία ανάγνωσης AI status: ' + e; }}
}}
async function saveAISettings() {{
  const payload = {{enabled: document.getElementById('aiEnabledInput').checked, model: document.getElementById('aiModelInput').value.trim(), api_keys: {{google:document.getElementById('aiGoogleKeyInput').value,groq:document.getElementById('aiGroqKeyInput').value,openai:document.getElementById('aiOpenAIKeyInput').value,anthropic:document.getElementById('aiAnthropicKeyInput').value,openrouter:document.getElementById('aiOpenRouterKeyInput').value,cerebras:document.getElementById('aiCerebrasKeyInput').value,freellmapi:document.getElementById('aiFreeLLMAPIKeyInput').value}}}};
  const r = await fetch('/api/ai-settings', {{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(payload)}});
  const d = await r.json(); ['aiGoogleKeyInput','aiGroqKeyInput','aiOpenAIKeyInput','aiAnthropicKeyInput','aiOpenRouterKeyInput','aiCerebrasKeyInput','aiFreeLLMAPIKeyInput'].forEach(id=>document.getElementById(id).value='');
  document.getElementById('aiStatusText').textContent = d.message || (d.ok ? 'Αποθηκεύτηκαν οι ρυθμίσεις.' : 'Σφάλμα ρυθμίσεων.');
  await refreshAIStatus();
}}
async function runAIEvals() {{
  const out = document.getElementById('aiEvalOutput'); out.textContent = 'Εκτέλεση regression evals...';
  const r = await fetch('/api/ai-evals', {{method:'POST',headers:{{'Content-Type':'application/json'}},body:'{{}}'}}); const d = await r.json();
  out.textContent = d.message || 'Τα evals ξεκίνησαν. Κάνε refresh σε λίγο για τα αποτελέσματα.';
  setTimeout(refreshAIStatus, 1500);
}}
async function rebuildAIIndex() {{
  const r = await fetch('/api/ai-reindex', {{method:'POST',headers:{{'Content-Type':'application/json'}},body:'{{}}'}}); const d = await r.json();
  document.getElementById('aiStatusText').textContent = d.message || 'Index rebuild ολοκληρώθηκε.';
}}
const STORES_MAP = {stores_dict_json};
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

function showToast(msg) {{
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2800);
}}
function normStr(s) {{
    return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
}}
function setViewMode(mode) {{
    currentView = mode;
    document.getElementById('gamesGrid').style.display = mode === 'grid' ? 'grid' : 'none';
    document.getElementById('tableView').style.display = mode === 'table' ? 'block' : 'none';
    document.getElementById('btnViewGrid').classList.toggle('active-view', mode === 'grid');
    document.getElementById('btnViewTable').classList.toggle('active-view', mode === 'table');
    applyFilters();
}}
function getSelectedGlobalStoreIds() {{
    return Array.from(document.querySelectorAll('.global-store-cb:checked')).map(cb => parseInt(cb.value, 10));
}}
function updateGlobalStoreCount() {{
    document.getElementById('globalStoreCount').textContent = getSelectedGlobalStoreIds().length;
}}
function setGlobalStores(mode) {{
    document.querySelectorAll('.global-store-cb').forEach(cb => {{
        if (mode === 'all') cb.checked = true;
        else if (mode === 'none') cb.checked = false;
        else if (mode === 'new') cb.checked = (cb.dataset.cond === 'new');
        else if (mode === 'used') cb.checked = (cb.dataset.cond === 'used');
    }});
    updateGlobalStoreCount();
}}
document.querySelectorAll('.global-store-cb').forEach(cb => cb.addEventListener('change', updateGlobalStoreCount));

function renderQueuePanel() {{
    const panel = document.getElementById('queuePanel');
    const summary = document.getElementById('queueSummary');
    const container = document.getElementById('queueItemsContainer');
    cards.forEach(c => c.classList.remove('in-queue'));
    if (customQueue.size === 0) {{
        panel.classList.remove('show');
        container.innerHTML = '';
        if (currentFilter === 'queued') applyFilters();
        return;
    }}
    panel.classList.add('show');
    let totalChecks = 0;
    const chips = [];
    customQueue.forEach((entry, gid) => {{
        const card = document.querySelector(`.card[data-id="${{gid}}"]`);
        if (card) card.classList.add('in-queue');
        const sIds = Array.from(entry.storeIds);
        totalChecks += sIds.length;
        const names = sIds.map(id => STORES_MAP[String(id)] || `#${{id}}`).join(', ');
        chips.push(`<div class="q-chip"><strong>${{entry.title}}</strong><span style="color:#c4b5fd;">${{names}}</span><button type="button" onclick="removeFromQueue(${{gid}})">✕</button></div>`);
    }});
    summary.textContent = `Queue: ${{customQueue.size}} παιχνίδια (${{totalChecks}} checks)`;
    container.innerHTML = chips.join('');
    if (currentFilter === 'queued') applyFilters();
}}
function addGameToQueue(gameId) {{
    const card = document.querySelector(`.card[data-id="${{gameId}}"]`);
    if (!card) return;
    let storeIds = Array.from(document.querySelectorAll(`.card-store-cb[data-game-id="${{gameId}}"]:checked`)).map(cb => parseInt(cb.dataset.storeId, 10));
    if (!storeIds.length) storeIds = getSelectedGlobalStoreIds();
    if (!storeIds.length) {{ showToast('Επίλεξε καταστήματα πρώτα.'); return; }}
    const title = card.dataset.title || `Game #${{gameId}}`;
    if (customQueue.has(gameId)) storeIds.forEach(sid => customQueue.get(gameId).storeIds.add(sid));
    else customQueue.set(gameId, {{ title, storeIds: new Set(storeIds) }});
    document.querySelectorAll(`.card-store-cb[data-game-id="${{gameId}}"]:checked`).forEach(cb => cb.checked = false);
    updateCardStoreSelectionButton(gameId);
    renderQueuePanel();
    showToast(`Προστέθηκε στο Queue: ${{title}}`);
}}
function removeFromQueue(gameId) {{ customQueue.delete(gameId); renderQueuePanel(); }}
function clearCustomQueue() {{ customQueue.clear(); renderQueuePanel(); }}
async function runCustomQueue(forceRefresh = false) {{
    if (!customQueue.size) return;
    const entries = [], gameIds = [];
    customQueue.forEach((val, gid) => {{ entries.push({{ game_id: gid, store_ids: Array.from(val.storeIds) }}); gameIds.push(gid); }});
    const res = await fetch('/api/scan-queue', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ entries, force_refresh: !!forceRefresh }}) }});
    const data = await res.json();
    if (!data.ok) {{ showToast(data.message); return; }}
    clearCustomQueue();
    await waitUntilIdleAndRefresh(gameIds);
}}
async function toggleAutoWatch() {{
    const res = await fetch('/api/auto-watch', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: '{{}}' }});
    const data = await res.json();
    if (data.ok) {{
        const btn = document.getElementById('btnAutoWatch');
        btn.textContent = `Auto-Watch: ${{data.enabled ? 'ON' : 'OFF'}}`;
        btn.classList.toggle('on', data.enabled);
        btn.classList.toggle('off', !data.enabled);
        showToast(`Auto-Watch ${{data.enabled ? 'ενεργοποιήθηκε' : 'απενεργοποιήθηκε'}}`);
    }}
}}
function updateSelectionUI() {{
    const count = selectedIds.size;
    const panel = document.getElementById('bulkPanel');
    const summary = document.getElementById('bulkSummary');
    if (count > 0) {{ panel.classList.add('show'); summary.textContent = `Επιλεγμένα: ${{count}} παιχνίδια`; }}
    else panel.classList.remove('show');
}}
async function bulkSetStatus(statusVal) {{
    const ids = Array.from(selectedIds);
    if (!ids.length) return;
    await fetch('/api/bulk-update', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ game_ids: ids, status: statusVal }}) }});
    ids.forEach(gid => {{
        document.querySelectorAll(`[data-id="${{gid}}"]`).forEach(el => {{
            el.dataset.status = statusVal;
            el.classList.remove('st-owned', 'st-wanted');
            if (statusVal === 'owned') el.classList.add('st-owned');
            if (statusVal === 'wanted') el.classList.add('st-wanted');
            el.querySelectorAll('.seg-btn.own, .t-btn.own').forEach(b => b.classList.toggle('on', statusVal === 'owned'));
            el.querySelectorAll('.seg-btn.want, .t-btn.want').forEach(b => b.classList.toggle('on', statusVal === 'wanted'));
        }});
    }});
    await refreshCardsData(ids);
    showToast(`Ενημερώθηκαν ${{ids.length}} παιχνίδια`);
}}
async function bulkSetTarget() {{
    const ids = Array.from(selectedIds);
    if (!ids.length) return;
    const raw = document.getElementById('bulkTargetInput').value;
    const val = raw !== '' ? parseFloat(raw) : null;
    await fetch('/api/bulk-update', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ game_ids: ids, target_price: val, has_target: true }}) }});
    ids.forEach(gid => {{
        const card = document.querySelector(`.card[data-id="${{gid}}"]`);
        if (card) card.querySelector('.inp-target').value = val !== null && !isNaN(val) ? String(val) : '';
    }});
    await refreshCardsData(ids);
    showToast(`Ορίστηκε Target € σε ${{ids.length}} παιχνίδια`);
}}
function selectAllVisible() {{
    const sourceEls = currentView === 'table' ? tableRows : cards;
    sourceEls.forEach(el => {{
        if (el.style.display !== 'none') {{
            const gid = parseInt(el.dataset.id, 10);
            selectedIds.add(gid);
            syncSelectionForId(gid, true);
        }}
    }});
    updateSelectionUI();
}}
function clearSelection() {{
    selectedIds.clear();
    document.querySelectorAll('.game-select-cb').forEach(cb => cb.checked = false);
    cards.forEach(c => c.classList.remove('is-selected'));
    updateSelectionUI();
    if (currentFilter === 'selected') applyFilters();
}}
function syncSelectionForId(gid, checked) {{
    document.querySelectorAll(`.game-select-cb[data-id="${{gid}}"]`).forEach(cb => cb.checked = checked);
    const card = document.querySelector(`.card[data-id="${{gid}}"]`);
    if (card) card.classList.toggle('is-selected', checked);
}}
function resetFilters() {{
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
}}
function compareItems(a, b) {{
    const mode = sortSelect.value;
    if (mode === 'price_asc') return parseFloat(a.dataset.minprice) - parseFloat(b.dataset.minprice);
    if (mode === 'meta_desc') return parseInt(b.dataset.meta, 10) - parseInt(a.dataset.meta, 10);
    if (mode === 'date_desc') {{
        const da = a.dataset.reldate === 'TBA' ? '0000-00-00' : a.dataset.reldate;
        const db = b.dataset.reldate === 'TBA' ? '0000-00-00' : b.dataset.reldate;
        return db.localeCompare(da);
    }}
    if (mode === 'msrp_asc') return parseFloat(a.dataset.msrp) - parseFloat(b.dataset.msrp);
    return (a.dataset.title || '').localeCompare(b.dataset.title || '');
}}
function applySort() {{
    [...cards].sort(compareItems).forEach(c => gamesGrid.appendChild(c));
    [...tableRows].sort(compareItems).forEach(r => tableBody.appendChild(r));
}}
function matchesCurrentFilters(el) {{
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
}}
function applyFilters() {{
    let visibleCount = 0;
    cards.forEach(card => {{
        const show = matchesCurrentFilters(card);
        card.style.display = show ? 'flex' : 'none';
        if (currentView === 'grid' && show) visibleCount++;
    }});
    tableRows.forEach(row => {{
        const show = matchesCurrentFilters(row);
        row.style.display = show ? 'table-row' : 'none';
        if (currentView === 'table' && show) visibleCount++;
    }});
    document.getElementById('st-visible').textContent = visibleCount;
    const emptyState = document.getElementById('emptyState');
    if (emptyState) emptyState.hidden = visibleCount !== 0;
}}
function updateStats() {{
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
}}
function updateCardStoreSelectionButton(gameId) {{
    const checked = document.querySelectorAll(`.card-store-cb[data-game-id="${{gameId}}"]:checked`);
    const card = document.querySelector(`.card[data-id="${{gameId}}"]`);
    if (card) {{
        const cntSpan = card.querySelector('.sel-st-cnt');
        if (cntSpan) cntSpan.textContent = checked.length;
    }}
    const btn = document.getElementById(`card-scan-btn-${{gameId}}`);
    if (!btn) return;
    if (checked.length > 0) {{ btn.style.display = 'inline-block'; btn.textContent = `↻ Τώρα (${{checked.length}})`; }}
    else btn.style.display = 'none';
}}
async function refreshCardsData(gameIds) {{
    if (!gameIds || !gameIds.length) return;
    const res = await fetch('/api/games-data', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ game_ids: gameIds }}) }});
    const payload = await res.json();
    if (!payload.ok) return;
    payload.games.forEach(g => {{
        document.querySelectorAll(`[data-id="${{g.id}}"]`).forEach(el => {{
            el.dataset.deal = g.has_deal ? '1' : '0';
            el.dataset.drop = g.has_price_drop ? '1' : '0';
            el.dataset.fresh = g.has_fresh_cache ? '1' : '0';
            el.dataset.minprice = g.min_price !== null ? g.min_price : 999999;
            el.dataset.hasprice = g.min_price !== null ? '1' : '0';
            el.dataset.hasnew = g.has_new ? '1' : '0';
            el.dataset.hasused = g.has_used ? '1' : '0';
            const dealSlot = el.querySelector('.deal-slot');
            if (dealSlot) {{
                let badges = '';
                if (g.has_deal) badges += '<span class="deal-badge">DEAL</span>';
                if (g.has_price_drop && !g.has_deal) badges += '<span class="drop-pill">DROP</span>';
                dealSlot.innerHTML = badges;
            }}
        }});
        const sumWrap = document.getElementById(`summary-${{g.id}}`);
        if (sumWrap && g.summary_html) sumWrap.innerHTML = g.summary_html;
        const storeList = document.getElementById(`stores-${{g.id}}`);
        if (storeList && g.stores_html) storeList.innerHTML = g.stores_html;
        const tNew = document.getElementById(`t-new-${{g.id}}`);
        if (tNew) tNew.textContent = g.best_new_text || '—';
        const tUsed = document.getElementById(`t-used-${{g.id}}`);
        if (tUsed) tUsed.textContent = g.best_used_text || '—';
        updateCardStoreSelectionButton(g.id);
    }});
    updateStats();
    applySort();
    applyFilters();
    if (activeDrawerGameId && gameIds.includes(activeDrawerGameId)) await openDetailDrawer(activeDrawerGameId, true);
}}
async function persistCard(card) {{
    const id = parseInt(card.dataset.id, 10);
    const status = card.dataset.status;
    const targetRaw = card.querySelector('.inp-target').value;
    const target_price = targetRaw !== '' ? parseFloat(targetRaw) : null;
    const notes = card.querySelector('.inp-notes').value;
    await fetch('/api/update', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ game_id: id, status, target_price, notes }}) }});
    await refreshCardsData([id]);
}}
async function quickToggleStatus(gameId, statusName) {{
    const card = document.querySelector(`.card[data-id="${{gameId}}"]`);
    if (!card) return;
    const nextStatus = card.dataset.status === statusName ? 'none' : statusName;
    card.dataset.status = nextStatus;
    document.querySelectorAll(`[data-id="${{gameId}}"]`).forEach(el => {{
        el.dataset.status = nextStatus;
        el.classList.remove('st-owned', 'st-wanted');
        if (nextStatus === 'owned') el.classList.add('st-owned');
        if (nextStatus === 'wanted') el.classList.add('st-wanted');
        el.querySelectorAll('.seg-btn.own, .t-btn.own').forEach(b => b.classList.toggle('on', nextStatus === 'owned'));
        el.querySelectorAll('.seg-btn.want, .t-btn.want').forEach(b => b.classList.toggle('on', nextStatus === 'wanted'));
    }});
    await persistCard(card);
}}
function renderPriceChartSvg(historyItems) {{
    const pts = [...historyItems].reverse().filter(h => typeof h.price_eur === 'number' && h.price_eur > 0);
    if (pts.length < 2) return '<div style="font-size:0.78rem;color:var(--muted);">Απαιτούνται τουλάχιστον 2 καταγραφές τιμής για διάγραμμα.</div>';
    const w = 600, h = 145, pad = 22;
    const prices = pts.map(p => p.price_eur);
    const minP = Math.min(...prices), maxP = Math.max(...prices);
    const span = Math.max(1, maxP - minP);
    const coords = pts.map((p, idx) => {{
        const x = pad + (idx / (pts.length - 1)) * (w - pad * 2);
        const y = h - pad - ((p.price_eur - minP) / span) * (h - pad * 2);
        return `${{x.toFixed(1)}},${{y.toFixed(1)}}`;
    }});
    return `<div style="display:flex;justify-content:space-between;font-size:0.72rem;color:var(--muted);margin-bottom:6px;"><span>Min: <strong style="color:#86efac;">${{minP.toFixed(2)}}€</strong></span><span>Max: <strong style="color:#93c5fd;">${{maxP.toFixed(2)}}€</strong></span></div><svg viewBox="0 0 ${{w}} ${{h}}" style="width:100%;height:auto;display:block;"><polyline fill="none" stroke="#4f7cff" stroke-width="2.5" points="${{coords.join(' ')}}" /></svg>`;
}}
async function openDetailDrawer(gameId, silent = false) {{
    activeDrawerGameId = gameId;
    const res = await fetch(`/api/history?game_id=${{gameId}}`);
    const data = await res.json();
    if (!data.ok || !data.game) {{ if (!silent) showToast('Δεν βρέθηκαν λεπτομέρειες.'); return; }}
    const g = data.game;
    document.getElementById('drawerTitle').textContent = g.title;
    document.getElementById('drawerSub').textContent = `${{g.developer || 'Unknown'}} · ${{g.platforms || 'Switch 1'}} · ${{g.release_date || 'TBA'}}`;
    document.getElementById('drawerForceBtn').onclick = () => scanSingleGame(gameId, true);
    const specPairs = [
        ['Metascore', g.metascore ?? '—'],
        ['MSRP', g.msrp_amount ? `${{Number(g.msrp_amount).toFixed(2)}}€` : '—'],
        ['Target', g.target_price ? `${{Number(g.target_price).toFixed(2)}}€` : '—'],
        ['Cart / Code', `${{g.cart_type || '—'}} (${{g.cart_code || '—'}})`],
        ['Main Story', g.playtime_main_hours ? `${{g.playtime_main_hours}}h` : '—'],
        ['Players', g.local_players || '—'],
    ];
    document.getElementById('drawerSpecs').innerHTML = specPairs.map(([k, v]) => `<div class="spec-item"><span>${{k}}</span><strong>${{v}}</strong></div>`).join('');
    if (g.summary) {{ document.getElementById('drawerSummaryWrap').style.display = 'block'; document.getElementById('drawerSummary').textContent = g.summary; }}
    else document.getElementById('drawerSummaryWrap').style.display = 'none';
    const activeListings = (data.listings || []).filter(l => Number(l.price_eur) > 0);
    if (!activeListings.length) document.getElementById('drawerListings').innerHTML = '<div style="font-size:0.78rem;color:var(--muted);">Δεν υπάρχουν ενεργές καταχωρήσεις τιμών.</div>';
    else {{
        const lRows = activeListings.map(l => `<tr><td><strong>${{l.store_name}}</strong> (${{l.condition_type}})</td><td style="max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${{l.listing_title || ''}}">${{l.listing_title || '—'}}</td><td><strong style="color:#86efac;">${{Number(l.price_eur).toFixed(2)}}€</strong></td><td>${{l.listing_url ? `<a href="${{l.listing_url}}" target="_blank" rel="noopener">Άνοιγμα</a>` : '—'}}</td></tr>`).join('');
        document.getElementById('drawerListings').innerHTML = `<table class="hist-table"><thead><tr><th>Κατάστημα</th><th>Αγγελία</th><th>Τιμή</th><th>Link</th></tr></thead><tbody>${{lRows}}</tbody></table>`;
    }}
    document.getElementById('drawerChart').innerHTML = renderPriceChartSvg(data.history || []);
    if (!data.history || !data.history.length) document.getElementById('drawerHistoryTable').innerHTML = '<div style="font-size:0.78rem;color:var(--muted);">Δεν υπάρχουν ιστορικές καταγραφές τιμής.</div>';
    else {{
        const hRows = data.history.map(h => `<tr><td>${{h.recorded_at || ''}}</td><td>${{h.store_name}} (${{h.condition_type}})</td><td><strong>${{Number(h.price_eur).toFixed(2)}}€</strong></td><td>${{h.listing_url ? `<a href="${{h.listing_url}}" target="_blank" rel="noopener">Αγγελία</a>` : '—'}}</td></tr>`).join('');
        document.getElementById('drawerHistoryTable').innerHTML = `<table class="hist-table"><thead><tr><th>Ημερομηνία</th><th>Κατάστημα</th><th>Τιμή</th><th>Πηγή</th></tr></thead><tbody>${{hRows}}</tbody></table>`;
    }}
    document.getElementById('detailDrawer').classList.add('open');
}}
function closeDetailDrawer() {{ activeDrawerGameId = null; document.getElementById('detailDrawer').classList.remove('open'); }}
async function triggerCatalog() {{
    const res = await fetch('/api/trigger', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ target: 'catalog' }}) }});
    const data = await res.json();
    showToast(data.message || 'Εκκίνηση');
}}
async function scanSingleGame(gameId, forceRefresh = false) {{
    const storeIds = getSelectedGlobalStoreIds();
    if (!storeIds.length) {{ showToast('Επίλεξε καταστήματα πρώτα.'); return; }}
    const res = await fetch('/api/scan-batch', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ scope: 'custom', game_ids: [gameId], store_ids: storeIds, force_refresh: !!forceRefresh }}) }});
    const data = await res.json();
    if (!data.ok) {{ showToast(data.message); return; }}
    await waitUntilIdleAndRefresh([gameId]);
}}
async function scanGames(scope, forceRefresh = false) {{
    const storeIds = getSelectedGlobalStoreIds();
    if (!storeIds.length) {{ showToast('Επίλεξε καταστήματα πρώτα.'); return; }}
    let gameIds = [];
    if (scope === 'selected') {{ gameIds = Array.from(selectedIds); if (!gameIds.length) return; }}
    else if (scope === 'wanted') {{ gameIds = cards.filter(c => c.dataset.status === 'wanted').map(c => parseInt(c.dataset.id, 10)); if (!gameIds.length) {{ showToast('Η Watchlist είναι άδεια.'); return; }} }}
    else if (scope === 'all') {{
        const label = forceRefresh ? 'FORCE έλεγχος χωρίς cache' : 'έλεγχος (με cache)';
        if (!confirm(`Να ξεκινήσει ${{label}} για ${{cards.length}} games σε ${{storeIds.length}} καταστήματα;`)) return;
        gameIds = cards.map(c => parseInt(c.dataset.id, 10));
    }}
    const res = await fetch('/api/scan-batch', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ scope, game_ids: gameIds, store_ids: storeIds, force_refresh: !!forceRefresh }}) }});
    const data = await res.json();
    if (!data.ok) {{ showToast(data.message); return; }}
    await waitUntilIdleAndRefresh(gameIds);
}}
async function waitUntilIdleAndRefresh(gameIds) {{
    while (true) {{
        await new Promise(r => setTimeout(r, 1200));
        const stRes = await fetch('/api/status');
        const st = await stRes.json();
        updateProgressUI(st);
        if (!st.prices_running) {{ await refreshCardsData(gameIds); showToast('Ο έλεγχος ολοκληρώθηκε.'); break; }}
    }}
}}
function updateProgressUI(st) {{
    const panel = document.getElementById('progressPanel');
    const lbl = document.getElementById('progressLabel');
    const eta = document.getElementById('progressEta');
    const fill = document.getElementById('progressFill');
    const isRunning = (st.prices_running || st.catalog_running) && st.progress_total > 0;
    if (!isRunning) {{ panel.classList.remove('show'); fill.style.width = '0%'; return; }}
    panel.classList.add('show');
    const comp = st.progress_completed, tot = st.progress_total;
    const pct = Math.min(100, Math.round((comp / tot) * 100));
    lbl.textContent = `${{st.active_task}} · ${{comp}}/${{tot}} (${{pct}}%)`;
    fill.style.width = `${{pct}}%`;
    eta.textContent = (comp > 0 && st.eta_text) ? `ETA ${{st.eta_text}}` : '';
}}
document.addEventListener('change', e => {{ const cb = e.target.closest('.card-store-cb'); if (cb) updateCardStoreSelectionButton(parseInt(cb.dataset.gameId, 10)); }});
document.addEventListener('click', async e => {{
    const qBtn = e.target.closest('.btn-add-queue');
    if (qBtn) {{ addGameToQueue(parseInt(qBtn.dataset.gameId, 10)); return; }}
    const sBtn = e.target.closest('.btn-store-scan, .btn-store-force');
    if (sBtn) {{
        const gid = parseInt(sBtn.dataset.gameId, 10), sid = parseInt(sBtn.dataset.storeId, 10);
        const forceRefresh = sBtn.classList.contains('btn-store-force');
        sBtn.classList.add('spinning');
        try {{
            const res = await fetch('/api/scan-batch', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ scope: 'custom', game_ids: [gid], store_ids: [sid], force_refresh: forceRefresh }}) }});
            const data = await res.json();
            if (!data.ok) {{ showToast(data.message); sBtn.classList.remove('spinning'); return; }}
            await waitUntilIdleAndRefresh([gid]);
        }} catch (err) {{ sBtn.classList.remove('spinning'); }}
        return;
    }}
    const mBtn = e.target.closest('.btn-card-selected-stores');
    if (mBtn) {{
        const gid = parseInt(mBtn.dataset.gameId, 10);
        const storeIds = Array.from(document.querySelectorAll(`.card-store-cb[data-game-id="${{gid}}"]:checked`)).map(cb => parseInt(cb.dataset.storeId, 10));
        if (!storeIds.length) return;
        mBtn.disabled = true;
        try {{
            const res = await fetch('/api/scan-batch', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{ scope: 'custom', game_ids: [gid], store_ids: storeIds, force_refresh: false }}) }});
            const data = await res.json();
            if (!data.ok) {{ showToast(data.message); return; }}
            await waitUntilIdleAndRefresh([gid]);
        }} finally {{ mBtn.disabled = false; updateCardStoreSelectionButton(gid); }}
    }}
}});
setInterval(async () => {{
    try {{
        const res = await fetch('/api/status');
        const st = await res.json();
        document.getElementById('syncStatus').textContent = `Cat ${{st.last_catalog_run}} · Prc ${{st.last_prices_run}}`;
        updateProgressUI(st);
    }} catch (e) {{}}
}}, 1500);
tabs.forEach(btn => {{ btn.addEventListener('click', () => {{ tabs.forEach(b => b.classList.remove('active')); btn.classList.add('active'); currentFilter = btn.dataset.filter; applyFilters(); }}); }});
searchInput.addEventListener('input', applyFilters);
clearSearch.addEventListener('click', () => {{ searchInput.value = ''; applyFilters(); searchInput.focus(); }});
platformFilter.addEventListener('change', applyFilters);
cartFilter.addEventListener('change', applyFilters);
releaseFilter.addEventListener('change', applyFilters);
priceStateFilter.addEventListener('change', applyFilters);
metaFilter.addEventListener('change', applyFilters);
maxPriceFilter.addEventListener('input', applyFilters);
sortSelect.addEventListener('change', () => {{ applySort(); applyFilters(); }});
document.addEventListener('keydown', e => {{
    if (e.key === '/' && document.activeElement !== searchInput) {{ e.preventDefault(); searchInput.focus(); }}
    if (e.key === 'Escape') closeDetailDrawer();
}});
document.querySelectorAll('.game-select-cb').forEach(cb => {{
    cb.addEventListener('change', () => {{
        const gid = parseInt(cb.dataset.id, 10);
        if (cb.checked) selectedIds.add(gid); else selectedIds.delete(gid);
        syncSelectionForId(gid, cb.checked);
        updateSelectionUI();
        if (currentFilter === 'selected') applyFilters();
    }});
}});
cards.forEach(card => {{
    const btnOwn = card.querySelector('.own');
    const btnWant = card.querySelector('.want');
    const inpTarget = card.querySelector('.inp-target');
    const inpNotes = card.querySelector('.inp-notes');
    function setStatus(newStatus) {{
        const finalStatus = (card.dataset.status === newStatus) ? 'none' : newStatus;
        const gid = parseInt(card.dataset.id, 10);
        card.dataset.status = finalStatus;
        card.classList.remove('st-owned', 'st-wanted');
        btnOwn.classList.remove('on'); btnWant.classList.remove('on');
        if (finalStatus === 'owned') {{ card.classList.add('st-owned'); btnOwn.classList.add('on'); }}
        else if (finalStatus === 'wanted') {{ card.classList.add('st-wanted'); btnWant.classList.add('on'); }}
        document.querySelectorAll(`.t-row[data-id="${{gid}}"]`).forEach(r => {{
            r.dataset.status = finalStatus;
            r.classList.remove('st-owned', 'st-wanted');
            if (finalStatus === 'owned') r.classList.add('st-owned');
            if (finalStatus === 'wanted') r.classList.add('st-wanted');
            r.querySelectorAll('.t-btn.own').forEach(b => b.classList.toggle('on', finalStatus === 'owned'));
            r.querySelectorAll('.t-btn.want').forEach(b => b.classList.toggle('on', finalStatus === 'wanted'));
        }});
        persistCard(card);
    }}
    btnOwn.addEventListener('click', () => setStatus('owned'));
    btnWant.addEventListener('click', () => setStatus('wanted'));
    inpTarget.addEventListener('change', () => persistCard(card));
    inpNotes.addEventListener('change', () => persistCard(card));
}});
</script>
</body>
</html>"""
