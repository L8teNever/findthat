# Changelog

## 0.18.2

- FindThat und das Dashboard „Filme“ gehen jetzt auch für Nutzer ohne Admin-Rechte (Familie). Das Add-on-Panel hat `panel_admin: false`, die Filme-Karte holt ihre Ingress-Sitzung über `supervisor/ingress/session` statt über die Admin-API.

## 0.18.1

- Anime landen nicht mehr bei gleichnamigen Realfilmen: Sagt Claude „Anime“, zählen bei TMDB nur Treffer, die dort als Animation geführt werden (vorher wurde ein Anime-Edit mit #colors zum indischen Film „COLORS“). Kein passender Treffer → die Recherche-Runde übernimmt.
- Hinweis für Claude: Bei Edits/AMVs nennen Hashtags oft nur Song oder Künstler (#colors #sawanohiroyuki), nicht den Titel.

## 0.18.0

- **Bildersuche in der Recherche**: Standbilder werden rückwärts im Netz gesucht (wie Google Lens, technisch über Yandex, weil Google die Bildtreffer nur hinter Captcha zeigt). Vier Standbilder laufen automatisch durch, weitere kann Claude selbst schicken (`ft_tools.py bild`). Die Treffer nennen oft direkt den Filmtitel, auch auf Russisch oder Spanisch, oder Schauspieler.
- Recherche läuft jetzt mit **Sonnet** (Option `claude_research_model`), die ersten beiden Runden bleiben bei Haiku.
- Claude ist hartnäckiger: festes Programm vor „nicht gefunden“ (Bildersuche auswerten, mehr Standbilder, Lens, Schauspieler-Weg über Websuche, Untertitel-Zitate), bis zu ~35 Schritte und 8 Minuten.
- Im Add-on-Log steht nach jeder Recherche, welche Werkzeuge Claude benutzt hat.

## 0.17.0

- Dashboard „Filme“: Die drei Punkte und HAs eigene Knöpfe sind aus dem Kopf verschwunden, dort stehen nur noch Suchen und Filtern.
- Suchen klappt jetzt direkt im HA-Kopf als Suchfeld auf (mit Zurück-Pfeil und ✕ zum Leeren), wie in anderen HA-Ansichten.
- Detailansicht: Es gibt keinen zweiten Kopf mehr. Der HA-Kopf wird zur Detail-Leiste mit Zurück-Pfeil, Titel und den Knöpfen der Seite (Neu laden, Mehr Infos).
- Neuer Filter „Nicht in meinen Abos“: Titel, die nur bei Anbietern laufen, die du nicht als Abo markiert hast.

## 0.16.0

- **Claude recherchiert selbst**: Findet die Erkennung keinen sicheren Titel (oder TMDB/AniList kennen ihn nicht), startet eine dritte Runde. Claude entscheidet selbst, welche Werkzeuge es nutzt:
  - weitere Standbilder an Zeitpunkten, die es selbst wählt (`ft_tools.py frame`)
  - Google Lens (chrome-lens-py) liest Text in Bildern (Abspann, Logos, Titel-Einblendungen, auch Japanisch/Koreanisch) und übersetzt ihn
  - Websuche, z. B. nach Sätzen aus den Untertiteln, Figurennamen oder Hinweisen aus den Kommentaren
  Danach vergleicht es die Hinweise. Abschaltbar mit der Option `claude_research`. In der Shell darf Claude nur die FindThat-Werkzeuge aufrufen.

## 0.15.0

- Dashboard „Filme“: nur noch der Kopf von Home Assistant, die eigene zweite Kopfzeile ist weg. Oben rechts im HA-Kopf gibt es jetzt **Suchen** (blendet das Suchfeld ein) und **Filtern**.
- Filter nach Art (Filme/Serien/Anime), Genre, Streaming-Anbieter und „Meine Abos“. Aktive Filter stehen als Chips unter den Tabs, das Filter-Icon ist dann ausgefüllt. Der Filter bleibt gespeichert.

## 0.14.14

- Serien, die bei TMDB auf Deutsch nur unter dem Originalnamen stehen (z. B. „Between Steps“ = „연애박사“), werden jetzt gefunden: FindThat prüft neben Alternativtiteln auch die Übersetzungen.

## 0.14.13
- Claude sagt jetzt auch, was ein Clip wirklich ist: KI-generiert, YouTube-Projekt oder Fan-Projekt (z. B. wenn Kommentare „AI“ oder einen Kanal nennen). Statt „Kein Film“ steht dann z. B. „YouTube-Projekt: Kanalname“ mit Link zur YouTube-Suche. KI-Fake-Trailer zu echten Filmen bekommen einen Warnhinweis über dem Treffer.

## 0.14.12
- Kandidaten aus Kommentaren: Gleichnamige TMDB-Treffer kommen zuerst dazu („Robots“ 2023 stand erst auf Platz 4 hinter „Love, Death & Robots“).

## 0.14.11
- Nennt ein Kommentar einen Titel, den Claude nicht kennt (z. B. „Robots“), schlägt FindThat ihn vor der Bild-Runde bei TMDB nach und gibt Claude die Handlung mit. Passt sie zum Clip, wird der Titel genommen, statt ihn als „zu allgemein“ zu verwerfen.

## 0.14.10
- Das Dashboard „Filme“ (Merkliste, Gesehen, Folgen) erscheint jetzt wirklich in der Seitenleiste. Die Anmeldung bei Home Assistant schlug bisher fehl, weil das Token leer war.

## 0.14.9
- Erkennung etwa doppelt so schnell: Claude wartete bei jedem Aufruf 3 s auf eine Eingabe, die nie kam, und bekam jedes Mal die komplette Claude-Code-Anleitung (~14.000 Tokens) mit. Jetzt gibt es nur noch eine kurze Anweisung, ohne Wartezeit.
- Serien von vor 0.14.4 bekommen ihre Staffeln einmal von TMDB nachgeladen, damit du auch dort Folgen abhaken kannst.
- Mehr Meldungen im Log, falls das Dashboard „Filme“ in der Seitenleiste nicht angelegt werden kann.

## 0.14.8
- Animes: AniList wird erst mit Varianten des Haupttitels gefragt („Mera × Death … Ijō“ → „Mera×Death … Ijou“, Teile vor/nach „:“), erst danach mit Namen aus Hashtags. So wird aus „Mera×Death“ nicht mehr „Monster Strike“.

## 0.14.7
- Erkennung: Findet Claude keinen Titel und antwortet „unbekannt“, wird danach nicht mehr in der Datenbank gesucht. Vorher wurde daraus z. B. die Serie „Täter unbekannt“.
- Solche TikToks zeigen jetzt „Titel nicht erkannt“ mit Begründung und „Neu erkennen“ statt „Kein Film“.

## 0.14.6
- Animes: Hat AniList den Anime gefunden, verwirren Hashtag-Titel (z. B. „Monster Strike“ bei „Mera×Death“) die Suche bei TMDB nicht mehr. Kennt TMDB den Anime noch nicht, wird der AniList-Eintrag genommen statt irgendeines anderen Animes.
- Lange Titel wie „Reincarnation in the Game World Dankatsu“ findet AniList jetzt auch (Suche zusätzlich gekürzt, z. B. „Dankatsu“). „Dan-Katsu“ und „Dankatsu“ gelten als gleich.
- Hat TMDB nur einen japanischen Namen, wird der lesbare Titel angezeigt.

## 0.14.5
- Erkennung: Die TikTok-Beschreibung wird nicht mehr nach 300 Zeichen abgeschnitten. Steht der Name erst am Ende (z. B. "Name: …"), sieht Claude ihn jetzt vollständig.

## 0.14.4
- Serien und Animes: Auch auf der Detailseite eines TikToks gibt es jetzt die Folgen-Liste. Du kannst einzelne Folgen oder ganze Staffeln als gesehen abhaken, genau wie auf der Filme-Seite.
- Animes, die gerade noch laufen, bekommen eine Folgen-Liste mit allen schon erschienenen Folgen. Vorher gab es bei offener Folgenzahl gar keine.

## 0.14.3
- Die Scan-Ansicht während der Erkennung füllt jetzt genau den Bildschirm: nichts zum Scrollen, das Bild passt sich der Bildschirmgröße an. Die Karte „Original auf TikTok“ und die grauen Platzhalter-Balken sind dort weg.

## 0.14.2
- Gehst du aus FindThat raus und wieder rein, öffnet sich ein Ergebnis, das du schon gesehen hast, nicht nochmal. Läuft die Erkennung noch, kommt die Scan-Ansicht weiterhin.

## 0.14.1
- Fehler behoben: Seit 0.14.0 brach jede Erkennung sofort mit „Erkennung hat nicht geklappt“ ab, weil die Anfrage an Claude falsch zusammengebaut wurde.

## 0.14.0
- Schnellere Erkennung: Claude bekommt zuerst nur Beschreibung, Kommentare und die Untertitel des TikToks (was im Clip gesprochen wird). Steht der Titel eindeutig drin, ist es nach wenigen Sekunden fertig.
- Ist Claude unsicher, schaut es sich danach die Bilder an. Das Video lädt dafür schon von Anfang an nebenher, in 480p statt 720p.
- Die 6 Standbilder gehen als eine Collage an Claude statt als 6 einzelne Bilder.
- Hängt Claude länger als 90 Sekunden, wird einmal neu gestartet statt minutenlang zu warten.
- Detailseite: „Wie schnell?“ zeigt die neuen Schritte, unter „Warum das?“ steht, ob nur aus dem Text oder mit Bildern erkannt wurde.

## 0.13.3
- Die Seite wird nicht mehr vom Browser zwischengespeichert. Nach einem Update zeigt jedes Gerät sofort die neue Version (vorher hing z. B. noch der alte grüne Haken in den Kacheln).

## 0.13.2
- Während der Erkennung öffnet sich statt des kleinen Fensters die große Detailseite: TikTok-Bild mit Scan-Animation und den einzelnen Schritten (Video laden, Claude, Datenbanken, Streaming) mit Haken. Ist der Titel gefunden, wechselt die Seite direkt zum Ergebnis.

## 0.13.1
- Die Liste ist jetzt standardmäßig nach Datum sortiert, das Neueste steht oben. Wurde derselbe Titel mehrmals geteilt, steht er auch mehrmals da.
- Im Filter-Menü lässt sich auf „Nach Kategorie“ umstellen (Anime, Serien, Filme). Dort steht jeder Titel nur einmal.

## 0.13.0
- Neuer Eintrag „Filme“ in der Seitenleiste: oben Filme, Serien und Anime suchen (TMDB, sonst AniList), mit Cover und wo sie laufen.
- Jede Person hat ihre eigene Merkliste („Möchte ich schauen“) und eigene „Gesehen“-Liste. Bei Serien lassen sich einzelne Folgen oder ganze Staffeln abhaken; sind alle Folgen durch, gilt die Serie als gesehen.
- Man sieht, was die anderen gemacht haben: „Anna hat das schon gesehen“, wer gerade welche Folge schaut und unter „Von anderen“ ihre Listen.
- Die Knöpfe gibt es auch auf der Detailseite geteilter Videos.
- Das Add-on legt dafür das Dashboard `findthat-filme` und die Karte `/local/findthat/filme-card.js` selbst an (braucht Zugriff auf den HA-Konfigordner).

## 0.12.3
- Detailseite am PC zweispaltig: links großes Cover mit Link zum Original-Video, rechts Titel, „Wo streamen?“ und „Worum geht's?“. Am Handy bleibt alles wie bisher.

## 0.12.2
- Anime werden zusätzlich bei AniList gesucht (kostenlos, ohne Schlüssel). AniList kennt alle Namen (Romaji, englisch, Abkürzungen), damit findet auch TMDB den richtigen Eintrag. Kennt TMDB den Anime nicht, kommen Cover und Infos von AniList, Streaming-Anbieter dann über JustWatch.
- Überschrift „In deinen Abos“ entfernt, der grüne Rahmen reicht.
- Einmalig beim Start: unpassende Treffer und nicht gefundene Anime werden neu gesucht.

## 0.12.1
- TMDB-Treffer werden nur noch genommen, wenn der Titel wirklich zur Erkennung passt (auch über Alternativtitel). Vorher landete z. B. „Goodbye Lara“ bei der Krimiserie „Täter unbekannt“.
- „Anime“ nur noch, wenn TMDB den Titel auch als Animation führt.
- Claude achtet stärker auf Hashtags (#goodbyelara = „Goodbye Lara“) und auf Titel, die in mehreren Kommentaren stehen, auch wenn er sie nicht kennt.
- Einmalig beim Start: bestehende Treffer mit unpassendem Titel werden neu gesucht.

## 0.12.0
- Das Fenster „Wird erkannt“ nach dem Teilen erscheint nur noch auf dem Handy, das geteilt hat, nicht mehr auf anderen Geräten mit offenem FindThat.
- Mehrere Links hintereinander geteilt: Alle kommen in eine Warteschlange und werden nacheinander erkannt. Wartende Einträge zeigen, wie viele noch davor sind.

## 0.11.5
- Am Handy war die Seite unten um die Höhe der ausgeblendeten HA-Kopfzeile abgeschnitten. Behoben.

## 0.11.4
- Haken vor deinen Anbietern in der Übersicht entfernt, der grüne Rahmen reicht.
- WOW Fiction, WOW Serien usw. werden mit WOW zusammengefasst.

## 0.11.3
- Ausblenden fremder Titelleisten nur noch am PC, am Handy nicht mehr (konnte die Seite unten abschneiden).
- Meldet die Seitenmaße einmal als `sensor.findthat_layout` (Fehlersuche).

## 0.11.2
- Ist der Film gefunden, während das Menü mit der Erkennung offen ist, öffnet sich direkt die Detailseite.

## 0.11.1
- Tipp auf einen Eintrag, der gerade erkannt wird: die Erkennung erscheint im Menü von unten (am PC als Fenster) statt auf einer eigenen Seite. Ist der Film gefunden, steht er direkt dort.

## 0.11.0
- Am PC öffnen sich Filter, Hinweise usw. als Fenster in der Mitte statt als Handy-Menü von unten.
- Zahnrad und Einstellungsseite entfernt. „Meine Streamingdienste“ stellst du jetzt in Home Assistant unter Einstellungen → Apps → FindThat → Konfiguration ein (bisherige Auswahl wird übernommen).
- Status (Claude, TMDB, Statistik) steht beim Start im Protokoll. Deutsche Beschriftungen für die Konfiguration.

## 0.10.0
- Reiter Offen/Erledigt/Alle entfernt, es wird immer alles angezeigt.
- Abhaken als erledigt und Notizen entfernt.

## 0.9.2
- Am PC wurde über FindThat noch eine zweite Titelleiste (vom Theme) angezeigt. Die wird jetzt erkannt und ausgeblendet.

## 0.9.1
- Am Handy kein blauer Markier-Kasten mehr beim Antippen von Karten, Knöpfen und Logos.

## 0.9.0
- Echte Anbieter-Logos und Direktlinks über JustWatch: Antippen öffnet den Film direkt bei Netflix, Prime Video usw., ohne Umweg über TMDB.
- Sky wird nicht mehr mit WOW zusammengelegt. DVD-/Buchläden fliegen raus, Kanäle und Werbe-Tarife zählen zum Hauptanbieter.
- Einstellungen: „Meine Streamingdienste“ auswählen. Diese Anbieter stehen als „In deinen Abos“ ganz oben und sind grün markiert, auch in der Übersicht.
- Angebote werden alle 3 Tage aufgefrischt, ältere Einträge bekommen Logos und Links automatisch.

## 0.8.0
- Neue Übersicht: großes Cover links, Film-/Serienname groß daneben, Anbieter-Icons, wer geteilt hat. TikTok-Titel, Hashtags und Autor werden nicht mehr gezeigt. Gruppiert nach Wird erkannt, Anime, Serien, Filme, Sonstiges.
- Es wird gespeichert, welcher Home-Assistant-Benutzer einen Link geteilt hat. Filter oben rechts: Alle, Nur meine oder nur von einer Person.
- Neue Einstellungsseite (Zahnrad): Claude-Status mit Terminal, TMDB-Status, angemeldeter Benutzer, Statistik. Das Terminal ist nicht mehr in der Kopfzeile.
- Unter ⋮ steht jetzt, wie schnell die Erkennung war (gesamt, Video, Claude, TMDB).

## 0.7.0
- Nach dem Teilen kommt am Handy ein Menü von unten: erst eine Lade-Animation, dann Cover, Name und wo es läuft.
- Streaming-Anbieter mit eigenen, einheitlichen Icons; Doppelte (z. B. Crunchyroll + Crunchyroll Amazon Channel, Netflix mit Werbung) werden zusammengefasst. Tippen öffnet die Suche beim Anbieter.
- Detailseite aufgeräumt: großer Film-Kopf, Wo streamen, Worum geht's. Kommentare werden nicht mehr angezeigt.
- Warum, Screenshots und „Neu erkennen“ liegen jetzt unter ⋮ (Mehr Infos) oben rechts.

## 0.6.1
- Am Handy: schwebende Kopfzeile wie im Theme (abgerundet, Schatten, bleibt oben), die flache HA-Kopfzeile über der Seite wird ausgeblendet.
- Eigener Menü-Knopf öffnet die HA-Seitenleiste, Safe-Area oben/unten wird beachtet.

## 0.6.0
- Anime-Erkennung: Claude erkennt Anime (auch Abkürzungen wie AOT/JJK und Romaji-Titel), TMDB-Suche bevorzugt japanische Animation statt Realverfilmungen.
- Anzeige als Anime-Serie / Anime-Film, Streaming-Anbieter wie Crunchyroll erscheinen automatisch.

## 0.5.3
- App öffnen: Timeouts, Hintergrund-Tasks werden festgehalten, mehr Log-Ausgaben.

## 0.5.2
- Fix: Optionen ließen sich nach dem Update nicht speichern (`cleanup_days` ist jetzt optional).
- Geänderte Optionen gelten sofort, ohne Neustart.

## 0.5.1
- Aufräumen: Nach 30 Tagen (Option `cleanup_days`) werden Standbilder, Kommentare und Vorschaubild eines Eintrags gelöscht. Titel und erkannter Film bleiben, als Bild dient dann das Filmcover.
- Heruntergeladene Videos werden direkt nach dem Herausziehen der Standbilder gelöscht, auch Reste abgebrochener Downloads.

## 0.5.0
- Film-Erkennung: Claude (Haiku, über dein Claude-Abo) liest die Top-Kommentare, schaut sich 6 Standbilder aus dem Video an und erkennt Film oder Serie.
- Mit TMDB-Schlüssel: Cover, Kurzbeschreibung und wo es in Deutschland gerade läuft (Abo, Gratis, Leihen, Kaufen).
- Terminal mit Claude Code im Add-on (Symbol oben rechts) zum Anmelden per Link.
- Ladeanimation während der Suche, „Neu erkennen“ in der Detailansicht.
- armv7 wird nicht mehr unterstützt (Claude Code gibt es dort nicht).

## 0.4.1
- Fix: Fehler beim Start (Nachladen der Kommentare).

## 0.4.0
- TikTok: alle Kommentare samt Antworten werden automatisch geladen und in einer Detailansicht angezeigt (Tipp auf die Kachel).
- TikTok: Titel, Autor und Vorschaubild kommen jetzt aus den Seitendaten (oEmbed liefert sie nicht mehr).

## 0.3.0
- Neues Design im Stil des Home-Assistant-Dashboards, übernimmt das aktive HA-Theme.
- Einträge nach Plattform gruppiert, Kacheln mit Vorschaubild, Aktionen im Mehr-Menü.

## 0.2.2
- Fix: Handy wird über die mobile_app-Kennung erkannt, App öffnet sich.

## 0.2.1
- Fix: Supervisor-Token wird jetzt gefunden, Teilen kommt an.

## 0.2.0
- Nach dem Teilen öffnet sich die Home Assistant App (Android) direkt auf der FindThat-Seite (`open_app`).
- „In Seitenleiste anzeigen“ wird automatisch eingeschaltet.

## 0.1.0
- Erste Version: Teilen an Home Assistant landet auf der FindThat-Seite (TikTok, Instagram, YouTube, beliebige Links).
