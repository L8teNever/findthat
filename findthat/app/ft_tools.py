"""Werkzeuge für Claudes Recherche-Runde (Aufruf: python3 /app/ft_tools.py <befehl> …).

  info                    Länge des Videos und vorhandene Bilder
  frame <sek> [<sek> …]   Standbild(er) an diesen Sekunden ziehen (höchstens 6 pro Aufruf)
  lens <bild>             Google Lens: Text im Bild erkennen (OCR) und ins Deutsche übersetzen
  bild <bild> [<bild> …]  Rückwärts-Bildersuche (Yandex): Webseiten, auf denen dieses Bild vorkommt

Das Video liegt in $FINDTHAT_VIDEO, die Bilder landen im aktuellen Ordner.
"""
import asyncio
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

VIDEO = os.environ.get("FINDTHAT_VIDEO", "")
MAX_FRAMES = 40  # pro Erkennung, damit Claude sich nicht verzettelt
MAX_IMAGE_SEARCHES = 16
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
LOG = Path("ft_log.txt")  # liegt im Arbeitsordner, analyze.py schreibt es ins Add-on-Log


def note(line: str) -> None:
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line.replace("\n", " ")[:300] + "\n")
    except OSError:
        pass


def duration() -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", VIDEO],
                             capture_output=True, text=True, timeout=30).stdout
        return float(out.strip() or 0)
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0


def cmd_info(_: list[str]) -> int:
    if not VIDEO or not Path(VIDEO).exists():
        print("Kein Video vorhanden – nur die Bilder im Ordner.")
    else:
        print(f"Video: {duration():.1f} Sekunden lang")
    imgs = sorted(p.name for p in Path(".").glob("*.jpg"))
    print("Bilder im Ordner:", ", ".join(imgs) or "keine")
    return 0


def cmd_frame(args: list[str]) -> int:
    if not VIDEO or not Path(VIDEO).exists():
        print("Kein Video vorhanden, es gehen nur die Bilder im Ordner.")
        return 1
    if len(list(Path(".").glob("t*.jpg"))) >= MAX_FRAMES:
        print(f"Schon {MAX_FRAMES} Bilder gezogen – arbeite mit denen weiter.")
        return 1
    total = duration()
    times = []
    for a in args[:6]:
        try:
            times.append(max(0.0, float(a.replace(",", "."))))
        except ValueError:
            print(f"„{a}“ ist keine Sekundenzahl")
    if not times:
        print("Benutzung: frame <sekunde> [<sekunde> …]")
        return 1
    note(f"frame {' '.join(f'{t:g}' for t in times)}")
    for t in times:
        if total and t > total:
            print(f"{t:g} s liegt hinter dem Ende ({total:.1f} s)")
            continue
        name = f"t{t:g}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", VIDEO, "-frames:v", "1",
                        "-vf", "scale='min(720,iw)':-2", "-q:v", "3", name], capture_output=True, timeout=60)
        print(f"{name} (Sekunde {t:g})" if Path(name).exists() else f"Bild bei {t:g} s fehlgeschlagen")
    return 0


def cmd_lens(args: list[str]) -> int:
    if not args or not Path(args[0]).is_file():
        print("Benutzung: lens <bild.jpg> (Bild im aktuellen Ordner)")
        return 1
    try:
        from chrome_lens_py import LensAPI
    except ImportError:
        print("Google Lens ist nicht installiert.")
        return 1

    async def go() -> dict:
        async with LensAPI() as api:
            return await asyncio.wait_for(api.process_image(args[0], output_format="full_text",
                                                            target_translation_language="de"), 45)
    try:
        r = asyncio.run(go())
    except Exception as e:  # noqa: BLE001
        print(f"Google Lens fehlgeschlagen: {str(e)[:200]}")
        return 1
    text = re.sub(r"\n{3,}", "\n\n", (r.get("ocr_text") or "").strip())
    note(f"lens {args[0]}: {text[:80] or 'kein Text'}")
    if not text:
        print("Google Lens findet keinen Text im Bild.")
        return 0
    print(f"Text im Bild (Sprache {r.get('detected_language') or '?'}):\n{text[:2000]}")
    tr = (r.get("translated_text") or "").strip()
    if tr and tr != text:
        print(f"\nAuf Deutsch:\n{tr[:2000]}")
    return 0


def _fetch(req: urllib.request.Request) -> str:
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "ignore")


def reverse_search(path: str, limit: int = 10) -> str:
    """Yandex-Bildersuche: Seiten mit diesem Bild (Titel | Domain | Beschreibung). Google Lens zeigt die
    Bildtreffer nur in einer JavaScript-Seite mit Captcha, Yandex liefert sie als HTML."""
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"upfile\"; filename=\"bild.jpg\"\r\n"
            f"Content-Type: image/jpeg\r\n\r\n").encode() + Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    q = urllib.parse.urlencode({"rpt": "imageview", "format": "json",
                                "request": json.dumps({"blocks": [{"block": "b-page_type_search-by-image__link"}]})})
    raw = _fetch(urllib.request.Request(f"https://yandex.com/images/search?{q}", data=body, method="POST", headers={
        "User-Agent": UA, "Content-Type": f"multipart/form-data; boundary={boundary}"}))
    try:
        cbir = json.loads(raw)["blocks"][0]["params"]["cbirId"]
    except (ValueError, KeyError, IndexError, TypeError):
        return "Bildersuche gesperrt (Captcha)" if "captcha" in raw.lower() else "Bildersuche: keine Antwort"
    q = urllib.parse.urlencode({"cbir_id": cbir, "rpt": "imageview", "cbir_page": "sites"})
    page = _fetch(urllib.request.Request(f"https://yandex.com/images/search?{q}",
                                         headers={"User-Agent": UA, "Accept-Language": "de,en;q=0.8"}))
    items = re.findall(r'<li class="CbirSites-Item">(.*?)</li>', page, re.S)
    if not items:
        return "Bildersuche gesperrt (Captcha)" if "captcha" in page.lower() else "Bildersuche: keine Seiten mit diesem Bild"

    def part(cls: str, li: str) -> str:
        m = re.search(cls + r'[^>]*>(?:<a[^>]*>)?(.*?)</(?:a|div)', li, re.S)
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))).strip()[:150] if m else ""

    lines = []
    for li in items[:limit]:
        url = re.search(r'href="(https?://[^"]+)"', li)
        dom = urllib.parse.urlparse(html.unescape(url.group(1))).netloc.removeprefix("www.") if url else ""
        title, desc = part("CbirSites-ItemTitle", li), part("CbirSites-ItemDescription", li)
        lines.append(f"- {title} [{dom}]" + (f" – {desc}" if desc and desc != title else ""))
    return "\n".join(lines)


def cmd_bild(args: list[str]) -> int:
    files = [a for a in args[:4] if Path(a).is_file()]
    if not files:
        print("Benutzung: bild <bild.jpg> [<bild.jpg> …] (Bilder im aktuellen Ordner, höchstens 4)")
        return 1
    done = sum(ln.startswith("bild ") for ln in LOG.read_text("utf-8").splitlines()) if LOG.exists() else 0
    if done >= MAX_IMAGE_SEARCHES:
        print(f"Schon {MAX_IMAGE_SEARCHES} Bildersuchen gemacht – arbeite mit den Treffern weiter.")
        return 1
    for f in files:
        t0 = time.monotonic()
        try:
            res = reverse_search(f)
        except Exception as e:  # noqa: BLE001
            res = f"Bildersuche fehlgeschlagen: {str(e)[:150]}"
        note(f"bild {f} ({time.monotonic() - t0:.0f} s): {res.splitlines()[0] if res else ''}")
        print(f"== Seiten mit {f}:\n{res}\n")
    return 0


def main() -> int:
    cmds = {"info": cmd_info, "frame": cmd_frame, "lens": cmd_lens, "bild": cmd_bild}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        print(__doc__)
        return 1
    return cmds[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
