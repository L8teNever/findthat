"""FindThat – sammelt geteilte Links aus der Home-Assistant-App und zeigt sie auf einer Ingress-Seite."""

import asyncio
import html
import json
import logging
import os
import re
import shutil
import socket
import time
import unicodedata
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse

import aiohttp
from aiohttp import WSMsgType, web

# Claude-Login und Shell-Verlauf sollen Neustarts und Updates überleben
_DATA = Path(os.environ.get("FINDTHAT_DATA", "/data"))
os.environ["HOME"] = str(_DATA / "home")
os.environ.setdefault("CLAUDE_CONFIG_DIR", str(_DATA / "claude"))
os.environ.setdefault("DISABLE_AUTOUPDATER", "1")
os.environ.setdefault("USE_BUILTIN_RIPGREP", "0")
os.environ.setdefault("TERM", "xterm-256color")

import analyze  # noqa: E402
from library import LibraryRoutes  # noqa: E402

DATA_DIR = Path(os.environ.get("FINDTHAT_DATA", "/data"))
ITEMS_FILE = DATA_DIR / "items.json"
THUMB_DIR = DATA_DIR / "thumbs"
COMMENTS_DIR = DATA_DIR / "comments"
OPTIONS_FILE = DATA_DIR / "options.json"
PREFS_FILE = DATA_DIR / "prefs.json"
STATIC_DIR = Path(__file__).parent / "static"
PORT = int(os.environ.get("FINDTHAT_PORT", "8099"))
TTYD_PORT = int(os.environ.get("FINDTHAT_TTYD_PORT", "7681"))
VIDEO_PLATFORMS = {"tiktok", "instagram", "youtube", "x", "facebook", "reddit"}



def container_env(name: str) -> str:
    """s6-overlay gibt dem Hauptprozess nicht immer die Container-Umgebung mit."""
    value = os.environ.get(name, "")
    if not value:
        try:
            value = Path("/run/s6/container_environment", name).read_text().strip()
        except OSError:
            pass
    return value


SUPERVISOR_TOKEN = container_env("SUPERVISOR_TOKEN") or container_env("HASSIO_TOKEN")
HA_WS = "ws://supervisor/core/websocket"
HA_API = "http://supervisor/core/api"
SUPERVISOR_API = "http://supervisor"
ADDON_SLUG = socket.gethostname().replace("-", "_")

UA = (
    "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
)
URL_RE = re.compile(r"https?://[^\s<>\"']+")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [findthat] %(message)s")
log = logging.getLogger("findthat")


# Auswahl in den Add-on-Optionen (streaming_services), muss zur Liste in config.yaml passen
SERVICE_NAMES = ["Netflix", "Amazon Prime Video", "Disney Plus", "WOW", "Sky Go", "Paramount Plus", "RTL+", "Joyn",
                 "Joyn Plus", "Crunchyroll", "Apple TV", "MagentaTV", "YouTube Premium", "DAZN", "Discovery+", "MUBI",
                 "ARD Mediathek", "ZDF", "Arte", "Pluto TV"]
_JS_ALIAS = {"rtlplusmax": "rtlplus", "rtlpluspremium": "rtlplus", "appletvplus": "appletv",
             "primevideo": "amazonprimevideo", "disney": "disneyplus", "sky": "skygo"}


def service_key(name: str) -> str:
    """Wie provKey() im Frontend."""
    k = re.sub(r"[^a-z0-9]", "", name.lower().replace("+", "plus"))
    return _JS_ALIAS.get(k, k)


def load_options() -> dict:
    try:
        return json.loads(OPTIONS_FILE.read_text())
    except (OSError, ValueError):
        return {}


class Store:
    def __init__(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        THUMB_DIR.mkdir(parents=True, exist_ok=True)
        COMMENTS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            self.items: list[dict] = json.loads(ITEMS_FILE.read_text())
        except (OSError, ValueError):
            self.items = []

    def save(self) -> None:
        tmp = ITEMS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1))
        tmp.replace(ITEMS_FILE)

    def get(self, item_id: str) -> dict | None:
        return next((i for i in self.items if i["id"] == item_id), None)

    def find_url(self, url: str) -> dict | None:
        return next((i for i in self.items if url in (i["url"], i.get("final_url"))), None)


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def platform_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    for key, name in (
        ("tiktok", "tiktok"),
        ("instagram", "instagram"),
        ("youtu", "youtube"),
        ("reddit", "reddit"),
        ("twitter", "x"),
        ("x.com", "x"),
        ("facebook", "facebook"),
        ("fb.watch", "facebook"),
        ("pinterest", "pinterest"),
        ("pin.it", "pinterest"),
    ):
        if key in host:
            return name
    return "web"


def meta_tag(page: str, prop: str) -> str:
    for pattern in (
        rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]+content=["\']([^"\']*)',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']{prop}["\']',
    ):
        m = re.search(pattern, page, re.I)
        if m:
            return html.unescape(m.group(1)).strip()
    return ""


async def tiktok_details(session: aiohttp.ClientSession, item: dict, url: str) -> None:
    """Titel, Autor und Cover aus den eingebetteten Seitendaten der TikTok-Videoseite."""
    try:
        async with session.get(url, headers=TT_HEADERS, timeout=aiohttp.ClientTimeout(total=20)) as r:
            page = await r.text()
        m = re.search(r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', page, re.S)
        if not m:
            return
        scope = json.loads(m.group(1)).get("__DEFAULT_SCOPE__", {})
        info = (scope.get("webapp.video-detail") or {}).get("itemInfo", {}).get("itemStruct") or {}
        author = info.get("author") or {}
        video = info.get("video") or {}
        item["title"] = item.get("title") or (info.get("desc") or "").strip()[:3000]
        item["author"] = item.get("author") or author.get("uniqueId") or author.get("nickname", "")
        item["thumb_src"] = item.get("thumb_src") or video.get("cover") or video.get("originCover") or ""
    except Exception as e:  # noqa: BLE001
        log.warning("TikTok-Details fehlgeschlagen %s: %s", url, e)


async def enrich(session: aiohttp.ClientSession, store: Store, item: dict) -> None:
    """Kurzlinks auflösen, Titel/Autor/Vorschaubild holen."""
    url = item["url"]
    page = ""
    try:
        async with session.get(url, headers={"User-Agent": UA}, allow_redirects=True,
                               timeout=aiohttp.ClientTimeout(total=20)) as r:
            item["final_url"] = str(r.url).split("?")[0] if item["platform"] == "tiktok" else str(r.url)
            if "text/html" in r.headers.get("Content-Type", ""):
                page = (await r.content.read(600_000)).decode("utf-8", "ignore")
    except Exception as e:  # noqa: BLE001
        log.warning("Abruf fehlgeschlagen %s: %s", url, e)

    target = item.get("final_url") or url
    oembed = None
    if item["platform"] == "tiktok":
        oembed = f"https://www.tiktok.com/oembed?url={quote(target, safe='')}"
    elif item["platform"] == "youtube":
        oembed = f"https://www.youtube.com/oembed?format=json&url={quote(target, safe='')}"

    if oembed:
        try:
            async with session.get(oembed, headers={"User-Agent": UA},
                                   timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status == 200:
                    data = await r.json(content_type=None)
                    item["title"] = data.get("title") or item.get("title", "")
                    item["author"] = data.get("author_name", "")
                    item["thumb_src"] = data.get("thumbnail_url", "")
        except Exception as e:  # noqa: BLE001
            log.warning("oEmbed fehlgeschlagen %s: %s", target, e)

    if item["platform"] == "tiktok" and not (item.get("title") and item.get("thumb_src")):
        await tiktok_details(session, item, target)

    if page:
        item["title"] = item.get("title") or meta_tag(page, "og:title") or meta_tag(page, "twitter:title")
        item["description"] = meta_tag(page, "og:description")[:400]
        item["thumb_src"] = item.get("thumb_src") or meta_tag(page, "og:image")
        if not item["title"]:
            m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
            if m:
                item["title"] = html.unescape(m.group(1)).strip()[:200]

    # Vorschaubild lokal speichern (TikTok-Bild-URLs laufen nach ein paar Stunden ab)
    if item.get("thumb_src"):
        try:
            async with session.get(item["thumb_src"], headers={"User-Agent": UA},
                                   timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status == 200:
                    (THUMB_DIR / f"{item['id']}.img").write_bytes(await r.read())
                    item["thumb"] = True
        except Exception as e:  # noqa: BLE001
            log.warning("Vorschaubild fehlgeschlagen: %s", e)

    if item.get("title", "").startswith("TikTok - Make Your Day"):
        item["title"] = ""
    item["status"] = "ok" if item.get("title") or item.get("thumb") else "unbekannt"
    store.save()
    if item["platform"] == "tiktok":
        await fetch_comments(session, store, item)


TT_API = "https://www.tiktok.com/api/comment/list/"
TT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": "https://www.tiktok.com/",
}
MAX_COMMENTS = 1000
MAX_REPLIES = 100


def _comment(c: dict) -> dict:
    user = c.get("user") or {}
    return {
        "user": user.get("nickname") or user.get("unique_id") or "?",
        "handle": user.get("unique_id", ""),
        "text": c.get("text", ""),
        "likes": c.get("digg_count", 0),
        "time": c.get("create_time", 0),
        "reply_total": c.get("reply_comment_total", 0),
        "replies": [],
    }


async def _tt_page(session: aiohttp.ClientSession, url: str, params: dict) -> dict:
    async with session.get(url, params=params, headers=TT_HEADERS,
                           timeout=aiohttp.ClientTimeout(total=20)) as r:
        return await r.json(content_type=None)


async def fetch_comments(session: aiohttp.ClientSession, store: Store, item: dict) -> None:
    """Liest alle Kommentare (mit Antworten) eines TikTok-Videos und speichert sie lokal."""
    m = re.search(r"/(?:video|photo)/(\d+)", item.get("final_url") or item["url"])
    if not m:
        return
    video_id = m.group(1)
    item["comments_status"] = "lädt"
    store.save()
    comments: list[dict] = []
    total = 0
    try:
        cursor = 0
        while len(comments) < MAX_COMMENTS:
            data = await _tt_page(session, TT_API, {"aid": "1988", "aweme_id": video_id,
                                                    "count": "50", "cursor": str(cursor)})
            total = data.get("total") or total
            batch = data.get("comments") or []
            comments += [_comment(c) | {"cid": c.get("cid")} for c in batch]
            if not data.get("has_more") or not batch:
                break
            cursor = data.get("cursor") or cursor + len(batch)
            await asyncio.sleep(0.3)

        for c in comments:
            if not c["reply_total"]:
                continue
            cursor = 0
            while len(c["replies"]) < MAX_REPLIES:
                data = await _tt_page(session, TT_API + "reply/", {
                    "aid": "1988", "item_id": video_id, "comment_id": c["cid"],
                    "count": "50", "cursor": str(cursor)})
                batch = data.get("comments") or []
                c["replies"] += [_comment(r) for r in batch]
                if not data.get("has_more") or not batch:
                    break
                cursor = data.get("cursor") or cursor + len(batch)
                await asyncio.sleep(0.3)

        (COMMENTS_DIR / f"{item['id']}.json").write_text(json.dumps(comments, ensure_ascii=False))
        item["comment_count"] = total or len(comments)
        item["comments_status"] = "ok"
        item["comments_time"] = time.time()
        log.info("%d Kommentare geladen für %s", len(comments), item["url"])
    except Exception as e:  # noqa: BLE001
        item["comments_status"] = "fehler"
        log.warning("Kommentare fehlgeschlagen für %s: %s", item["url"], e)
    store.save()


class App:
    def __init__(self) -> None:
        self.store = Store()
        self.session: aiohttp.ClientSession | None = None
        self.devices: dict[str, str] = {}
        self.notify_services: set[str] = set()
        self.device_service: dict[str, str] = {}
        self.panel_path = ADDON_SLUG
        self.tasks: set[asyncio.Task] = set()
        self.analysis_lock = asyncio.Lock()
        self.analysis_active: set[str] = set()
        self.analysis_queue: list[str] = []  # wartende Einträge in Reihenfolge
        self.ttyd: asyncio.subprocess.Process | None = None
        self.library = LibraryRoutes(self)
        self.users: dict[str, str] = {}  # HA-User-ID -> Anzeigename (aus person.*)

    @property
    def options(self) -> dict:
        """Immer frisch aus /data/options.json, damit geänderte Optionen ohne Neustart gelten."""
        return load_options()

    # ---------- Eintrag anlegen ----------
    async def user_name(self, user_id: str) -> str:
        """Anzeigename zu einer HA-User-ID über die person.*-Entitäten."""
        if not user_id:
            return ""
        if user_id not in self.users and SUPERVISOR_TOKEN and self.session:
            try:
                async with self.session.get(f"{HA_API}/states", headers=self._auth(),
                                            timeout=aiohttp.ClientTimeout(total=10)) as r:
                    self.read_persons(await r.json())
            except Exception as e:  # noqa: BLE001
                log.warning("Personen nicht lesbar: %s", e)
        return self.users.get(user_id, "")

    def read_persons(self, states: list) -> None:
        for st in states or []:
            if str(st.get("entity_id", "")).startswith("person."):
                a = st.get("attributes") or {}
                if a.get("user_id"):
                    self.users[a["user_id"]] = a.get("friendly_name") or st["entity_id"][7:]

    def assign_users(self) -> None:
        """Ältere Einträge ohne Benutzer bekommen ihn über das gleiche Gerät."""
        by_device = {i["device"]: (i["user_id"], i.get("user", "")) for i in reversed(self.store.items)
                     if i.get("user_id") and i.get("device")}
        changed = False
        for i in self.store.items:
            if i.get("user_id"):
                if self.users.get(i["user_id"]) and i.get("user") != self.users[i["user_id"]]:
                    i["user"] = self.users[i["user_id"]]
                    changed = True
            elif i.get("device") in by_device:
                i["user_id"], i["user"] = by_device[i["device"]]
                changed = True
        if changed:
            self.store.save()

    async def add(self, raw: dict, source: str, user_id: str = "", user: str = "") -> dict | None:
        text = raw.get("text") or ""
        url = raw.get("url") or ""
        if not url:
            m = URL_RE.search(text) or URL_RE.search(raw.get("entered") or "")
            url = m.group(0) if m else ""
        url = url.rstrip(".,;)")
        if not url:
            log.info("Teilen ohne Link ignoriert: %s", raw)
            return None

        existing = self.store.find_url(url)
        if existing:
            existing["shared_count"] = existing.get("shared_count", 1) + 1
            existing["time"] = time.time()
            self.store.save()
            return existing

        device = (
            raw.get("sourceDeviceName")
            or self.devices.get(raw.get("device_id", ""))
            or raw.get("device_id", "")
            or source
        )
        item = {
            "id": uuid.uuid4().hex[:12],
            "url": url,
            "platform": platform_of(url),
            "shared_text": (raw.get("entered") or text).strip()[:500],
            "subject": raw.get("subject", ""),
            "caller": (raw.get("caller") or "").replace("android-app://", ""),
            "device": device,
            "device_id": raw.get("device_id", ""),
            "user_id": user_id,
            "user": user or await self.user_name(user_id),
            "time": time.time(),
            "status": "lädt",
            "done": False,
            "note": "",
            "title": "",
        }
        self.store.items.insert(0, item)
        self.store.save()
        if user_id:
            self.assign_users()
        log.info("Neu: %s (%s, %s)", url, device, item["user"] or "?")
        opts = self.options
        if opts.get("open_app", True) and raw.get("device_id"):
            self.spawn(self.open_app(raw["device_id"], item["id"]))
        else:
            log.info("App öffnen übersprungen (open_app=%s, device_id=%s)", opts.get("open_app"), raw.get("device_id"))
        self.spawn(self._enrich_and_notify(item))
        return item

    def spawn(self, coro) -> asyncio.Task:
        """Task starten, Referenz halten und Fehler ins Log schreiben."""
        task = asyncio.create_task(coro)
        self.tasks.add(task)

        def done(t: asyncio.Task) -> None:
            self.tasks.discard(t)
            if not t.cancelled() and t.exception():
                log.error("Fehler im Hintergrund: %r", t.exception())
        task.add_done_callback(done)
        return task

    def _auth(self) -> dict:
        return {"Authorization": f"Bearer {SUPERVISOR_TOKEN}"}

    async def open_app(self, device_id: str, item_id: str = "") -> None:
        """Öffnet die Home-Assistant-App (Android) auf dem teilenden Handy direkt auf der FindThat-Seite."""
        service = self.device_service.get(device_id, "")
        log.info("Öffne App auf Gerät %s (Dienst %s)", device_id, service or "?")
        if service not in self.notify_services:
            try:
                async with self.session.get(f"{HA_API}/services", headers=self._auth(),
                                            timeout=aiohttp.ClientTimeout(total=15)) as r:
                    for dom in await r.json():
                        if dom.get("domain") == "notify":
                            self.notify_services = set(dom.get("services", {}))
            except Exception as e:  # noqa: BLE001
                log.warning("Dienste konnten nicht geladen werden: %s", e)
        if service not in self.notify_services:
            log.info("Kein Benachrichtigungsdienst für Gerät %s gefunden (%s)", device_id, service)
            return
        # Mit /fresh/<id>: nur dieses Gerät zeigt das „Wird erkannt“-Fenster
        sub = f"/fresh/{item_id}" if item_id else ""
        uri = f"homeassistant://navigate/{self.panel_path}{sub}?server=default"
        try:
            async with self.session.post(
                f"{HA_API}/services/notify/{service}",
                headers=self._auth(),
                timeout=aiohttp.ClientTimeout(total=20),
                json={
                    "message": "command_activity",
                    "data": {"intent_action": "android.intent.action.VIEW", "intent_uri": uri},
                },
            ) as r:
                log.info("App öffnen an %s gesendet (HTTP %s)", service, r.status)
        except Exception as e:  # noqa: BLE001
            log.warning("App öffnen fehlgeschlagen: %s", e)

    async def ensure_sidebar(self) -> None:
        """Schaltet „In Seitenleiste anzeigen“ automatisch ein."""
        try:
            async with self.session.get(f"{SUPERVISOR_API}/addons/self/info", headers=self._auth()) as r:
                info = (await r.json()).get("data", {})
            if info.get("ingress_entry"):
                asyncio.create_task(self.library.ensure_panel(info["ingress_entry"], info.get("slug", "")))
            else:
                log.warning("Filme-Seitenleiste: keine Ingress-Adresse vom Supervisor (%s)", sorted(info)[:20])
            if info and not info.get("ingress_panel"):
                await self.session.post(f"{SUPERVISOR_API}/addons/self/options",
                                        headers=self._auth(), json={"ingress_panel": True})
                log.info("FindThat in der Seitenleiste eingeschaltet")
        except Exception as e:  # noqa: BLE001
            log.warning("Seitenleiste konnte nicht eingeschaltet werden: %s", e)

    # ---------- Film-Erkennung ----------
    def wants_analysis(self, item: dict) -> bool:
        return item["platform"] in VIDEO_PLATFORMS

    async def run_analysis(self, item: dict) -> None:
        if not self.wants_analysis(item) or item["id"] in self.analysis_active:
            return
        if not analyze.claude_logged_in():
            item["analysis_status"] = "kein_login"
            self.store.save()
            return
        item["analysis_status"] = "wartet"
        self.analysis_active.add(item["id"])
        self.analysis_queue.append(item["id"])
        self.update_queue()
        try:
            async with self.analysis_lock:
                if item["id"] in self.analysis_queue:
                    self.analysis_queue.remove(item["id"])
                self.update_queue()
                if item not in self.store.items:  # inzwischen gelöscht
                    return
                await analyze.analyze(self.session, item, self.options, self.store.save)
        finally:
            if item["id"] in self.analysis_queue:
                self.analysis_queue.remove(item["id"])
            self.analysis_active.discard(item["id"])
            self.update_queue()

    def update_queue(self) -> None:
        """Schreibt jedem wartenden Eintrag seinen Platz in der Warteschlange."""
        by_id = {i["id"]: i for i in self.store.items}
        running = self.analysis_lock.locked()
        for n, iid in enumerate(self.analysis_queue, start=1):
            it = by_id.get(iid)
            if not it or it.get("analysis_status") != "wartet":
                continue
            ahead = n - (0 if running else 1)
            it["analysis_step"] = (f"In der Warteschlange – noch {ahead} davor …" if ahead > 0
                                   else "Gleich dran …")
        self.store.save()

    async def enrich_and_analyze(self, item: dict) -> None:
        await enrich(self.session, self.store, item)
        await self.run_analysis(item)

    async def _enrich_and_notify(self, item: dict) -> None:
        if self.wants_analysis(item):
            item["analysis_status"] = "wartet"
            item["analysis_step"] = "Kommentare werden gelesen …"
        await enrich(self.session, self.store, item)
        asyncio.create_task(self.run_analysis(item))
        service = (self.options.get("notify_service") or "").strip()
        if service and SUPERVISOR_TOKEN:
            domain, _, name = service.partition(".")
            if not name:
                domain, name = "notify", domain
            try:
                await self.session.post(
                    f"{HA_API}/services/{domain}/{name}",
                    headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"},
                    json={"title": "FindThat gespeichert", "message": item.get("title") or item["url"]},
                )
            except Exception as e:  # noqa: BLE001
                log.warning("Benachrichtigung fehlgeschlagen: %s", e)

    # ---------- Home Assistant Events ----------
    async def ha_listener(self) -> None:
        if not SUPERVISOR_TOKEN:
            log.warning("Kein SUPERVISOR_TOKEN – Home-Assistant-Events deaktiviert")
            return
        while True:
            try:
                async with self.session.ws_connect(HA_WS, heartbeat=30) as ws:
                    await ws.receive_json()  # auth_required
                    await ws.send_json({"type": "auth", "access_token": SUPERVISOR_TOKEN})
                    auth = await ws.receive_json()
                    if auth.get("type") != "auth_ok":
                        raise RuntimeError(f"Anmeldung fehlgeschlagen: {auth}")
                    await ws.send_json({"id": 1, "type": "config/device_registry/list"})
                    await ws.send_json({"id": 2, "type": "subscribe_events", "event_type": "mobile_app.share"})
                    await ws.send_json({"id": 3, "type": "get_services"})
                    await ws.send_json({"id": 4, "type": "get_panels"})
                    await ws.send_json({"id": 5, "type": "get_states"})
                    log.info("Mit Home Assistant verbunden, warte auf geteilte Links")
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        data = msg.json()
                        if data.get("id") == 1 and data.get("type") == "result":
                            for d in data.get("result") or []:
                                label = d.get("name_by_user") or d.get("name") or d["id"]
                                # Das Teilen-Event liefert die mobile_app-Kennung, nicht die Registry-ID
                                keys = [d["id"]] + [i[1] for i in d.get("identifiers", []) if i[0] == "mobile_app"]
                                for key in keys:
                                    self.devices[key] = label
                                    if d.get("name"):
                                        self.device_service[key] = "mobile_app_" + slugify(d["name"])
                        elif data.get("id") == 3 and data.get("type") == "result":
                            self.notify_services = set((data.get("result") or {}).get("notify", {}))
                        elif data.get("id") == 4 and data.get("type") == "result":
                            for key, panel in (data.get("result") or {}).items():
                                if (panel.get("config") or {}).get("addon") == ADDON_SLUG:
                                    self.panel_path = panel.get("url_path") or key
                        elif data.get("id") == 5 and data.get("type") == "result":
                            self.read_persons(data.get("result"))
                            self.assign_users()
                        elif data.get("type") == "event":
                            ev = data["event"]
                            await self.add(ev.get("data", {}), "Home Assistant",
                                           user_id=(ev.get("context") or {}).get("user_id") or "")
            except Exception as e:  # noqa: BLE001
                log.warning("Verbindung zu Home Assistant verloren: %s – neuer Versuch in 10 s", e)
            await asyncio.sleep(10)

    # ---------- HTTP ----------
    async def index(self, _: web.Request) -> web.Response:
        return web.FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @staticmethod
    def request_user(request: web.Request) -> tuple[str, str]:
        """Ingress liefert den angemeldeten HA-Benutzer als Header."""
        h = request.headers
        return (h.get("X-Remote-User-Id", ""),
                h.get("X-Remote-User-Display-Name") or h.get("X-Remote-User-Name", ""))

    def load_prefs(self) -> dict:
        try:
            return json.loads(PREFS_FILE.read_text())
        except (OSError, ValueError):
            return {}

    async def get_prefs(self, request: web.Request) -> web.Response:
        uid = self.request_user(request)[0] or "_"
        return web.json_response(self.load_prefs().get(uid, {"services": []}))

    async def put_prefs(self, request: web.Request) -> web.Response:
        uid = self.request_user(request)[0] or "_"
        body = await request.json()
        services = [str(x)[:60] for x in body.get("services") or []][:60]
        prefs = self.load_prefs()
        prefs[uid] = {"services": services}
        PREFS_FILE.write_text(json.dumps(prefs, ensure_ascii=False))
        return web.json_response(prefs[uid])

    async def me(self, request: web.Request) -> web.Response:
        uid, name = self.request_user(request)
        return web.json_response({"id": uid, "name": self.users.get(uid) or name})

    async def list_items(self, _: web.Request) -> web.Response:
        return web.json_response(self.store.items)

    async def post_item(self, request: web.Request) -> web.Response:
        body = await request.json()
        uid, uname = self.request_user(request)
        item = await self.add({"text": body.get("url", "")}, "Manuell", user_id=uid, user=uname)
        if not item:
            return web.json_response({"error": "Kein Link gefunden"}, status=400)
        return web.json_response(item)

    async def patch_item(self, request: web.Request) -> web.Response:
        item = self.store.get(request.match_info["id"])
        if not item:
            raise web.HTTPNotFound()
        body = await request.json()
        for key in ("done", "note"):
            if key in body:
                item[key] = body[key]
        self.store.save()
        return web.json_response(item)

    async def delete_item(self, request: web.Request) -> web.Response:
        item = self.store.get(request.match_info["id"])
        if not item:
            raise web.HTTPNotFound()
        self.store.items.remove(item)
        (THUMB_DIR / f"{item['id']}.img").unlink(missing_ok=True)
        (COMMENTS_DIR / f"{item['id']}.json").unlink(missing_ok=True)
        shutil.rmtree(analyze.FRAMES_DIR / item["id"], ignore_errors=True)
        self.store.save()
        return web.json_response({"ok": True})

    async def comments(self, request: web.Request) -> web.Response:
        item_id = request.match_info["id"]
        path = COMMENTS_DIR / f"{item_id}.json"
        if not re.fullmatch(r"[0-9a-f]{12}", item_id) or not path.exists():
            return web.json_response([])
        return web.Response(text=path.read_text(), content_type="application/json")

    async def refresh_item(self, request: web.Request) -> web.Response:
        item = self.store.get(request.match_info["id"])
        if not item:
            raise web.HTTPNotFound()
        item["status"] = "lädt"
        asyncio.create_task(self.enrich_and_analyze(item))
        return web.json_response(item)

    async def analyze_item(self, request: web.Request) -> web.Response:
        item = self.store.get(request.match_info["id"])
        if not item:
            raise web.HTTPNotFound()
        if item["id"] in self.analysis_active:
            return web.json_response(item)
        asyncio.create_task(self.run_analysis(item))
        await asyncio.sleep(0.05)
        return web.json_response(item)

    async def frame(self, request: web.Request) -> web.StreamResponse:
        item_id, n = request.match_info["id"], request.match_info["n"]
        path = analyze.FRAMES_DIR / item_id / f"frame{n}.jpg"
        if not re.fullmatch(r"[0-9a-f]{12}", item_id) or not n.isdigit() or not path.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Cache-Control": "no-cache"})

    async def layout(self, request: web.Request) -> web.Response:
        """Maße der Seite im HA-iframe (zur Fehlersuche), landen als sensor.findthat_layout in HA."""
        try:
            data = await request.json()
        except ValueError:
            raise web.HTTPBadRequest()
        data = {str(k)[:40]: v for k, v in list(data.items())[:40] if isinstance(v, (int, float, str, bool))}
        data["user"] = self.request_user(request)[1]
        log.info("Layout: %s", json.dumps(data, ensure_ascii=False))
        if SUPERVISOR_TOKEN:
            try:
                await self.session.post(f"{HA_API}/states/sensor.findthat_layout", headers=self._auth(),
                                        json={"state": time.strftime("%H:%M:%S"), "attributes": data})
            except Exception:  # noqa: BLE001
                pass
        return web.json_response({"ok": True})

    async def status(self, _: web.Request) -> web.Response:
        return web.json_response({
            "claude_login": analyze.claude_logged_in(),
            "tmdb": bool((self.options.get("tmdb_api_key") or "").strip()),
            "terminal": self.ttyd is not None and self.ttyd.returncode is None,
            "services": self.options.get("streaming_services") or getattr(self, "services_override", []),
        })

    # ---------- Aufräumen ----------
    def cleanup(self) -> None:
        """Löscht nach X Tagen alle gespeicherten Dateien eines Eintrags (Standbilder, Kommentare, Vorschaubild).
        Der Eintrag selbst mit Titel und erkanntem Film bleibt stehen."""
        days = self.options.get("cleanup_days")
        days = 30 if days is None else days
        for leftover in Path("/tmp").glob("findthat_*"):  # Video-Reste von abgebrochenen Downloads
            if time.time() - leftover.stat().st_mtime > 3600:
                leftover.unlink(missing_ok=True)
        if not days or days <= 0:
            return
        limit = time.time() - days * 86400
        changed = 0
        for item in self.store.items:
            if item.get("cleaned") or item.get("time", time.time()) > limit or item["id"] in self.analysis_active:
                continue
            shutil.rmtree(analyze.FRAMES_DIR / item["id"], ignore_errors=True)
            (COMMENTS_DIR / f"{item['id']}.json").unlink(missing_ok=True)
            (THUMB_DIR / f"{item['id']}.img").unlink(missing_ok=True)
            item.update(cleaned=time.time(), frames=0, thumb=False, comments_status="gelöscht")
            changed += 1
        if changed:
            self.store.save()
            log.info("Aufgeräumt: Dateien von %d Einträgen gelöscht (älter als %d Tage)", changed, days)

    async def cleanup_loop(self) -> None:
        while True:
            try:
                self.cleanup()
            except Exception as e:  # noqa: BLE001
                log.warning("Aufräumen fehlgeschlagen: %s", e)
            await self.refresh_all_offers()
            await asyncio.sleep(6 * 3600)

    async def refresh_all_offers(self) -> None:
        """Direktlinks/Logos von JustWatch nachladen und alle 3 Tage auffrischen (Angebote ändern sich)."""
        region = self.options.get("tmdb_region") or "DE"
        for item in list(self.store.items):
            m = item.get("media")
            if m and time.time() - (m.get("offers_time") or 0) > 3 * 86400:
                await analyze.refresh_offers(self.session, item, region)
                self.store.save()
                await asyncio.sleep(1)

    # ---------- Terminal (ttyd) ----------
    async def start_ttyd(self) -> None:
        if not shutil.which("ttyd"):
            log.info("ttyd nicht installiert – Terminal deaktiviert")
            return
        Path(os.environ["HOME"]).mkdir(parents=True, exist_ok=True)
        Path(os.environ["CLAUDE_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)
        shell = str(Path(__file__).parent / "terminal.sh")
        while True:
            self.ttyd = await asyncio.create_subprocess_exec(
                "ttyd", "-i", "127.0.0.1", "-p", str(TTYD_PORT), "-b", "/terminal", "-W",
                "-t", "fontSize=14", "-t", "titleFixed=FindThat Terminal",
                "-t", 'theme={"background":"#111318"}',
                "bash", shell, cwd=os.environ["HOME"],
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await self.ttyd.wait()
            log.warning("ttyd beendet (Code %s) – starte neu", self.ttyd.returncode)
            await asyncio.sleep(3)

    async def terminal_redirect(self, _: web.Request) -> web.Response:
        raise web.HTTPFound("terminal/")

    async def terminal(self, request: web.Request) -> web.StreamResponse:
        path = "/terminal/" + request.match_info["path"]
        target = f"http://127.0.0.1:{TTYD_PORT}{path}"
        if request.headers.get("Upgrade", "").lower() == "websocket":
            ws_client = web.WebSocketResponse(protocols=("tty",), max_msg_size=0)
            await ws_client.prepare(request)
            try:
                async with self.session.ws_connect(
                        target.replace("http://", "ws://"), protocols=("tty",), max_msg_size=0) as ws_server:
                    async def pipe(src, dst) -> None:
                        async for msg in src:
                            if msg.type == WSMsgType.BINARY:
                                await dst.send_bytes(msg.data)
                            elif msg.type == WSMsgType.TEXT:
                                await dst.send_str(msg.data)
                            else:
                                break
                    tasks = [asyncio.create_task(pipe(ws_client, ws_server)),
                             asyncio.create_task(pipe(ws_server, ws_client))]
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for t in tasks:
                        t.cancel()
            except aiohttp.ClientError as e:
                log.warning("Terminal-Verbindung fehlgeschlagen: %s", e)
            await ws_client.close()
            return ws_client
        try:
            async with self.session.get(target, params=request.query) as r:
                body = await r.read()
                headers = {k: v for k, v in r.headers.items()
                           if k.lower() in ("content-type", "cache-control", "etag")}
                return web.Response(body=body, status=r.status, headers=headers)
        except aiohttp.ClientError:
            return web.Response(status=503, text="Terminal startet noch …")

    async def thumb(self, request: web.Request) -> web.StreamResponse:
        item_id = request.match_info["id"]
        path = THUMB_DIR / f"{item_id}.img"
        if not re.fullmatch(r"[0-9a-f]{12}", item_id) or not path.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Cache-Control": "max-age=86400", "Content-Type": "image/jpeg"})

    async def start(self, app: web.Application) -> None:
        self.session = aiohttp.ClientSession()
        if SUPERVISOR_TOKEN:
            asyncio.create_task(self.ensure_sidebar())
            asyncio.create_task(self.migrate_services())
        self.log_status()
        asyncio.create_task(self.backfill_comments())
        app["ttyd"] = asyncio.create_task(self.start_ttyd())
        app["cleanup"] = asyncio.create_task(self.cleanup_loop())
        app["listener"] = asyncio.create_task(self.ha_listener())

    def log_status(self) -> None:
        """Kurzer Überblick im Add-on-Protokoll (Einstellungen → Apps → FindThat → Protokoll)."""
        items = self.store.items
        done = [i["analysis_timings"]["total"] for i in items if (i.get("analysis_timings") or {}).get("total")]
        log.info("Claude: %s · TMDB: %s · Streamingdienste: %s",
                 "angemeldet" if analyze.claude_logged_in() else "NICHT angemeldet (in FindThat auf „Terminal“ tippen)",
                 "Schlüssel eingetragen" if (self.options.get("tmdb_api_key") or "").strip() else "kein Schlüssel",
                 ", ".join(self.options.get("streaming_services") or []) or "keine gewählt")
        log.info("%d gespeichert · %d Filme/Serien erkannt%s", len(items), sum(1 for i in items if i.get("media")),
                 f" · im Schnitt {sum(done) / len(done):.0f} s pro Erkennung" if done else "")

    async def migrate_services(self) -> None:
        """Übernimmt die früher in der App gewählten Streamingdienste einmalig in die Add-on-Optionen."""
        opts = load_options()
        if opts.get("streaming_services") or not PREFS_FILE.exists():
            return
        keys = {k for p in self.load_prefs().values() for k in p.get("services") or []}
        names = [n for n in SERVICE_NAMES if service_key(n) in keys]
        if not names:
            return
        try:
            async with self.session.post(f"{SUPERVISOR_API}/addons/self/options", headers=self._auth(),
                                         json={"options": {**opts, "streaming_services": names}}) as r:
                if r.status == 200:
                    self.services_override = names  # options.json wird erst beim nächsten Start neu geschrieben
                    PREFS_FILE.rename(PREFS_FILE.with_suffix(".json.bak"))
                    log.info("Streamingdienste in die Optionen übernommen: %s", ", ".join(names))
                else:
                    log.warning("Streamingdienste übernehmen fehlgeschlagen: HTTP %s %s", r.status, await r.text())
        except Exception as e:  # noqa: BLE001
            log.warning("Streamingdienste übernehmen fehlgeschlagen: %s", e)

    async def backfill_comments(self) -> None:
        """Holt Kommentare für ältere TikToks nach, die noch keine haben."""
        for item in list(self.store.items):
            if item["platform"] != "tiktok" or item.get("cleaned"):
                continue
            if not item.get("title") or not item.get("thumb"):
                await enrich(self.session, self.store, item)  # holt die Kommentare gleich mit
            elif item.get("comments_status") != "ok":
                await fetch_comments(self.session, self.store, item)
        await self.recheck_matches()
        await self.backfill_seasons()
        await self.backfill_analysis()

    async def backfill_seasons(self) -> None:
        """Serien von vor 0.14.4 haben keine Staffel-Liste: einmal bei TMDB nachladen (für „Folgen“ abhaken)."""
        key = (self.options.get("tmdb_api_key") or "").strip()
        if not key:
            return
        region = self.options.get("tmdb_region") or "DE"
        done = 0
        for item in list(self.store.items):
            m = item.get("media")
            if not (m and m.get("type") == "tv" and m.get("tmdb_id") and not m.get("season_list")):
                continue
            try:
                d = await analyze.tmdb_details(self.session, "tv", m["tmdb_id"], key, region)
            except Exception as e:  # noqa: BLE001
                log.warning("Staffeln für %s nicht geladen: %s", m.get("title"), e)
                continue
            if d.get("season_list"):
                m["season_list"], m["seasons"] = d["season_list"], d.get("seasons") or m.get("seasons")
                self.store.save()
                done += 1
            await asyncio.sleep(0.3)
        if done:
            log.info("Staffeln für %d ältere Serien nachgeladen", done)

    async def recheck_matches(self) -> None:
        """Einmalig (0.12.2): unpassende Treffer und nicht gefundene Anime neu suchen (mit AniList)."""
        flag = DATA_DIR / ".recheck-0.12.2"
        if flag.exists():
            return
        region = self.options.get("tmdb_region") or "DE"
        for item in list(self.store.items):
            g, m, st = item.get("analysis") or {}, item.get("media"), item.get("analysis_status")
            if not g.get("title"):
                continue
            if st == "ok" and m:
                if m.get("source") == "anilist":
                    continue
                names = [g.get("title"), g.get("original_title"), *(g.get("alt_titles") or [])]
                if any(isinstance(n, str) and analyze.title_matches(n, m) for n in names):
                    continue
            elif not (st == "nicht_gefunden" and g.get("is_anime")):
                continue
            try:
                new = await analyze.find_media(self.session, g, self.options)
            except Exception as e:  # noqa: BLE001
                log.warning("Nachprüfung fehlgeschlagen: %s", e)
                return
            log.info("Nachprüfung: %s war „%s“, jetzt „%s“", g.get("title"), m.get("title"),
                     (new or {}).get("title", "nicht gefunden"))
            item["media"] = new
            if new:
                await analyze.refresh_offers(self.session, item, region)
                item["analysis_status"] = "ok"
            else:
                item["analysis_status"] = "nicht_gefunden"
            self.store.save()
        flag.write_text("ok")

    async def backfill_analysis(self) -> None:
        """Erkennt Filme für ältere Videos – auch sobald Claude später angemeldet wird."""
        while True:
            if analyze.claude_logged_in():
                for item in list(self.store.items):
                    status = item.get("analysis_status")
                    stale_login = status == "kein_login" and item.get("analysis_login") == analyze.login_stamp()
                    if (self.wants_analysis(item) and not item.get("done") and not stale_login
                            and status not in analyze.DONE_STATES and status != "fehler"):
                        await self.run_analysis(item)
            await asyncio.sleep(30)

    async def stop(self, app: web.Application) -> None:
        app["listener"].cancel()
        app["ttyd"].cancel()
        app["cleanup"].cancel()
        if self.ttyd and self.ttyd.returncode is None:
            self.ttyd.terminate()
        await self.session.close()

    def build(self) -> web.Application:
        app = web.Application()
        app.on_startup.append(self.start)
        app.on_cleanup.append(self.stop)
        app.router.add_get("/", self.index)
        app.router.add_get("/api/items", self.list_items)
        app.router.add_post("/api/items", self.post_item)
        app.router.add_patch("/api/items/{id}", self.patch_item)
        app.router.add_delete("/api/items/{id}", self.delete_item)
        app.router.add_post("/api/items/{id}/refresh", self.refresh_item)
        app.router.add_get("/api/thumb/{id}", self.thumb)
        app.router.add_get("/api/items/{id}/comments", self.comments)
        app.router.add_post("/api/items/{id}/analyze", self.analyze_item)
        app.router.add_get("/api/frame/{id}/{n}", self.frame)
        app.router.add_get("/api/status", self.status)
        app.router.add_post("/api/layout", self.layout)
        app.router.add_get("/api/me", self.me)
        app.router.add_get("/api/prefs", self.get_prefs)
        app.router.add_put("/api/prefs", self.put_prefs)
        self.library.routes(app)
        app.router.add_route("*", "/terminal/{path:.*}", self.terminal)
        app.router.add_get("/terminal", self.terminal_redirect)
        return app


if __name__ == "__main__":
    web.run_app(App().build(), host="0.0.0.0", port=PORT, access_log=None)
