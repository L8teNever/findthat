"""Filme-Seite: Suche, Merkliste und Gesehen – jede Person hat eigene Listen, sieht aber die der anderen."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path

from aiohttp import web

import analyze

log = logging.getLogger("findthat.library")
DATA_DIR = Path(os.environ.get("FINDTHAT_DATA", "/data"))
LIB_FILE = DATA_DIR / "library.json"
HA_CONFIG = Path("/homeassistant")
CARD_SRC = Path(__file__).parent / "static" / "filme-card.js"
DASHBOARD = "findthat-filme"
TITLE_TTL = 24 * 3600  # Anbieter einmal am Tag neu holen


class Library:
    def __init__(self) -> None:
        self.titles: dict[str, dict] = {}   # Schlüssel -> Film-Infos (wie item["media"])
        self.lists: dict[str, dict] = {}    # HA-User-ID -> {"watch": {key: zeit}, "seen": {key: zeit}, "eps": {key: ["1x3"]}}
        try:
            data = json.loads(LIB_FILE.read_text())
            self.titles, self.lists = data.get("titles", {}), data.get("lists", {})
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        tmp = LIB_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"titles": self.titles, "lists": self.lists}, ensure_ascii=False))
        tmp.replace(LIB_FILE)

    def user(self, uid: str) -> dict:
        u = self.lists.setdefault(uid or "_", {})
        u.setdefault("watch", {})
        u.setdefault("seen", {})
        u.setdefault("eps", {})
        return u


class LibraryRoutes:
    def __init__(self, srv) -> None:
        self.srv = srv
        self.lib = Library()

    # ---------- Hilfen ----------
    @property
    def key(self) -> str:
        return (self.srv.options.get("tmdb_api_key") or "").strip()

    @property
    def region(self) -> str:
        return self.srv.options.get("tmdb_region") or "DE"

    def names(self) -> dict[str, str]:
        return {uid: self.srv.users.get(uid, "") for uid in self.lib.lists}

    async def fetch_title(self, key: str, force: bool = False) -> dict | None:
        """Holt Infos zu einem Titel (zwischengespeichert, Anbieter täglich frisch)."""
        cached = self.lib.titles.get(key)
        if cached and not force and time.time() - cached.get("fetched", 0) < TITLE_TTL:
            return cached
        session = self.srv.session
        media = None
        try:
            if key.startswith("tmdb-") and self.key:
                _, kind, tid = key.split("-", 2)
                media = await analyze.tmdb_details(session, kind, tid, self.key, self.region)
            elif key.startswith("anilist-"):
                a = await analyze.anilist_by_id(session, int(key.split("-", 1)[1]))
                if a:
                    media = analyze.anilist_media(a)
                    if self.key:  # gibt es ihn bei TMDB? Dann mit Staffeln und Anbietern von dort
                        found = await analyze.tmdb_lookup(session, analyze.with_anilist(
                            {"title": media["title"], "is_anime": True, "type": media["type"]}, a), self.key, self.region)
                        if found:
                            media = found | {"anilist_id": a["id"]}
            if media:
                item = {"media": media}
                await analyze.refresh_offers(session, item, self.region)
                media["fetched"] = time.time()
                self.lib.titles[key] = media
                self.lib.save()
        except Exception as e:  # noqa: BLE001
            log.warning("Titel %s nicht geladen: %s", key, e)
        return media or cached

    # ---------- API ----------
    async def get_lib(self, request: web.Request) -> web.Response:
        uid = self.srv.request_user(request)[0] or "_"
        used = {k for lst in self.lib.lists.values() for part in lst.values() for k in part}
        return web.json_response({"me": uid, "users": self.names(), "lists": self.lib.lists,
                                  "titles": {k: _slim(v) for k, v in self.lib.titles.items() if k in used}})

    async def search(self, request: web.Request) -> web.Response:
        q = (request.query.get("q") or "").strip()[:100]
        if len(q) < 2:
            return web.json_response([])
        res: list[dict] = []
        try:
            if self.key:
                res = await analyze.tmdb_search(self.srv.session, q, self.key)
            if not res:  # ohne TMDB oder nichts gefunden: Anime bei AniList
                res = await analyze.anilist_search(self.srv.session, q)
        except Exception as e:  # noqa: BLE001
            return web.json_response({"error": str(e)[:200]}, status=502)
        return web.json_response(res[:30])

    async def title(self, request: web.Request) -> web.Response:
        key = request.query.get("key", "")
        if not (key.startswith("tmdb-") or key.startswith("anilist-")):
            return web.json_response({"error": "Unbekannter Titel"}, status=400)
        media = await self.fetch_title(key, force=request.query.get("force") == "1")
        if not media:
            return web.json_response({"error": "Titel nicht gefunden"}, status=404)
        return web.json_response(media)

    async def season(self, request: web.Request) -> web.Response:
        key, n = request.query.get("key", ""), int(request.query.get("n") or 1)
        media = self.lib.titles.get(key) or await self.fetch_title(key)
        if not media or not media.get("tmdb_id") or not self.key:
            return web.json_response([])
        cache = media.setdefault("season_cache", {})
        hit = cache.get(str(n))
        if not hit or time.time() - hit.get("t", 0) > TITLE_TTL:
            try:
                hit = {"t": time.time(), "eps": await analyze.tmdb_season(self.srv.session, media["tmdb_id"], n, self.key)}
            except Exception as e:  # noqa: BLE001
                return web.json_response({"error": str(e)[:200]}, status=502)
            cache[str(n)] = hit
            self.lib.save()
        return web.json_response(hit["eps"])

    async def mark(self, request: web.Request) -> web.Response:
        """{key, list: watch|seen, on: bool} – gesehen nimmt den Titel von der Merkliste."""
        uid = self.srv.request_user(request)[0] or "_"
        body = await request.json()
        key, which, on = str(body.get("key") or ""), body.get("list"), bool(body.get("on"))
        if which not in ("watch", "seen") or not key:
            return web.json_response({"error": "Ungültig"}, status=400)
        if on and key not in self.lib.titles:
            await self.fetch_title(key)
        u = self.lib.user(uid)
        if on:
            u[which][key] = time.time()
            if which == "seen":
                u["watch"].pop(key, None)
        else:
            u[which].pop(key, None)
            if which == "seen":
                u["eps"].pop(key, None)
        self.lib.save()
        return web.json_response(u)

    async def episode(self, request: web.Request) -> web.Response:
        """{key, eps: ["1x3", ...], on} – einzelne Folgen oder ganze Staffel als gesehen markieren."""
        uid = self.srv.request_user(request)[0] or "_"
        body = await request.json()
        key, on = str(body.get("key") or ""), bool(body.get("on"))
        eps = [str(e)[:12] for e in body.get("eps") or []][:500]
        if not key or not eps:
            return web.json_response({"error": "Ungültig"}, status=400)
        if key not in self.lib.titles:
            await self.fetch_title(key)
        u = self.lib.user(uid)
        have = set(u["eps"].get(key, []))
        have = have | set(eps) if on else have - set(eps)
        if have:
            u["eps"][key] = sorted(have, key=_ep_sort)
            if on:
                u["watch"].setdefault(key, time.time())  # angefangen = auf der Liste
        else:
            u["eps"].pop(key, None)
        self.lib.save()
        return web.json_response(u)

    def routes(self, app: web.Application) -> None:
        app.router.add_get("/api/lib", self.get_lib)
        app.router.add_get("/api/lib/search", self.search)
        app.router.add_get("/api/lib/title", self.title)
        app.router.add_get("/api/lib/season", self.season)
        app.router.add_post("/api/lib/mark", self.mark)
        app.router.add_post("/api/lib/episode", self.episode)

    # ---------- Eintrag „Filme“ in der HA-Seitenleiste ----------
    async def ensure_panel(self, ingress_entry: str, slug: str = "") -> None:
        """Legt ein Dashboard „Filme“ an, das die Filme-Seite zeigt (eigene Karte, Datei unter /local)."""
        try:
            www = HA_CONFIG / "www" / "findthat"
            if not HA_CONFIG.exists():
                log.info("Filme-Seitenleiste: kein Zugriff auf den HA-Konfigordner")
                return
            www.mkdir(parents=True, exist_ok=True)
            js = (CARD_SRC.read_text().replace("__INGRESS__", ingress_entry.rstrip("/"))
                  .replace("__SLUG__", slug))
            (www / "filme-card.js").write_text(js)
            version = hashlib.md5(js.encode()).hexdigest()[:8]
            url = f"/local/findthat/filme-card.js?v={version}"
            async with self.srv.session.ws_connect("ws://supervisor/core/websocket", heartbeat=30) as ws:
                await ws.receive_json()
                # Token wie im Rest von FindThat (os.environ ist unter s6 leer -> „Invalid access“)
                token = self.srv._auth()["Authorization"].removeprefix("Bearer ")
                await ws.send_json({"type": "auth", "access_token": token})
                auth = await ws.receive_json()
                if auth.get("type") != "auth_ok":
                    log.warning("Filme-Seitenleiste: Anmeldung bei Home Assistant fehlgeschlagen: %s", auth)
                    return
                n = 0

                async def call(msg: dict):
                    nonlocal n
                    n += 1
                    await ws.send_json({"id": n, **msg})
                    while True:
                        r = await ws.receive_json()
                        if r.get("id") == n:
                            return r

                res = (await call({"type": "lovelace/resources"})).get("result") or []
                mine = [r for r in res if "/local/findthat/filme-card.js" in r.get("url", "")]
                if not mine:
                    r = await call({"type": "lovelace/resources/create", "res_type": "module", "url": url})
                    log.info("Filme-Karte als Ressource eingetragen: %s", r.get("success"))
                elif mine[0]["url"] != url:
                    await call({"type": "lovelace/resources/update", "resource_id": mine[0]["id"],
                                "res_type": "module", "url": url})
                boards = (await call({"type": "lovelace/dashboards/list"})).get("result") or []
                if not any(b.get("url_path") == DASHBOARD for b in boards):
                    r = await call({"type": "lovelace/dashboards/create", "url_path": DASHBOARD, "title": "Filme",
                                    "icon": "mdi:movie-open-star", "show_in_sidebar": True,
                                    "require_admin": False, "mode": "storage"})
                    log.info("Dashboard „Filme“ angelegt: %s", r.get("success") or r.get("error"))
                cfg = {"views": [{"title": "Filme", "path": "filme", "type": "panel",
                                  "cards": [{"type": "custom:findthat-filme-card"}]}]}
                cur = (await call({"type": "lovelace/config", "url_path": DASHBOARD})).get("result")
                if cur != cfg:
                    r = await call({"type": "lovelace/config/save", "url_path": DASHBOARD, "config": cfg})
                    log.info("Filme-Dashboard gespeichert: %s", r.get("success") or r.get("error"))
                log.info("Filme-Seitenleiste bereit: /%s", DASHBOARD)
        except Exception as e:  # noqa: BLE001
            log.warning("Filme-Seitenleiste konnte nicht eingerichtet werden: %r", e)


def _ep_sort(e: str) -> tuple[int, int]:
    try:
        s, n = e.split("x")
        return int(s), int(n)
    except ValueError:
        return 0, 0


def _slim(m: dict) -> dict:
    """Für Listen reicht das Nötigste (Staffel-Cache bleibt auf dem Server)."""
    return {k: v for k, v in m.items() if k != "season_cache"}

