"""Werkzeuge für Claudes Recherche-Runde (Aufruf: python3 /app/ft_tools.py <befehl> …).

  info                    Länge des Videos und vorhandene Bilder
  frame <sek> [<sek> …]   Standbild(er) an diesen Sekunden ziehen (höchstens 6 pro Aufruf)
  lens <bild>             Google Lens: Text im Bild erkennen (OCR) und ins Deutsche übersetzen

Das Video liegt in $FINDTHAT_VIDEO, die Bilder landen im aktuellen Ordner.
"""
import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

VIDEO = os.environ.get("FINDTHAT_VIDEO", "")
MAX_FRAMES = 40  # pro Erkennung, damit Claude sich nicht verzettelt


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
    if not text:
        print("Google Lens findet keinen Text im Bild.")
        return 0
    print(f"Text im Bild (Sprache {r.get('detected_language') or '?'}):\n{text[:2000]}")
    tr = (r.get("translated_text") or "").strip()
    if tr and tr != text:
        print(f"\nAuf Deutsch:\n{tr[:2000]}")
    return 0


def main() -> int:
    cmds = {"info": cmd_info, "frame": cmd_frame, "lens": cmd_lens}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        print(__doc__)
        return 1
    return cmds[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
