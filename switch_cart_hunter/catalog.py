import json
import re
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse

from switch_cart_hunter.config import BASE_URL, GAME_DETAIL_TIMEOUT_MS, IMAGE_DOWNLOAD_TIMEOUT_MS, MIN_IMAGE_BYTES, SCROLL_PAUSE_SEC, USER_AGENT, VIEWPORT_HEIGHT, VIEWPORT_WIDTH, os
from switch_cart_hunter.ai import models
from switch_cart_hunter import db
from switch_cart_hunter import state
from switch_cart_hunter import text

def download_image(page, conn, game_id: int, image_url: str | None) -> bool:
    if not image_url or db.has_game_image(conn, game_id):
        return False
    try:
        resp = page.request.get(image_url, timeout=IMAGE_DOWNLOAD_TIMEOUT_MS)
        if not resp.ok:
            return False
        body = resp.body()
        if len(body) <= MIN_IMAGE_BYTES:
            return False
        mime = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        if mime not in db.IMAGE_MIMES.values():
            mime = db.IMAGE_MIMES.get(os.path.splitext(urlparse(image_url).path)[1].lower())
            if not mime:  # only jpeg/png/webp are stored
                return False
        db.save_game_image(conn, game_id, body, mime, image_url)
        return True
    except Exception:
        return False


def auto_scroll(page):
    last_height = page.evaluate("document.body.scrollHeight")
    while True:
        page.evaluate("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(SCROLL_PAUSE_SEC)
        new_height = page.evaluate("document.body.scrollHeight")
        if new_height == last_height:
            break
        last_height = new_height


def collect_game_links(page) -> list[dict]:
    auto_scroll(page)
    soup = models.BeautifulSoup(page.content(), "html.parser")
    games_index = {}

    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].strip()
        if "/details/" not in href:
            continue
        full_url = urljoin(BASE_URL, href).split("?")[0].rstrip("/")
        slug = full_url.split("/details/")[-1].strip("/")
        if not slug:
            continue

        text_parts = [t.strip() for t in a_tag.stripped_strings if t.strip()]
        if not text_parts:
            continue

        platforms = set()
        status = "Released"
        countdown = None
        metascore = None
        clean_parts = []

        for img in a_tag.find_all("img"):
            alt = (img.get("alt") or "").lower()
            src = (img.get("src") or "").lower()
            if "nsw2e" in src or "switch 2 edition" in alt:
                platforms.update(["Switch 1", "Switch 2 Edition"])
            elif "nsw2" in src or "switch 2" in alt:
                platforms.add("Switch 2")

        for part in text_parts:
            if re.match(r"^In \d+ days?$", part, re.IGNORECASE):
                status = "Upcoming"
                countdown = part
            elif part.isdigit() and 10 <= int(part) <= 100 and len(text_parts) > 1:
                metascore = int(part)
            else:
                clean_parts.append(part)

        if not platforms:
            platforms.add("Switch 1")

        title = clean_parts[-1] if clean_parts else text_parts[-1]
        if full_url not in games_index:
            games_index[full_url] = {
                "slug": slug,
                "title": title,
                "url": full_url,
                "platforms": list(platforms),
                "status": status,
                "countdown": countdown,
                "metascore": metascore,
            }
        else:
            games_index[full_url]["platforms"] = list(set(games_index[full_url]["platforms"]) | platforms)
            if metascore and not games_index[full_url]["metascore"]:
                games_index[full_url]["metascore"] = metascore
            if countdown:
                games_index[full_url]["status"] = "Upcoming"
                games_index[full_url]["countdown"] = countdown

    return list(games_index.values())


def parse_and_save_game(page, base_info: dict):
    url = base_info["url"]
    page.goto(url, wait_until="domcontentloaded", timeout=GAME_DETAIL_TIMEOUT_MS)
    time.sleep(0.25)

    soup = models.BeautifulSoup(page.content(), "html.parser")
    now_dt = datetime.now()

    for heading in soup.find_all(["h2", "h3", "h4"]):
        if "explore games" in heading.get_text(strip=True).lower():
            parent_sec = heading.find_parent(["section", "div"])
            if parent_sec:
                parent_sec.decompose()
            else:
                for sib in list(heading.find_next_siblings()):
                    sib.decompose()
                heading.decompose()
            break

    main_container = soup.find("main") or soup.body
    lines = [line.strip() for line in main_container.stripped_strings if line.strip()]
    full_text = "\n".join(lines)

    json_ld_data = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            json_ld_data.append(json.loads(script.string))
        except Exception:
            pass

    image_url = None
    for img in main_container.find_all("img", src=True):
        if "/banners/" in img["src"]:
            image_url = urljoin(BASE_URL, img["src"])
            break
    if not image_url:
        og_img = soup.find("meta", property="og:image")
        if og_img and og_img.get("content"):
            image_url = urljoin(BASE_URL, og_img["content"])

    known_labels = {
        "Developer", "Editions", "Publisher", "Genre", "Tags",
        "Local players", "Online players", "Edition", "Size",
        "MSRP (inc. 21% tax)", "Main Story", "Main + Sides",
        "Completionist", "All Styles", "Cart type", "Cart code",
        "Version on cart | update", "Update size"
    }
    specs = {}
    for i, line in enumerate(lines):
        if line in known_labels and i + 1 < len(lines):
            val = lines[i + 1]
            if val not in known_labels and val != "-":
                specs[line] = val

    h2 = main_container.find("h2")
    title = h2.get_text(strip=True) if h2 and h2.get_text(strip=True) else base_info["title"]

    raw_date = base_info.get("countdown")
    status = base_info["status"]
    for line in lines[:10]:
        if "·" in line:
            parts = [p.strip() for p in line.split("·")]
            if len(parts) >= 2:
                raw_date = parts[-1]
        elif re.match(r"^In \d+ days?$", line, re.IGNORECASE):
            status = "Upcoming"
            raw_date = line

    release_date = text.parse_date_string(raw_date, now_dt)

    def extract_float(s: str | None) -> float | None:
        if not s:
            return None
        m = re.search(r"(\d+(?:[.,]\d+)?)", s)
        return float(m.group(1).replace(",", ".")) if m else None

    size_mb = extract_float(specs.get("Size"))
    pt_main = extract_float(specs.get("Main Story"))
    pt_sides = extract_float(specs.get("Main + Sides"))
    pt_comp = extract_float(specs.get("Completionist"))
    pt_all = extract_float(specs.get("All Styles"))

    summary_text = "\n".join(
        [p.get_text(strip=True) for p in main_container.find_all("p") if len(p.get_text(strip=True)) > 40]
    ) or None

    with state.DB_LOCK:
        conn = db.get_db_connection()
        cursor = conn.cursor()
        pub_id = db.get_or_create_id(cursor, "companies", specs.get("Publisher"))
        dev_id = db.get_or_create_id(cursor, "companies", specs.get("Developer"))

        cursor.execute(
            """
            INSERT INTO games (
                slug, title, nswitchex_url, status, release_date, metascore, summary,
                size_mb, local_players, online_players,
                playtime_main_hours, playtime_main_sides_hours,
                playtime_completionist_hours, playtime_all_styles_hours,
                publisher_id, developer_id, image_url,
                raw_json_ld, raw_page_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                title = excluded.title,
                status = excluded.status,
                release_date = COALESCE(excluded.release_date, games.release_date),
                metascore = COALESCE(excluded.metascore, games.metascore),
                summary = COALESCE(excluded.summary, games.summary),
                size_mb = COALESCE(excluded.size_mb, games.size_mb),
                local_players = COALESCE(excluded.local_players, games.local_players),
                online_players = COALESCE(excluded.online_players, games.online_players),
                playtime_main_hours = COALESCE(excluded.playtime_main_hours, games.playtime_main_hours),
                playtime_main_sides_hours = COALESCE(excluded.playtime_main_sides_hours, games.playtime_main_sides_hours),
                playtime_completionist_hours = COALESCE(excluded.playtime_completionist_hours, games.playtime_completionist_hours),
                playtime_all_styles_hours = COALESCE(excluded.playtime_all_styles_hours, games.playtime_all_styles_hours),
                publisher_id = COALESCE(excluded.publisher_id, games.publisher_id),
                developer_id = COALESCE(excluded.developer_id, games.developer_id),
                image_url = COALESCE(excluded.image_url, games.image_url),
                raw_json_ld = excluded.raw_json_ld,
                raw_page_text = excluded.raw_page_text,
                scraped_at = CURRENT_TIMESTAMP
            """,
            (
                base_info["slug"],
                title,
                url,
                status,
                release_date,
                base_info["metascore"],
                summary_text,
                size_mb,
                specs.get("Local players"),
                specs.get("Online players"),
                pt_main,
                pt_sides,
                pt_comp,
                pt_all,
                pub_id,
                dev_id,
                image_url,
                json.dumps(json_ld_data, ensure_ascii=False) if json_ld_data else None,
                full_text,
            ),
        )

        cursor.execute("SELECT id FROM games WHERE slug = ?", (base_info["slug"],))
        game_id = cursor.fetchone()[0]

        for plat in base_info["platforms"]:
            plat_id = db.get_or_create_id(cursor, "platforms", plat)
            if plat_id:
                cursor.execute("INSERT OR IGNORE INTO game_platforms (game_id, platform_id) VALUES (?, ?)", (game_id, plat_id))

        raw_tags = []
        if specs.get("Genre"):
            raw_tags.extend([g.strip() for g in specs["Genre"].split() if len(g.strip()) > 2])
        if specs.get("Tags"):
            raw_tags.extend([t.strip() for t in specs["Tags"].split() if len(t.strip()) >= 2])

        for t in set(raw_tags):
            tag_id = db.get_or_create_id(cursor, "tags", t)
            if tag_id:
                cursor.execute("INSERT OR IGNORE INTO game_tags (game_id, tag_id) VALUES (?, ?)", (game_id, tag_id))

        cart_type = specs.get("Cart type", "Physical (Unspecified)")
        cart_code = specs.get("Cart code")
        msrp = extract_float(specs.get("MSRP (inc. 21% tax)"))
        update_size = extract_float(specs.get("Update size"))

        ver_cart, ver_upd = None, None
        if specs.get("Version on cart | update") and "|" in specs["Version on cart | update"]:
            v_parts = [v.strip() for v in specs["Version on cart | update"].split("|")]
            ver_cart = v_parts[0] if v_parts[0] != "-" else None
            ver_upd = v_parts[1] if len(v_parts) > 1 and v_parts[1] != "-" else None

        region = "EUR" if (cart_code and "EUR" in cart_code.upper()) or msrp else "GLOBAL"

        cursor.execute(
            """
            INSERT INTO game_releases (
                game_id, region_code, cart_type, cart_code, version_on_cart,
                latest_update_version, update_size_mb, msrp_amount, currency
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'EUR')
            ON CONFLICT(game_id, region_code) DO UPDATE SET
                cart_type = excluded.cart_type,
                cart_code = COALESCE(excluded.cart_code, game_releases.cart_code),
                version_on_cart = COALESCE(excluded.version_on_cart, game_releases.version_on_cart),
                latest_update_version = COALESCE(excluded.latest_update_version, game_releases.latest_update_version),
                update_size_mb = COALESCE(excluded.update_size_mb, game_releases.update_size_mb),
                msrp_amount = COALESCE(excluded.msrp_amount, game_releases.msrp_amount)
            """,
            (game_id, region, cart_type, cart_code, ver_cart, ver_upd, update_size, msrp),
        )

        for k, v in specs.items():
            cursor.execute(
                """
                INSERT INTO game_specifications (game_id, spec_key, spec_value)
                VALUES (?, ?, ?)
                ON CONFLICT(game_id, spec_key) DO UPDATE SET spec_value = excluded.spec_value
                """,
                (game_id, k, v),
            )

        conn.commit()
        conn.close()

    # Network download stays outside DB_LOCK; SQLite's busy timeout covers the short write.
    img_conn = db.get_db_connection()
    try:
        download_image(page, img_conn, game_id, image_url)
    finally:
        img_conn.close()


def worker_scrape_catalog_chunk(chunk: list[dict], visible: bool):
    with models.sync_playwright() as p:
        browser = p.chromium.launch(headless=not visible)
        context = browser.new_context(
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            user_agent=USER_AGENT,
        )
        page = context.new_page()
        try:
            for info in chunk:
                try:
                    print(f"  [Catalog] {info['title']}")
                    parse_and_save_game(page, info)
                except Exception as e:
                    print(f"  [!] Σφάλμα στο {info['url']}: {e}")
                finally:
                    state.step_progress()
        finally:
            context.close()
            browser.close()
