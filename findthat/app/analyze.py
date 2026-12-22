"""Film-/Serien-/Anime-Erkennung: Kommentare + Standbilder -> Claude Code (Abo-Login) -> TMDB."""

import asyncio
import json
import logging
import os
import re
import shutil
import difflib
import time
from pathlib import Path

import aiohttp

log = logging.getLogger("findthat")

DATA_DIR = Path(os.environ.get("FINDTHAT_DATA", "/data"))
FRAMES_DIR = DATA_DIR / "frames"
COMMENTS_DIR = DATA_DIR / "comments"
CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", str(DATA_DIR / "claude")))
FRAME_COUNT = 6
TMDB = "https://api.themoviedb.org/3"
TMDB_IMG = "https://image.tmdb.org/t/p/"

DONE_STATES = {"ok", "kein_film", "nicht_gefunden"}

HINTS = """- In den Kommentaren steht oft die Antwort, z. B. als Antwort auf "Filmname?", "wie heißt der Film",
  "anime name?" oder "sauce?". Kommentare mit vielen Likes sind meist zuverlässiger.
- Die Untertitel sind das, was im Clip gesprochen wird (automatisch erkannt, kann Fehler haben). Namen von
  Figuren, Orten oder Sätze, die du kennst, verraten oft den Titel.
- Anime: Kommentare nennen Anime oft englisch, japanisch (Romaji) oder abgekürzt
  (z. B. "AOT", "JJK", "MHA") – löse Abkürzungen auf. Bei Anime-Edits/AMVs mit mehreren Anime nimm den,
  der am meisten vorkommt.
- Hashtags in der Beschreibung nennen oft den Titel, zusammengeschrieben: #goodbyelara = "Goodbye Lara",
  #fyp, #viral, #edit, #movie usw. zählen nicht. Trenne solche Hashtags in Wörter.
- Bei Edits/AMVs nennen Hashtags oft nur den SONG oder KÜNSTLER der Musik (z. B. #colors #sawanohiroyuki,
  #phonk, Sänger-, Band- oder Liednamen), nicht den Film/Anime – das ist dann kein Titel.
- Nennen mehrere Kommentare oder ein Hashtag denselben Titel, ist DAS die Antwort – auch wenn du den Titel
  nicht kennst (Kurzserien, Drama-Apps, neue Serien). Ersetze ihn nie durch einen anderen, bekannteren Titel.
- "is_anime" nur, wenn es wirklich japanische Animation ist (Zeichentrickbild), nicht bei Realfilm.
- Ist der Clip gar kein Ausschnitt aus Film, Serie oder Anime (Gaming, Vlog, Meme ohne Bezug), sag das.
- "origin" sagt, was der Clip WIRKLICH ist:
  "ki" = KI-generiert (Kommentare sagen "AI", "KI", "Sora", "Veo", "AI slop", "fake trailer" o. Ä., oder die
  Bilder sehen klar nach KI aus). Auch bei KI-Fake-Trailern zu echten Filmen – dann is_media true mit dem
  echten Titel UND origin "ki".
  "youtube" = YouTube-/Internet-Projekt, Kurzfilm, Sketch oder Webserie eines Creators, kein Kino-/TV-/Streaming-
  Titel (Kommentare nennen z. B. einen Kanal). is_media true, wenn es ein fiktionales Werk ist.
  "fan" = Fanfilm, Fan-Edit oder Fan-Animation.
  Sonst null. In "origin_name" kommt der Name des Kanals, Creators oder Projekts, wenn bekannt, sonst null.
- Weißt du den Titel nicht, setze "title" auf null – nie "unbekannt", "unknown" oder Ähnliches.
- Schreib JEDEN Titel, den Kommentare (v. a. Antworten auf "wie heißt der Film?") oder Hashtags nennen, in
  "candidates" – auch wenn er nur ein Wort ist (z. B. "Robots") oder du ihn nicht kennst. Kurze Titel sind
  oft echte Filme. FindThat schlägt sie in der Filmdatenbank nach.

Beschreibung: {title}
Autor: @{author}

Untertitel (gesprochener Text):
{subs}

Kommentare (Likes in Klammern, Antworten eingerückt):
{comments}
"""

JSON_SPEC = """{{"is_media": true/false, "is_anime": true/false, "title": "deutscher oder bekannter Titel",
"original_title": "Originaltitel (bei Anime Romaji)", "alt_titles": ["englischer Titel", "weitere Namen"],
"year": 2014, "type": "movie" oder "tv", "season": null, "episode": null,
"confidence": "hoch"/"mittel"/"niedrig", "frames_match": {fm}, "need_images": {ni},
"candidates": ["Titel aus Kommentaren/Hashtags"],
"origin": null oder "ki"/"youtube"/"fan", "origin_name": "Kanal oder Projekt" oder null,
"reason": "1-2 Sätze auf Deutsch, woher du es weißt"}}"""

# Runde 1: nur Text (geht schnell, das Video lädt nebenher)
PROMPT_TEXT = """Du bekommst einen TikTok-Clip als Text: Beschreibung, Untertitel und die beliebtesten Kommentare.
Bilder bekommst du in dieser Runde NICHT. Benutze keine Tools.

Aufgabe: Finde heraus, aus welchem Film, welcher Serie oder welchem Anime der Clip stammt.
""" + HINTS + """
Setze "need_images": true, wenn du dir nicht sicher bist und die Bilder aus dem Video brauchst – z. B. wenn
Kommentare und Untertitel keinen klaren Titel nennen, sich widersprechen oder du nur rätst. Dann bekommst du
die Bilder in einer zweiten Runde. "need_images": false nur, wenn der Titel eindeutig im Text steht.

Antworte NUR mit diesem JSON, ohne weiteren Text:
""" + JSON_SPEC.replace("{fm}", "null").replace("{ni}", "true/false")

# Runde 2: Text + Collage aus den Standbildern
PROMPT_IMAGES = """Du bekommst einen TikTok-Clip: Beschreibung, Untertitel, die beliebtesten Kommentare und eine
Collage aus {n} Standbildern (collage.jpg im aktuellen Ordner, Reihenfolge links oben nach rechts unten).

Aufgabe: Finde heraus, aus welchem Film, welcher Serie oder welchem Anime der Clip stammt.
- Öffne collage.jpg EINMAL mit dem Read-Tool und prüfe, ob die Bilder zum Kandidaten passen
  (Schauspieler, Szene, Bildstil, eingeblendeter Text, Logos, Abspann). Anime erkennst du am Zeichenstil.
""" + HINTS + """{first}{cands}
Antworte am Ende NUR mit diesem JSON, ohne weiteren Text:
""" + JSON_SPEC.replace("{fm}", "true/false/null").replace("{ni}", "false")


# Runde 3: Recherche – Claude entscheidet selbst, welche Werkzeuge es braucht
PROMPT_RESEARCH = """Du bekommst einen TikTok-Clip: Beschreibung, Untertitel und die beliebtesten Kommentare.
Bisher ist der Titel nicht sicher gefunden. Du bist jetzt der Ermittler – sei hartnäckig, gib nicht früh auf.

Werkzeuge:
- Read: Bilder ansehen. Im Ordner liegen collage.jpg (6 Standbilder, links oben nach rechts unten,
  gleichmäßig über das Video verteilt) und frame1.jpg bis frame6.jpg.
- Bash, NUR diese Befehle:
  python3 /app/ft_tools.py info              → Länge des Videos
  python3 /app/ft_tools.py frame 3.5 12 20   → neue Standbilder an diesen Sekunden (t3.5.jpg, t12.jpg …),
                                               danach mit Read ansehen.
  python3 /app/ft_tools.py bild t12.jpg t20.jpg → Rückwärts-Bildersuche: Webseiten, auf denen dieses Standbild
                                               vorkommt (wie Google Lens). Liefert oft direkt Filmtitel, auch auf
                                               Russisch, Spanisch, Koreanisch usw., oder Namen von Schauspielern.
  python3 /app/ft_tools.py lens t12.jpg      → Google Lens liest Text im Bild (auch Japanisch, Koreanisch,
                                               Chinesisch) und übersetzt ihn – für Titel, Abspann, Logos, Schilder.
  Jeden Befehl einzeln aufrufen, ohne ";", "&&" oder Pipes – andere Befehle sind gesperrt.
- WebSearch / WebFetch: im Internet suchen. TMDB, IMDb, MyDramaList, AniList, MyAnimeList, HanCinema,
  Wikipedia, Kinopoisk bestätigen Titel.

Pflichtprogramm, bevor du "nicht gefunden" sagst (in dieser Reihenfolge, so weit nötig):
1. Werte die automatische Bildersuche unten aus. Titel, die bei mehreren Bildern oder auf mehreren Seiten
   auftauchen, sind heiße Spuren – auch übersetzte Titel (z. B. russisch "Последний рассвет" = "The Last Sunrise").
   Viele Treffer sind Rauschen (Pinterest-Sammlungen, Musikvideos, Fan-Edits) – ignoriere die.
2. Zieh weitere Standbilder: Gesichter in Nahaufnahme, markante Orte, Szenen ohne TikTok-Text, Anfang und Ende.
   Schick die besten 3–6 durch "bild". Text, Abspann oder Logos im Bild → "lens".
3. Schauspieler-Weg: Du erkennst niemanden am Gesicht. Nennt aber die Bildersuche, Lens oder ein Kommentar einen
   Schauspielernamen, such per Websuche dessen Filme/Serien der passenden Jahre und gleiche die Handlung ab.
4. Suche markante Sätze aus den Untertiteln in Anführungszeichen, Figurennamen und Hinweise aus den Kommentaren.
5. Jede heiße Spur bestätigen: Websuche nach dem Titel + Handlung/Darsteller und mit den Bildern vergleichen.

Hast du eine Spur, bleib dran, bis sie bestätigt oder klar widerlegt ist. Nutze bis zu etwa 35 Schritte;
spätestens dann antworte mit dem besten Stand. Nimm einen Titel, wenn mindestens zwei unabhängige Hinweise
passen (z. B. zwei Bildersuchen, oder Bildersuche + Handlung); sonst "title": null und "confidence": "niedrig".
Gib den offiziellen Originaltitel oder englischen Titel an, so wie er bei TMDB/AniList steht.
In "reason" schreib kurz, welche Hinweise den Ausschlag gaben (z. B. "Bildersuche bei 2 Bildern + IMDb").
""" + HINTS + """{first}{cands}{auto}
Antworte am Ende NUR mit diesem JSON, ohne weiteren Text:
""" + JSON_SPEC.replace("{fm}", "true/false/null").replace("{ni}", "false")
RESEARCH_TOOLS = ["--tools", "Read,Bash,WebSearch,WebFetch",
                  "--allowedTools", "Read,WebSearch,WebFetch,Bash(python3 /app/ft_tools.py:*)",
                  "--max-turns", "50"]
RESEARCH_TIMEOUT = 480


def claude_logged_in() -> bool:
    return (CLAUDE_DIR / ".credentials.json").exists()


def login_stamp() -> float:
    """Ändert sich bei jedem neuen Login – damit fehlgeschlagene Items nur dann erneut laufen."""
    try:
        return (CLAUDE_DIR / ".credentials.json").stat().st_mtime
    except OSError:
        return 0.0


def comments_text(item_id: str, limit: int = 60) -> str:
    try:
        comments = json.loads((COMMENTS_DIR / f"{item_id}.json").read_text())
    except (OSError, ValueError):
        return "(keine Kommentare)"
    lines = []
    for c in sorted(comments, key=lambda c: c.get("likes", 0), reverse=True)[:limit]:
        lines.append(f"- {c['user']} ({c.get('likes', 0)}): {c['text']}")
        for r in sorted(c.get("replies", []), key=lambda r: r.get("likes", 0), reverse=True)[:5]:
            lines.append(f"    - {r['user']} ({r.get('likes', 0)}): {r['text']}")
    return "\n".join(lines) or "(keine Kommentare)"


async def run(*cmd: str, cwd: Path | None = None, timeout: int = 180, env: dict | None = None) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=cwd, env=env, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise RuntimeError(f"{cmd[0]} hat zu lange gebraucht")
    return proc.returncode, out.decode("utf-8", "ignore"), err.decode("utf-8", "ignore")


def vtt_text(raw: str, limit: int = 4000) -> str:
    """WebVTT -> reiner Text, doppelte Zeilen raus."""
    out: list[str] = []
    for line in raw.splitlines():
        line = re.sub(r"<[^>]+>", "", line).strip()
        if (not line or line == "WEBVTT" or "-->" in line or line.isdigit()
                or re.match(r"^(NOTE|STYLE|Kind:|Language:)", line)):
            continue
        if not out or out[-1] != line:
            out.append(line)
    return "\n".join(out)[:limit]


def _sub_rank(path: Path) -> tuple[int, str]:
    lang = path.name.split(".")[-2].lower() if path.name.count(".") >= 2 else ""
    return (0 if lang.startswith(("de", "deu")) else 1 if lang.startswith(("en", "eng")) else 2, path.name)


async def fetch_subtitles(item: dict) -> str:
    """Untertitel (eigene und automatische) ohne Video laden – dauert ca. 2 s."""
    target = Path(f"/tmp/findthat_subs_{item['id']}")
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    try:
        await run("yt-dlp", "-q", "--no-warnings", "--no-playlist", "--skip-download",
                  "--write-subs", "--write-auto-subs", "--sub-langs", "all", "--sub-format", "vtt/best",
                  "--write-description",
                  "-o", str(target / "s.%(ext)s"), item.get("final_url") or item["url"], timeout=40)
        desc = target / "s.description"
        if desc.exists():
            full = desc.read_text("utf-8", "ignore").strip()[:3000]
            if len(full) > len(item.get("title") or ""):
                item["title"] = full  # Beschreibung ungekürzt, z. B. "Name: …" am Ende
            desc.unlink()
        files = sorted(target.glob("s.*"), key=_sub_rank)
        for f in files:
            text = vtt_text(f.read_text("utf-8", "ignore"))
            if text:
                return text
        return ""
    except Exception as e:  # noqa: BLE001 – ohne Untertitel geht es auch
        log.info("Keine Untertitel für %s: %s", item["url"], e)
        return ""
    finally:
        shutil.rmtree(target, ignore_errors=True)


async def extract_frames(item: dict) -> list[Path]:
    """Video mit yt-dlp laden (480p reicht), Standbilder parallel ziehen und zu einer Collage kleben."""
    target = FRAMES_DIR / item["id"]
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    video = video_path(item["id"])
    try:
        code, _, err = await run("yt-dlp", "-q", "--no-warnings", "--no-playlist",
                                 "-f", "best[height<=480][ext=mp4]/best[height<=720][ext=mp4]/best[ext=mp4]/best",
                                 "-o", str(video), item.get("final_url") or item["url"], timeout=180)
        if code != 0 or not video.exists():
            raise RuntimeError(f"Video-Download fehlgeschlagen: {err.strip()[-200:]}")
        _, out, _ = await run("ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", str(video))
        duration = float(out.strip() or 0) or 10.0

        async def grab(n: int) -> Path | None:
            at = duration * (n + 0.5) / FRAME_COUNT
            path = target / f"frame{n + 1}.jpg"
            await run("ffmpeg", "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video),
                      "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(path), timeout=60)
            return path if path.exists() else None

        frames = [f for f in await asyncio.gather(*(grab(n) for n in range(FRAME_COUNT))) if f]
        if len(frames) == FRAME_COUNT:
            await run("ffmpeg", "-y", "-v", "error", "-start_number", "1", "-i", str(target / "frame%d.jpg"),
                      "-vf", "scale=320:-2,tile=3x2:padding=6:color=white", "-frames:v", "1", "-q:v", "4",
                      str(target / "collage.jpg"), timeout=60)
        return frames  # Video bleibt für die Recherche-Runde liegen, drop_video() räumt auf
    except BaseException:
        drop_video(item["id"])
        raise


def video_path(item_id: str) -> Path:
    return Path(f"/tmp/findthat_{item_id}.mp4")


def drop_video(item_id: str) -> None:
    for f in Path("/tmp").glob(f"findthat_{item_id}.*"):  # Video samt .part-Resten weg
        f.unlink(missing_ok=True)


async def ask_claude(item: dict, workdir: Path, model: str, subs: str, first: dict | None = None,
                     with_images: bool = True, cands: str = "", research: bool = False, auto: str = "") -> dict:
    fields = dict(title=item.get("title") or "-", author=item.get("author") or "-",
                  comments=comments_text(item["id"]), subs=subs or "(keine Untertitel)")
    timeout = 90
    env = {**os.environ, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
    if research:
        hint = ""
        if first and (first.get("title") or first.get("reason")):
            hint = (f"\nBisheriger Stand: Titel \"{first.get('title') or '–'}\" (Sicherheit "
                    f"{first.get('confidence') or '?'}). Begründung: {first.get('reason') or '–'}\n")
            if first.get("not_found"):
                hint += "Diesen Titel gibt es so aber NICHT in TMDB/AniList – vermutlich falsch geschrieben, falsch " \
                        "erinnert oder ein anderer Name. Finde den richtigen offiziellen Titel.\n"
        prompt = PROMPT_RESEARCH.format(first=hint, cands=cands, auto=auto, **fields)
        args = list(RESEARCH_TOOLS)
        timeout = RESEARCH_TIMEOUT
        env["FINDTHAT_VIDEO"] = str(video_path(item["id"]))
    elif with_images:
        hint = ""
        if first and first.get("title"):
            hint = (f"\nEin erster Blick nur auf den Text tippte auf: \"{first['title']}\" "
                    f"(Sicherheit {first.get('confidence') or '?'}). Prüfe das an der Collage, übernimm es nicht blind.\n")
        if not (workdir / "collage.jpg").exists():  # Collage fehlgeschlagen: Einzelbilder
            hint += "\nHinweis: Statt collage.jpg gibt es nur die Einzelbilder frame1.jpg bis frame6.jpg.\n"
        prompt = PROMPT_IMAGES.format(n=FRAME_COUNT, first=hint, cands=cands, **fields)
        args = ["--tools", "Read", "--allowedTools", "Read", "--max-turns", "12"]
    else:
        prompt = PROMPT_TEXT.format(**fields)
        args = ["--tools", "", "--max-turns", "2"]
    for attempt in range(2):  # Hängt Claude, einmal neu versuchen statt Minuten zu warten
        try:
            t0 = time.monotonic()
            code, out, err = await run("claude", "-p", prompt, "--model", model or "haiku",
                                       "--output-format", "json", *args, *SLIM_ARGS,
                                       cwd=workdir, timeout=timeout, env=env)
            if code and re.search(r"unknown option|unrecognized", err, re.I):  # ältere Claude-Version
                log.warning("Claude kennt den schlanken Aufruf nicht (%s), normaler Aufruf", err.strip()[-120:])
                args = ["--allowedTools", "Read", "--max-turns", "12"] if with_images else \
                       ["--disallowedTools", "Read,Bash,Write,Edit,Glob,Grep,WebFetch,WebSearch,Task", "--max-turns", "2"]
                if research:
                    args = RESEARCH_TOOLS[2:]
                code, out, err = await run("claude", "-p", prompt, "--model", model or "haiku",
                                           "--output-format", "json", *args, cwd=workdir, timeout=timeout, env=env)
            try:
                api = json.loads(out).get("duration_api_ms")
                log.info("Claude%s: %.1f s, davon %.1f s Antwort, %s Schritte", " (Recherche)" if research else "",
                         time.monotonic() - t0, (api or 0) / 1000, json.loads(out).get("num_turns"))
            except ValueError:
                pass
            break
        except RuntimeError:
            if research:
                raise RuntimeError(f"Claude-Recherche hat länger als {timeout} s gebraucht")
            if attempt:
                raise RuntimeError(f"Claude hat zweimal länger als {timeout} s gebraucht")
            log.warning("Claude hängt bei %s, neuer Versuch", item["url"])
    try:
        result = json.loads(out)
    except ValueError:
        text = (out + err).strip()
        if re.search(r"log ?in|/login|api key|credential|auth", text, re.I):
            raise PermissionError(text[-300:])
        raise RuntimeError(f"Claude: {text[-300:] or f'Exit-Code {code}'}")
    text = result.get("result") or ""
    if result.get("is_error"):
        if re.search(r"log ?in|/login|api key|credential|auth", text, re.I):
            raise PermissionError(text[-300:])
        raise RuntimeError(f"Claude: {text[-300:]}")
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError(f"Claude hat kein JSON geliefert: {text[-200:]}")
    return clean_guess(json.loads(m.group(0)))


PLACEHOLDER_TITLES = {"unbekannt", "unknown", "unklar", "nicht erkannt", "nicht bekannt", "keine ahnung",
                      "n a", "na", "none", "null", "kein titel", "ohne titel", "unknown title",
                      "unbekannter titel", "unbekannter anime", "unbekannter film", "unbekannte serie",
                      "unknown anime", "unknown movie", "unknown series", "tbd", "anime", "film", "serie"}


def is_placeholder(title) -> bool:
    """„unbekannt“ & Co. sind kein Titel – sonst findet TMDB z. B. „Täter unbekannt“."""
    if not isinstance(title, str):
        return True
    t = re.sub(r"[^a-z0-9äöüß]+", " ", title.lower()).strip()
    return not t or t in PLACEHOLDER_TITLES


def clean_guess(guess: dict) -> dict:
    if not isinstance(guess, dict):
        return {}
    for k in ("title", "original_title"):
        if is_placeholder(guess.get(k)):
            guess[k] = None
    guess["alt_titles"] = [a for a in (guess.get("alt_titles") or []) if not is_placeholder(a)]
    if not guess.get("title"):  # ohne Titel, aber mit Original-/Alternativnamen: den nehmen
        guess["title"] = guess.get("original_title") or next(iter(guess["alt_titles"]), None)
    guess["others"] = [o for o in (guess.get("others") or []) if isinstance(o, dict) and not is_placeholder(o.get("title"))]
    return guess


SLIM_ARGS = ["--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
             "--system-prompt", "Du erkennst Filme, Serien und Anime aus TikToks und anderen Kurzvideos. "
             "Folge genau der Anweisung im Text und antworte am Ende nur mit dem verlangten JSON."]


async def candidate_info(session: aiohttp.ClientSession, guess: dict, key: str) -> str:
    """Titel aus Kommentaren bei TMDB nachschlagen und Claude die Handlung mitgeben.
    Sonst verwirft Claude z. B. "Robots" (2023) als zu allgemein, weil es den Film nicht kennt."""
    if not key:
        return ""
    names = [guess.get("title")] + list(guess.get("candidates") or []) + list(guess.get("alt_titles") or [])
    seen, queries = set(), []
    for n in names:
        if isinstance(n, str) and n.strip() and not is_placeholder(n) and n.strip().lower() not in seen:
            seen.add(n.strip().lower())
            queries.append(n.strip())
    if not queries:
        return ""
    headers, auth = _tmdb_req(key)

    async def one(q: str) -> list[dict]:
        try:
            async with session.get(f"{TMDB}/search/multi", headers=headers,
                                   params={**auth, "query": q, "language": "de-DE", "include_adult": "false"},
                                   timeout=aiohttp.ClientTimeout(total=8)) as r:
                data = await r.json() if r.status == 200 else {}
        except Exception as e:  # noqa: BLE001
            log.info("Kandidat %r nicht nachschlagbar: %s", q, e)
            return []
        res = [x for x in data.get("results") or [] if x.get("media_type") in ("movie", "tv")]
        # Gleichnamige zuerst: „Robots“ (2023) steht bei TMDB erst hinter „Love, Death & Robots“
        same = [x for x in res if _norm_title(x.get("title") or x.get("name") or "") == _norm_title(q)]
        return (same[:4] + [x for x in res[:3] if x not in same])[:6]

    lines, done = [], set()
    for q, results in zip(queries[:4], await asyncio.gather(*(one(q) for q in queries[:4]))):
        for x in results:
            if x["id"] in done:
                continue
            done.add(x["id"])
            date = x.get("release_date") or x.get("first_air_date") or ""
            name = x.get("title") or x.get("name") or ""
            orig = x.get("original_title") or x.get("original_name") or ""
            plot = (x.get("overview") or "").replace("\n", " ")[:350] or "(keine Beschreibung)"
            kind = "Film" if x["media_type"] == "movie" else "Serie"
            lines.append(f"- \"{name}\"" + (f" / \"{orig}\"" if orig and orig != name else "")
                         + f" ({kind}, {date[:4] or '?'}): {plot}")
    if not lines:
        return ""
    return ("\nTreffer aus der Filmdatenbank TMDB für die Titel, die in den Kommentaren genannt wurden:\n"
            + "\n".join(lines) + "\nPasst die Handlung eines Treffers zu Untertiteln, eingeblendetem Text oder "
            "den Bildern (Namen, Thema, Schauspieler), dann ist das die Antwort – auch wenn du den Film nicht kennst. "
            "Nimm dann genau diesen Titel und dieses Jahr.\n")


def text_is_enough(guess: dict) -> bool:
    if guess.get("need_images") or guess.get("confidence") != "hoch":
        return False
    # sicher KI oder YouTube-Projekt ohne Titel: Bilder bringen nichts mehr
    return bool((guess.get("is_media") and guess.get("title")) or guess.get("origin") in ("ki", "youtube"))


def wants_research(guess: dict, media: dict | None, options: dict) -> bool:
    """Recherche-Runde nur, wenn es nach Film/Serie/Anime aussieht, aber nichts sicher gefunden ist."""
    if options.get("claude_research") is False:
        return False
    if guess.get("origin") in ("ki", "youtube") and guess.get("confidence") == "hoch":
        return False
    if not guess.get("is_media"):
        return guess.get("confidence") == "niedrig"
    if not guess.get("title") or guess.get("confidence") == "niedrig":
        return True
    # Titel da, aber nirgends gefunden (ohne TMDB-Schlüssel findet nur AniList Anime)
    return not media and bool((options.get("tmdb_api_key") or "").strip() or guess.get("is_anime"))


async def auto_image_search(workdir: Path) -> str:
    """Vor der Recherche: 4 Standbilder aus der Mitte rückwärts suchen, damit Claude gleich Spuren hat."""
    import ft_tools
    frames = [workdir / f"frame{n}.jpg" for n in (2, 3, 4, 5) if (workdir / f"frame{n}.jpg").exists()]
    if not frames:
        return ""

    def one(f: Path) -> str:
        try:
            return ft_tools.reverse_search(str(f), limit=8)
        except Exception as e:  # noqa: BLE001
            return f"Bildersuche fehlgeschlagen: {str(e)[:120]}"
    results = await asyncio.gather(*(asyncio.to_thread(one, f) for f in frames))
    with (workdir / "ft_log.txt").open("a", encoding="utf-8") as log_f:
        for f, r in zip(frames, results):
            log_f.write(f"auto-bild {f.name}: {(r.splitlines() or [''])[0][:200]}\n")
    return "\nAutomatische Bildersuche (schon erledigt):\n" + "\n".join(
        f"== {f.name}:\n{r}" for f, r in zip(frames, results)) + "\n"


async def research(session: aiohttp.ClientSession, item: dict, guess: dict, model: str, subs: str,
                   options: dict, video_task: asyncio.Task | None, found: bool) -> dict | None:
    """Runde 3: Claude ermittelt mit Werkzeugen (Bildersuche, Standbilder nach Zeit, Google Lens, Websuche)."""
    if video_task:
        try:
            item["frames"] = len(await video_task)
        except Exception as e:  # noqa: BLE001 – dann eben ohne Video, Websuche geht trotzdem
            log.info("Recherche ohne Video: %s", e)
    workdir = Path(f"/tmp/findthat_res_{item['id']}")
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)
    try:
        for f in (FRAMES_DIR / item["id"]).glob("*.jpg"):
            shutil.copy(f, workdir / f.name)
        first = dict(guess)
        first["not_found"] = bool(guess.get("title") and guess.get("is_media") and not found)
        cands, auto = await asyncio.gather(
            candidate_info(session, guess, (options.get("tmdb_api_key") or "").strip()), auto_image_search(workdir))
        better = await ask_claude(item, workdir, model, subs, first=first, cands=cands, research=True, auto=auto)
        better["mode"] = "recherche"
        return better
    except PermissionError:
        raise
    except Exception as e:  # noqa: BLE001 – Recherche ist ein Bonus, die alte Antwort bleibt
        log.warning("Recherche fehlgeschlagen für %s: %s", item["url"], e)
        return None
    finally:
        try:
            steps = (workdir / "ft_log.txt").read_text("utf-8").strip()
            log.info("Recherche-Werkzeuge (%s, Modell %s):\n%s", item["id"], model, steps or "keine")
        except OSError:
            log.info("Recherche-Werkzeuge (%s, Modell %s): keine", item["id"], model)
        shutil.rmtree(workdir, ignore_errors=True)


# ---------- AniList: Anime-Datenbank (kostenlos, ohne Schlüssel) ----------
ANILIST = "https://graphql.anilist.co"
ANILIST_QUERY = """query ($q: String) { Page(perPage: 6) { media(search: $q, type: ANIME) {
  id siteUrl format episodes nextAiringEpisode { episode } seasonYear startDate { year } averageScore genres synonyms
  title { romaji english native } coverImage { extraLarge large } description(asHtml: false) } } }"""


def _anilist_names(a: dict) -> list[str]:
    t = a.get("title") or {}
    return [n for n in (t.get("english"), t.get("romaji"), t.get("native"), *(a.get("synonyms") or [])) if n]


def _anilist_variants(q: str) -> list[tuple[str, str]]:
    """Suchbegriffe für AniList: „Mera × Death … Ijō“ findet AniList nur als „Mera×Death … Ijou“."""
    fixed = re.sub(r"\s*[×x]\s*(?=[A-ZÄÖÜ])", "×", q)  # „Mera x Death“ / „Mera × Death“ -> „Mera×Death“
    fixed = fixed.translate(str.maketrans({"ō": "ou", "ū": "uu", "ā": "aa", "ī": "ii", "ē": "ei",
                                           "Ō": "Ou", "Ū": "Uu", "Ā": "Aa", "Ī": "Ii", "Ē": "Ei"}))
    out = [(q, q), (fixed, q)]
    for v in (q, fixed):
        parts = [x.strip() for x in re.split(r"\s*:\s*", v) if len(x.strip()) >= 4]
        if len(parts) > 1:
            out += [(x, q) for x in parts]
    words = q.split()  # „Reincarnation in the Game World Dankatsu“ findet AniList nicht, „Dankatsu“ schon
    if len(words) >= 3:
        out += [(words[-1], q), (" ".join(words[:-1]), q)]
    return out


async def anilist_lookup(session: aiohttp.ClientSession, guess: dict) -> dict | None:
    """Sucht einen Anime bei AniList und liefert ihn mit allen Titel-Varianten."""
    alts = guess.get("alt_titles") if isinstance(guess.get("alt_titles"), list) else []
    mains = [q.strip() for q in (guess.get("original_title"), guess.get("title")) if isinstance(q, str) and q.strip()]
    others = [q.strip() for q in alts if isinstance(q, str) and q.strip()]
    # Erst alle Varianten der Haupttitel, dann die Alternativen (Hashtags wie „Monster Strike“ zuletzt)
    pairs = [p for q in mains for p in _anilist_variants(q)] + [p for q in others for p in _anilist_variants(q)]
    for search, query in list(dict.fromkeys(pairs))[:14]:
        async with session.post(ANILIST, json={"query": ANILIST_QUERY, "variables": {"q": search}},
                                headers={"Accept": "application/json"},
                                timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status == 429:
                log.info("AniList: zu viele Anfragen, übersprungen")
                return None
            data = await r.json(content_type=None)
        results = (((data.get("data") or {}).get("Page") or {}).get("media")) or []
        best, best_score = None, 0
        for a in results:
            t = a.get("title") or {}
            if any(title_matches(query, {"title": n}) for n in (t.get("english"), t.get("romaji"), t.get("native")) if n):
                score = 3
            elif len(query) >= 6 and any(title_matches(query, {"title": n}) for n in a.get("synonyms") or []):
                score = 1  # Abkürzungen/Fan-Namen nur bei längeren Suchen, sonst Zufallstreffer
            else:
                continue
            if a.get("format") in ("TV", "TV_SHORT", "MOVIE", "ONA", "OVA"):
                score += 1  # keine Werbespots, Musikvideos, Specials
            if guess.get("type") in ("movie", "tv") and (a.get("format") == "MOVIE") == (guess["type"] == "movie"):
                score += 1
            if score > best_score:
                best, best_score = a, score
        if best:
            return best
    return None


def anilist_media(a: dict) -> dict:
    """Film-Eintrag nur aus AniList-Daten (wenn TMDB den Anime nicht kennt)."""
    t = a.get("title") or {}
    desc = re.sub(r"<[^>]+>|\(Source:[^)]*\)", "", a.get("description") or "").strip()
    year = (a.get("startDate") or {}).get("year") or a.get("seasonYear")
    cover = a.get("coverImage") or {}
    nxt = (a.get("nextAiringEpisode") or {}).get("episode") or 0
    eps = a.get("episodes") or (nxt - 1 if nxt > 1 else 0)
    return {
        "tmdb_id": None, "anilist_id": a.get("id"), "source": "anilist",
        "type": "movie" if a.get("format") == "MOVIE" else "tv",
        "title": t.get("english") or t.get("romaji") or "",
        "original_title": t.get("romaji") or "",
        "year": year, "overview": desc[:1200],
        "poster": cover.get("extraLarge") or cover.get("large") or "",
        "rating": round((a.get("averageScore") or 0) / 10, 1),
        "anime": True, "genres": (a.get("genres") or [])[:3],
        "seasons": None, "runtime": None,
        # AniList kennt keine Staffeln – die Folgen zählen wir als eine Staffel.
        # Läuft der Anime noch, ist die Gesamtzahl oft offen: dann die schon erschienenen Folgen
        "season_list": [{"n": 1, "name": "Folgen", "episodes": eps}] if eps and a.get("format") != "MOVIE" else [],
        "flatrate": [], "free": [], "rent": [], "buy": [],
        "watch_link": a.get("siteUrl") or "",
    }


def with_anilist(guess: dict, a: dict) -> dict:
    """Claudes Vermutung um die AniList-Titel ergänzen, damit TMDB den Anime sicher findet."""
    g = dict(guess)
    t = a.get("title") or {}
    names = [n for n in (t.get("english"), t.get("romaji"), t.get("native"), *(a.get("synonyms") or [])) if n]
    # Hashtag-Titel wie „Monster Strike (Anime)“ führen TMDB sonst zu einem ganz anderen Anime
    alts = [x for x in (g.get("alt_titles") or []) if isinstance(x, str)
            and any(title_matches(x, {"title": n}) for n in names)]
    g["anilist_confirmed"] = True
    for n in (t.get("english"), t.get("romaji"), *(a.get("synonyms") or [])[:4]):
        if n and n not in alts and n != g.get("title"):
            alts.append(n)
    g["alt_titles"] = alts
    g["original_title"] = g.get("original_title") or t.get("romaji") or ""
    g["is_anime"] = True
    if a.get("format") == "MOVIE":
        g["type"] = "movie"
    elif a.get("format") in ("TV", "TV_SHORT", "ONA", "OVA"):
        g["type"] = "tv"
    return g


async def tmdb_search(session: aiohttp.ClientSession, query: str, key: str) -> list[dict]:
    """Suche nach Filmen, Serien und Anime für die Filme-Seite."""
    headers, auth = _tmdb_req(key)
    async with session.get(f"{TMDB}/search/multi", headers=headers,
                           params={**auth, "query": query, "language": "de-DE", "include_adult": "false"},
                           timeout=aiohttp.ClientTimeout(total=20)) as r:
        if r.status == 401:
            raise RuntimeError("TMDB-Schlüssel ungültig")
        data = await r.json()
    out = []
    for x in data.get("results") or []:
        kind = x.get("media_type")
        if kind not in ("movie", "tv"):
            continue
        date = x.get("release_date") or x.get("first_air_date") or ""
        out.append({
            "key": f"tmdb-{kind}-{x['id']}", "type": kind,
            "title": x.get("title") or x.get("name") or "",
            "year": int(date[:4]) if date[:4].isdigit() else None,
            "poster": TMDB_IMG + "w342" + x["poster_path"] if x.get("poster_path") else "",
            "anime": x.get("original_language") == "ja" and 16 in (x.get("genre_ids") or []),
            "rating": round(x.get("vote_average") or 0, 1),
            "popularity": x.get("popularity") or 0,
        })
    return out


async def tmdb_season(session: aiohttp.ClientSession, tmdb_id, n: int, key: str) -> list[dict]:
    headers, auth = _tmdb_req(key)
    async with session.get(f"{TMDB}/tv/{tmdb_id}/season/{n}", headers=headers,
                           params={**auth, "language": "de-DE"}, timeout=aiohttp.ClientTimeout(total=20)) as r:
        data = await r.json()
    return [{"n": e.get("episode_number"), "name": e.get("name") or "", "date": e.get("air_date") or "",
             "runtime": e.get("runtime")} for e in data.get("episodes") or []]


ANILIST_ID_QUERY = ANILIST_QUERY.replace("($q: String) { Page(perPage: 6) { media(search: $q, type: ANIME)",
                                         "($id: Int) { Page(perPage: 1) { media(id: $id, type: ANIME)")


async def anilist_by_id(session: aiohttp.ClientSession, anilist_id: int) -> dict | None:
    async with session.post(ANILIST, json={"query": ANILIST_ID_QUERY, "variables": {"id": int(anilist_id)}},
                            timeout=aiohttp.ClientTimeout(total=15)) as r:
        data = await r.json(content_type=None)
    res = (((data.get("data") or {}).get("Page") or {}).get("media")) or []
    return res[0] if res else None


async def anilist_search(session: aiohttp.ClientSession, query: str) -> list[dict]:
    async with session.post(ANILIST, json={"query": ANILIST_QUERY, "variables": {"q": query}},
                            timeout=aiohttp.ClientTimeout(total=15)) as r:
        data = await r.json(content_type=None)
    out = []
    for a in (((data.get("data") or {}).get("Page") or {}).get("media")) or []:
        m = anilist_media(a)
        out.append({"key": f"anilist-{a['id']}", "type": m["type"], "title": m["title"], "year": m["year"],
                    "poster": m["poster"], "anime": True, "rating": m["rating"], "popularity": 0})
    return out


def media_key(m: dict | None) -> str:
    """Eindeutiger Schlüssel für Merkliste/Gesehen."""
    if not m:
        return ""
    if m.get("tmdb_id"):
        return f"tmdb-{m.get('type') or 'movie'}-{m['tmdb_id']}"
    if m.get("anilist_id"):
        return f"anilist-{m['anilist_id']}"
    return ""


async def find_media(session: aiohttp.ClientSession, guess: dict, options: dict) -> dict | None:
    """Anime erst bei AniList (alle Titel-Varianten), dann TMDB; kennt TMDB ihn nicht, zählt AniList."""
    al = None
    if guess.get("is_anime"):
        try:
            al = await anilist_lookup(session, guess)
        except Exception as e:  # noqa: BLE001
            log.warning("AniList nicht erreichbar: %s", e)
        if al:
            guess = with_anilist(guess, al)
    key = (options.get("tmdb_api_key") or "").strip()
    media = await tmdb_lookup(session, guess, key, options.get("tmdb_region") or "DE") if key else None
    if not media and al:
        media = anilist_media(al)
    return media


def _tmdb_req(key: str) -> tuple[dict, dict]:
    if key.startswith("eyJ"):  # v4-Lesetoken
        return {"Authorization": f"Bearer {key}"}, {}
    return {}, {"api_key": key}


def _norm_title(t: str) -> str:
    t = re.sub(r"\(\d{4}\)", " ", (t or "").lower())
    t = t.replace("&", " and ").replace("ß", "ss")
    return re.sub(r"[^a-z0-9äöü]+", " ", t).strip()


def title_matches(query: str, result: dict) -> bool:
    """Passt der TMDB-Treffer vom Titel her zur Suche? Verhindert Zufallstreffer wie „Täter unbekannt“."""
    q = _norm_title(query)
    if not q or is_placeholder(query):
        return False
    for name in (result.get("title"), result.get("name"), result.get("original_title"), result.get("original_name")):
        # Haupttitel vor „:“ zählt auch („Demon Slayer“ = „Demon Slayer: Kimetsu no Yaiba“)
        main = _norm_title(re.split(r"\s*[:–]\s*|\s+-\s+", name or "")[0])
        if main and (main == q or main.replace(" ", "") == q.replace(" ", "")):  # „Dan-Katsu“ = „Dankatsu“
            return True
        n = _norm_title(name or "")
        if not n:
            continue
        if q == n or difflib.SequenceMatcher(None, q, n).ratio() >= 0.75:
            return True
        short, long_ = sorted((q.replace(" ", ""), n.replace(" ", "")), key=len)
        if len(short) >= 4 and short in long_ and len(short) / len(long_) >= 0.5:
            return True
    return False


async def tmdb_lookup(session: aiohttp.ClientSession, guess: dict, key: str, region: str) -> dict | None:
    headers, auth = _tmdb_req(key)

    async def get(path: str, **params) -> dict:
        async with session.get(f"{TMDB}{path}", headers=headers, params={**auth, **params},
                               timeout=aiohttp.ClientTimeout(total=20)) as r:
            if r.status == 401:
                raise RuntimeError("TMDB-Schlüssel ungültig")
            return await r.json()

    kind = guess.get("type") if guess.get("type") in ("movie", "tv") else None
    year = guess.get("year")
    hit = None
    anime = bool(guess.get("is_anime"))
    alts = guess.get("alt_titles") if isinstance(guess.get("alt_titles"), list) else []
    queries = [guess.get("original_title"), guess.get("title"), *alts]
    if anime:  # TMDB kennt Anime meist unter dem englischen Titel
        queries = [guess.get("title"), *alts, guess.get("original_title")]
    for query in dict.fromkeys(q.strip() for q in queries if isinstance(q, str) and q.strip()):
        if kind:
            params = {"query": query, "language": "de-DE"}
            if year:
                params["year" if kind == "movie" else "first_air_date_year"] = str(year)
            results = (await get(f"/search/{kind}", **params)).get("results") or []
            if not results and year:
                params.pop("year", None)
                params.pop("first_air_date_year", None)
                results = (await get(f"/search/{kind}", **params)).get("results") or []
            results = [r | {"media_type": kind} for r in results]
        else:
            results = [r for r in (await get("/search/multi", query=query, language="de-DE")).get("results") or []
                       if r.get("media_type") in ("movie", "tv")]
        # Nur Treffer nehmen, deren Titel wirklich zur Suche passt – sonst lieber „nicht gefunden“
        matching = [r for r in results if title_matches(query, r)]
        if not matching:  # TMDB findet auch über Alternativtitel („Money Heist“) und Übersetzungen
            for r in results[:3]:  # („Between Steps“ heißt auf Deutsch nur „연애박사“) – die prüfen
                alt = await get(f"/{r['media_type']}/{r['id']}/alternative_titles")
                names = [a.get("title") for a in (alt.get("titles") or alt.get("results") or [])]
                if not any(title_matches(query, {"title": n}) for n in names if n):
                    tr = await get(f"/{r['media_type']}/{r['id']}/translations")
                    names = [(t.get("data") or {}).get("title") or (t.get("data") or {}).get("name")
                             for t in tr.get("translations") or []]
                if any(title_matches(query, {"title": n}) for n in names if n):
                    matching = [r]
                    break
        if anime:  # nur Animation (japanische bevorzugt), nie gleichnamige Realfilme wie den indischen „COLORS“
            jp = [r for r in results if r.get("original_language") == "ja" and 16 in (r.get("genre_ids") or [])]
            animated = [r for r in matching if 16 in (r.get("genre_ids") or [])]
            matching = [r for r in animated if r in jp] or animated or ([] if guess.get("anilist_confirmed") else jp[:1])
        if matching:
            hit = matching[0]
            break
    if not hit:
        return None
    return await tmdb_details(session, hit["media_type"], hit["id"], key, region, anime=anime, guess=guess)


def _readable_title(tmdb_title: str | None, fallback: str | None) -> str:
    """Hat TMDB keinen deutschen/englischen Namen, kommt sonst „ゲーム世界転生…“ – dann lieber Claudes Titel."""
    t = tmdb_title or ""
    if fallback and t and sum(ch.isascii() or ch in "äöüÄÖÜß" for ch in t) < len(t) / 2:
        return fallback
    return t or fallback or ""


async def tmdb_details(session: aiohttp.ClientSession, kind: str, tmdb_id, key: str, region: str = "DE",
                       anime: bool = False, guess: dict | None = None) -> dict:
    """Alle Infos zu einem TMDB-Titel (Cover, Inhalt, Anbieter)."""
    guess = guess or {}
    headers, auth = _tmdb_req(key)

    async def get(path: str, **params) -> dict:
        async with session.get(f"{TMDB}{path}", headers=headers, params={**auth, **params},
                               timeout=aiohttp.ClientTimeout(total=20)) as r:
            if r.status == 401:
                raise RuntimeError("TMDB-Schlüssel ungültig")
            return await r.json()

    d = await get(f"/{kind}/{tmdb_id}", language="de-DE", append_to_response="watch/providers")
    prov = ((d.get("watch/providers") or {}).get("results") or {}).get(region.upper()) or {}

    def providers(key_: str) -> list[dict]:
        return [{"name": p["provider_name"], "logo": TMDB_IMG + "w92" + p["logo_path"] if p.get("logo_path") else ""}
                for p in sorted(prov.get(key_) or [], key=lambda p: p.get("display_priority", 99))]

    date = d.get("release_date") or d.get("first_air_date") or ""
    return {
        "tmdb_id": d["id"],
        "type": kind,
        "title": _readable_title(d.get("title") or d.get("name"), guess.get("title")),
        "original_title": d.get("original_title") or d.get("original_name") or "",
        "year": int(date[:4]) if date[:4].isdigit() else guess.get("year"),
        "overview": (d.get("overview") or "").strip(),
        "poster": TMDB_IMG + "w342" + d["poster_path"] if d.get("poster_path") else "",
        "rating": round(d.get("vote_average") or 0, 1),
        # Anime nur, wenn TMDB es auch als Animation führt (Claudes Vermutung allein reicht nicht)
        "anime": any(g.get("id") == 16 for g in d.get("genres") or [])
                 and (anime or d.get("original_language") == "ja"),
        "genres": [g["name"] for g in d.get("genres") or []][:3],
        "seasons": d.get("number_of_seasons"),
        "season_list": [{"n": x.get("season_number"), "name": x.get("name") or "", "episodes": x.get("episode_count") or 0}
                        for x in d.get("seasons") or [] if (x.get("season_number") or 0) > 0],
        "runtime": d.get("runtime"),
        "flatrate": providers("flatrate"),
        "free": providers("free") + providers("ads"),
        "rent": providers("rent"),
        "buy": providers("buy"),
        "watch_link": prov.get("link") or f"https://www.themoviedb.org/{kind}/{d['id']}",
    }


# ---------- JustWatch: direkte Links zu den Anbietern + echte Logos ----------
JW_API = "https://apis.justwatch.com/graphql"
JW_IMG = "https://images.justwatch.com"
JW_QUERY = """query S($country: Country!, $language: Language!, $first: Int!, $filter: TitleFilter) {
 popularTitles(country: $country, first: $first, filter: $filter) { edges { node { objectType
   content(country: $country, language: $language) { title externalIds { tmdbId } }
   offers(country: $country, platform: WEB) { monetizationType standardWebURL
     package { clearName technicalName icon } } } } } }"""
# Läden für DVDs/Bücher sind kein Streaming
_PHYSICAL_RE = re.compile(r"dvd|blu-?ray|buecher|bücher|thalia|jpc|hugendubel|zoxs|weltbild|media ?markt|saturn", re.I)
JW_TYPES = {"FLATRATE": "flatrate", "FREE": "free", "ADS": "free", "RENT": "rent", "BUY": "buy"}
# Kanäle und Werbe-Tarife zählen zum Hauptanbieter (Netflix mit Werbung = Netflix)
_CHANNEL_RE = re.compile(r"\s+(amazon channel|apple tv channel|apple tv plus amazon channel|"
                         r"(standard |basic )?with ads|mit werbung)$", re.I)


def provider_base(name: str) -> str:
    base = name.strip()
    for _ in range(3):
        new = _CHANNEL_RE.sub("", base).strip()
        if new == base:
            break
        base = new
    return base or name


def provider_key(name: str) -> str:
    key = re.sub(r"[^a-z0-9]", "", provider_base(name).lower().replace("+", "plus"))
    if key.startswith("wow"):  # WOW Fiction, WOW Serien, … sind alles WOW
        return "wow"
    return {"rtlplusmax": "rtlplus", "rtlpluspremium": "rtlplus"}.get(key, key)


async def jw_offers(session: aiohttp.ClientSession, media: dict, region: str = "DE") -> dict | None:
    """Sucht den Titel bei JustWatch (über die TMDB-ID) und liefert Angebote mit Direktlink."""
    tmdb_id, want = str(media.get("tmdb_id") or ""), ("SHOW" if media.get("type") == "tv" else "MOVIE")
    for query in dict.fromkeys(q for q in (media.get("title"), media.get("original_title")) if q):
        body = {"query": JW_QUERY, "variables": {"country": region.upper(), "language": "de", "first": 8,
                                                  "filter": {"searchQuery": query}}}
        async with session.post(JW_API, json=body, headers={"User-Agent": "Mozilla/5.0"},
                                timeout=aiohttp.ClientTimeout(total=20)) as r:
            data = await r.json(content_type=None)
        nodes = [e["node"] for e in ((data.get("data") or {}).get("popularTitles") or {}).get("edges") or []]
        if tmdb_id:
            node = next((n for n in nodes if n.get("objectType") == want
                         and str(((n.get("content") or {}).get("externalIds") or {}).get("tmdbId")) == tmdb_id), None)
        else:  # nur von AniList bekannt: über den Titel zuordnen
            node = next((n for n in nodes if n.get("objectType") == want
                         and title_matches(query, {"title": (n.get("content") or {}).get("title")})), None)
        if not node:
            continue
        out: dict[str, list] = {"flatrate": [], "free": [], "rent": [], "buy": []}
        for o in node.get("offers") or []:
            kind = JW_TYPES.get(o.get("monetizationType"))
            pkg = o.get("package") or {}
            if not kind or not pkg.get("clearName"):
                continue
            name = pkg["clearName"]
            if _PHYSICAL_RE.search(name):
                continue
            base = provider_base(name)
            channel = base != name
            lst = out[kind]
            old = next((x for x in lst if x["key"] == provider_key(name)), None)
            if old and (channel or not old["channel"]):
                continue  # Hauptanbieter schon drin
            entry = {"key": provider_key(name), "name": base, "channel": channel, "url": o.get("standardWebURL") or "",
                     "logo": JW_IMG + pkg["icon"].replace("{profile}", "s100").replace("{format}", "webp")
                     if pkg.get("icon") else ""}
            if old:
                lst[lst.index(old)] = entry
            else:
                lst.append(entry)
        return out
    return None


async def refresh_offers(session: aiohttp.ClientSession, item: dict, region: str = "DE") -> None:
    m = item.get("media")
    if not m:
        return
    try:
        offers = await jw_offers(session, m, region)
    except Exception as e:  # noqa: BLE001
        log.warning("JustWatch nicht erreichbar für %s: %s", m.get("title"), e)
        offers = None
    if offers is not None:
        m["offers"] = offers
    m["offers_time"] = time.time()


async def analyze(session: aiohttp.ClientSession, item: dict, options: dict, save) -> None:
    """Komplette Erkennung für ein Item; schreibt Status/Ergebnis direkt ins Item."""
    t0 = time.monotonic()
    timings: dict[str, float] = {}
    mark = [t0]

    def lap(name: str) -> None:
        now = time.monotonic()
        timings[name] = round(timings.get(name, 0) + now - mark[0], 1)
        mark[0] = now

    def step(status: str, text: str = "") -> None:
        item["analysis_status"] = status
        item["analysis_step"] = text
        if status != "läuft" and timings:
            timings["total"] = round(time.monotonic() - t0, 1)
            item["analysis_timings"] = dict(timings)
            item["analysis_done"] = time.time()
        save()

    if not claude_logged_in():
        step("kein_login")
        return
    model = options.get("claude_model") or "haiku"
    video_task: asyncio.Task | None = None
    try:
        # Video + Standbilder laden nebenher, Claude liest solange schon Text
        step("läuft", "Untertitel werden geladen …")
        video_t0 = time.monotonic()
        video_task = asyncio.create_task(extract_frames(item))
        subs = await fetch_subtitles(item)
        item["subtitles"] = bool(subs)
        lap("untertitel")
        item["analysis_time"] = time.time()
        step("läuft", "Claude liest Kommentare und Untertitel …")
        textdir = Path(f"/tmp/findthat_txt_{item['id']}")
        textdir.mkdir(parents=True, exist_ok=True)
        try:
            guess = await ask_claude(item, textdir, model, subs, with_images=False)
        except PermissionError:
            raise
        except Exception as e:  # noqa: BLE001 – dann eben direkt mit Bildern
            log.info("Text-Runde fehlgeschlagen (%s), nehme Bilder", e)
            guess = {}
        finally:
            shutil.rmtree(textdir, ignore_errors=True)
        lap("claude")
        if text_is_enough(guess):
            guess["mode"] = "text"
            # Bilder für die Detailseite trotzdem fertig machen, ohne auf sie zu warten
            def frames_done(t: asyncio.Task) -> None:
                if not t.cancelled() and not t.exception():
                    item["frames"] = len(t.result())
                    save()
            video_task.add_done_callback(frames_done)
        else:
            if not video_task.done():
                step("läuft", "Claude wartet auf die Bilder aus dem Video …")
            try:
                frames = await video_task
            except Exception as e:  # noqa: BLE001
                if not (guess.get("is_media") and guess.get("title")):
                    raise
                log.warning("Video fehlgeschlagen (%s), nehme die Text-Antwort", e)
                frames = []
            timings["video"] = round(time.monotonic() - video_t0, 1)
            mark[0] = time.monotonic()
            item["frames"] = len(frames)
            if frames:
                cands = await candidate_info(session, guess, (options.get("tmdb_api_key") or "").strip())
                step("läuft", "Claude schaut sich die Bilder an …")
                guess = await ask_claude(item, FRAMES_DIR / item["id"], model, subs, first=guess, cands=cands)
                lap("claude_bilder")
                guess["mode"] = "bilder"
            else:
                guess["mode"] = "text"
        key = (options.get("tmdb_api_key") or "").strip()
        item["media"] = None
        if guess.get("is_media") and guess.get("title"):
            step("läuft", "Suche bei AniList und TMDB …" if guess.get("is_anime") else "Suche bei TMDB …")
            item["media"] = await find_media(session, guess, options)
            lap("datenbank")
        if wants_research(guess, item["media"], options):
            step("läuft", "Claude recherchiert: Bildersuche, weitere Bilder, Google Lens, Websuche …")
            better = await research(session, item, guess, options.get("claude_research_model") or "sonnet",
                                    subs, options, video_task, bool(item["media"]))
            lap("claude_recherche")
            if better:
                media = None
                if better.get("is_media") and better.get("title"):
                    step("läuft", "Suche bei AniList und TMDB …" if better.get("is_anime") else "Suche bei TMDB …")
                    media = await find_media(session, better, options)
                    lap("datenbank")
                # Neue Antwort nur, wenn sie etwas findet oder vorher gar nichts gefunden war
                if media or (not item["media"] and better.get("title")):
                    guess, item["media"] = better, media
                else:
                    guess.setdefault("research", better.get("reason"))
        item["analysis"] = guess
        if not guess.get("is_media") or not guess.get("title"):
            # Film/Anime, aber kein Titel: „nicht gefunden“ statt „kein Film“
            step("nicht_gefunden" if guess.get("is_media") else "kein_film")
            return
        if not item["media"] and not key:
            step("ok", "Ohne TMDB-Schlüssel kein Cover und keine Streaming-Infos")
            return
        if item["media"]:
            step("läuft", "Suche, wo es läuft …")
            await refresh_offers(session, item, options.get("tmdb_region") or "DE")
            lap("justwatch")
        step("ok" if item["media"] else "nicht_gefunden")
        log.info("Erkannt: %s -> %s", item["url"], guess.get("title"))
    except PermissionError as e:
        if video_task and not video_task.done():
            video_task.cancel()
        log.warning("Claude nicht angemeldet: %s", e)
        item["analysis_login"] = login_stamp()
        step("kein_login")
    except Exception as e:  # noqa: BLE001
        if video_task and not video_task.done():
            video_task.cancel()
        lap("abbruch")
        log.warning("Erkennung fehlgeschlagen für %s: %s", item["url"], e)
        step("fehler", str(e)[:300])
    finally:
        if video_task is None or video_task.done():
            drop_video(item["id"])
        else:  # Video lädt noch (Text reichte): danach wegräumen
            video_task.add_done_callback(lambda _t: drop_video(item["id"]))
