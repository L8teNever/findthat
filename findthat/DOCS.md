# FindThat

Teile TikToks, Reels, YouTube-Videos oder beliebige Links an die **Home Assistant** App. FindThat sammelt sie auf einer eigenen Seite in der Seitenleiste.

## So geht's

1. Add-on installieren und starten. „In Seitenleiste anzeigen“ schaltet sich beim Start selbst ein.
2. Am Handy in TikTok (oder einer anderen App) auf **Teilen** tippen und **Home Assistant** wählen.
3. Die Home Assistant App öffnet sich direkt auf der FindThat-Seite, der Link steht ganz oben.

Beim ersten Mal fragt Android nach der Berechtigung **„Über anderen Apps einblenden“** für Home Assistant. Die einmal erlauben, sonst kann sich die App nicht selbst öffnen. Auf dem iPhone geht das automatische Öffnen nicht.

Eine Automation brauchst du nicht. Das Add-on hört selbst auf das Event `mobile_app.share`.

## Optionen

| Option | Beschreibung |
| --- | --- |
| `open_app` | Standard an. Öffnet nach dem Teilen die App auf dem Handy, von dem geteilt wurde (nur Android). Nur dieses Handy zeigt dann das Fenster „Wird erkannt“. Mehrere geteilte Videos werden nacheinander erkannt (Warteschlange). |
| `notify_service` | Optional. Benachrichtigung nach dem Speichern, z. B. `notify.mobile_app_pixel_8`. |
| `tmdb_api_key` | Schlüssel von themoviedb.org (Einstellungen → API). API-Key (v3) oder Lese-Token (v4) gehen beide. Ohne ihn gibt es nur den Namen, kein Cover und keine Streaming-Infos (Anime kommen dann trotzdem von AniList). Anime werden immer zusätzlich bei AniList gesucht, dafür braucht es keinen Schlüssel. |
| `tmdb_region` | Land für die Streaming-Anbieter, Standard `DE`. |
| `claude_model` | Modell für die Erkennung, Standard `haiku`. |
| `claude_research` | Findet Claude nichts sicher, sucht es Standbilder rückwärts im Netz (Yandex-Bildersuche), holt sich weitere Standbilder, liest Text darin mit Google Lens und sucht im Internet. Standard an. |
| `claude_research_model` | Modell für die Recherche-Runde, Standard `sonnet` (gründlicher als `haiku`). |
| `streaming_services` | Deine Streamingdienste. Diese Anbieter werden in FindThat grün markiert und stehen oben. |
| `cleanup_days` | Nach so vielen Tagen werden Standbilder, Kommentare und Vorschaubild eines Eintrags gelöscht (Standard 30, `0` = nie). Titel und erkannter Film bleiben. Videos werden nie dauerhaft gespeichert. |

## Film-Erkennung mit Claude

1. Solange Claude nicht angemeldet ist, zeigt FindThat oben einen Hinweis mit „Terminal“. Darauf tippen.
2. `claude` eingeben, „Claude account with subscription“ wählen.
3. Den angezeigten Link öffnen, anmelden, den Code ins Terminal einfügen. Danach `/exit`.

Ob Claude angemeldet ist, wie viel gespeichert ist und wie schnell erkannt wird, steht beim Start im Protokoll (Einstellungen → Apps → FindThat → Protokoll).

Der Login liegt in `/data` und bleibt bei Neustarts und Updates erhalten. Die Erkennung läuft über dein Claude-Abo, nicht über API-Kosten.
Nach jedem geteilten Video holt FindThat zuerst die Untertitel (eigene oder automatische von TikTok, ca. 2 s). Claude bekommt dann nur Beschreibung, Kommentare und Untertitel. Ist der Titel damit eindeutig, ist die Erkennung fertig. Ist Claude unsicher, bekommt es eine Collage aus 6 Standbildern dazu. Das Video lädt dafür schon von Anfang an nebenher. Hängt Claude länger als 90 s, wird einmal neu gestartet.
Ältere Einträge werden nach dem Login automatisch nachgeholt.

## Auf der Seite

- Suchen und filtern, wer geteilt hat
- Tipp auf eine Kachel: Detailansicht mit Film/Serie und wo es läuft
- Link von Hand einfügen
- Vorschaubilder werden lokal gespeichert, weil TikTok-Bildlinks nach ein paar Stunden ablaufen

Alles liegt in `/data` des Add-ons und ist damit in den Home-Assistant-Backups enthalten.

## Filme in der Seitenleiste

Das Add-on legt beim Start ein Dashboard „Filme“ an (Seitenleiste, Symbol Filmrolle mit Stern). Dort suchst du oben nach Filmen, Serien und Anime und siehst, wo sie laufen. Jede Person hat ihre eigene Merkliste und „Gesehen“-Liste, bei Serien auch einzelne Folgen. Was die anderen gesehen haben oder sehen wollen, steht bei jedem Titel dabei.

Taucht der Eintrag nicht auf, die App bzw. den Browser einmal neu laden. Die Seite läuft über Ingress und funktioniert deshalb nur für Administratoren.

## Wer hat geteilt?

FindThat merkt sich, welcher Home-Assistant-Benutzer einen Link geteilt hat (über die Personen in HA). Über das Filter-Symbol oben rechts zeigst du alle, nur deine oder nur die Links einer bestimmten Person. Die Auswahl bleibt im Browser gespeichert.
