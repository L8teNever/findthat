# FindThat

Teile TikToks, Reels, YouTube-Videos oder beliebige Links an die **Home Assistant** App. FindThat sammelt sie auf einer eigenen Seite in der Seitenleiste.

## So geht's

1. Add-on installieren und starten, „In Seitenleiste anzeigen“ ist automatisch an.
2. Am Handy in TikTok (oder einer anderen App) auf **Teilen** tippen und **Home Assistant** wählen.
3. Der Link erscheint auf der FindThat-Seite, mit Titel, Autor und Vorschaubild.

Eine Automation brauchst du nicht. Das Add-on hört selbst auf das Event `mobile_app.share`.

## Optionen

| Option | Beschreibung |
| --- | --- |
| `notify_service` | Optional. Benachrichtigung nach dem Speichern, z. B. `notify.mobile_app_pixel_8`. |

## Auf der Seite

- Suchen, nach Plattform filtern, offen/erledigt
- Notiz pro Eintrag
- Link von Hand einfügen
- Vorschaubilder werden lokal gespeichert, weil TikTok-Bildlinks nach ein paar Stunden ablaufen

Alles liegt in `/data` des Add-ons und ist damit in den Home-Assistant-Backups enthalten.
