# Mobile Tests

Die Tests starten einen eigenen lokalen Server mit einer temporären SQLite-Datenbank und einem zufälligen Testpasswort. Automatischer Abruf, Orbit-Zugang und Ollama sind dabei deaktiviert. Die Beispieldateien enthalten keine privaten Haushaltsdaten.

## Ausführen

Python 3.12, Chromium oder Google Chrome, Poppler, Tesseract mit Deutsch, Englisch und Ausrichtungserkennung sowie die DejaVu-Schriften werden benötigt. Aus dem Stammverzeichnis des Projekts ausführen.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt -r qa/requirements.txt
# Falls Chrome und Chromium lokal fehlen
.venv/bin/python -m playwright install chromium

.venv/bin/python qa/galaxy_touch.py --out /tmp/rappen-touch
QA_DIR=/tmp/rappen-docs .venv/bin/python qa/documents_touch.py
```

Der erste Test benutzt standardmässig 180 künstliche Preise für die 30 Artikel aus [family.json](family.json). GitHub Actions führt diesen Test mit der CPU des Runners ohne Drosselung aus. Der Dokumenttest prüft separat Fotos, gescannte PDFs, schnelle Eingaben, Korrekturen, bedingte Preise, Tagesbestpreise und das Löschen der Importe.

Für einen Test mit den eigenen **öffentlichen Shopdaten** eine aktuelle Datenbank und optional das zugehörige Verzeichnis `images` verwenden. Der Test liest nur Zeilen mit `source='web'`. Er übernimmt keine Konten, Listen, Belege oder Verbindungen. Fehlende Produktbilder können vom Shop nachgeladen werden. In der Ausgabe stehen die verwendeten Produkte, Links und Preise. Ein unvollständiger oder alter Katalog kann Teilbeträge ergeben.

```sh
.venv/bin/python qa/galaxy_touch.py --prices data/rappen.db --enter --out /tmp/familie
.venv/bin/python qa/galaxy_touch.py --prices data/rappen.db --width 412 --out /tmp/breit
.venv/bin/python tests/benchmark_pricing.py data/rappen.db --days 90
```

## Aussagekraft

- Chromium emuliert einen mobilen Android-Browser mit Touch, 1080 × 2340 Bildpunkten und standardmässig 360 × 780 CSS-Pixeln. Bei 412 CSS-Pixeln Breite ergibt sich eine Höhe von 893. Die CPU des Browsers wird standardmässig um Faktor drei gedrosselt. Das Netzprofil hat 60 ms Latenz und 12/4 Mbit/s für Download und Upload. Der lokale Server läuft ohne Drosselung.
- Tippen und Wischen erzeugen Touch-Ereignisse. Playwright setzt Text, Dateien und Auswahlwerte über die Browser-Schnittstelle. Echte Tastatur, Kamera, Samsung Internet und Gerätegeschwindigkeit erfordern Tests auf Hardware.
- Mit `--enter` werden alle Positionen einzeln eingegeben, andernfalls wird die Liste vorbereitet. Der Test rechnet mit den gelieferten Alternativen alle Ladenkombinationen nach, prüft Packungen und kontrolliert alle 30 Häkchen auf dem Server. Zusätzlich testet er Doppeltippen, einen abgebrochenen Speichervorgang, die beiden Anmeldemodi und die Abmeldung.
- `result.json` enthält die Zeiten bis zum nächsten Bild nach einer sichtbaren Zustandsänderung ab dem Klickereignis. Das ist eine Näherung für visuelles Feedback. Die Zeit bis zur Bestätigung des Schreibvorgangs ist getrennt davon. `ready_ms` misst bis der Test alle 30 Zeilen nach einem erneuten Laden findet. Ergebnisse sind von der Auslastung des Rechners abhängig.
- `--root` kann auf einen älteren Checkout zeigen. Mit `--probe` protokolliert der Test bekannte Probleme der alten Version. Für eine Erfolgskontrolle die Option weglassen.

## Lieferung für 5013

```sh
.venv/bin/python qa/delivery_touch.py --out /tmp/lieferung
.venv/bin/python qa/delivery_touch.py --width 412 --out /tmp/lieferung-breit
.venv/bin/python qa/test_cart_helper.py
```

Der Test startet mit dem Familienkorb und der PLZ **5013 Niedergösgen**. Er prüft ungültige Eingaben, Treffer bei beiden Shops, Zeitfenstergebühren, Lieferpass, Produktauswahl, Mengenänderung, Zwischenablage und die automatische Aktualisierung. Die Daten sind standardmässig synthetisch. Für einen Lauf mit vorhandenen Katalogen ergänze `--prices data/rappen.db --snapshot /pfad/zu/angeboten`. Der Ordner enthält je eine aktuelle `migros.json` und `coop.json` mit dem Ergebnis von `sources.delivery.fetch` für 5013 und die 30 Artikelnamen. Der Liefervergleichstest verwendet die Bildschirmgrössen und Touch-Eingaben oben ohne CPU- oder Netzdrosselung.

Der separate Helfertest simuliert die Produktseiten in Chromium auf Mobilgerät und Desktop. Er kontrolliert auch Preis- und PLZ-Abweichungen, Abbruch, Neuladen und unklare Mengen. Er benötigt keine Händlerkonten und führt keine Bestellung aus.

## Produktsuche mit einem Testanbieter

```sh
.venv/bin/python qa/smart_touch.py --out /tmp/rappen-smart
.venv/bin/python qa/smart_touch.py --width 412 --out /tmp/rappen-smart-breit
```

Die echte Web-App verwendet einen lokalen HTTP-Testdienst mit synthetischen Chat- und Embedding-Antworten. Geprüft werden unter anderem «Gschwellti» als Kartoffeln, Modellwechsel, Aufpreisgrenze, Ausschlüsse, Merken und Vergessen. Das ist ein Schnittstellen- und Bedienungstest. Trefferqualität, Laufzeit und Preis eines konkreten externen Modells sind separat zu beurteilen.

## Einkaufscoach

```sh
.venv/bin/python qa/coach_touch.py --out /tmp/rappen-coach
.venv/bin/python qa/coach_touch.py --width 412 --out /tmp/rappen-coach-breit
```

Der Touch-Test erfasst synthetische Kassenbons in der App und prüft den Monatswechsel, eine Saisonwarnung, die Budgetziele sowie eine Sparregel bei Coop. Der gleiche Einkaufsplan muss vor der Regel CHF 6.00, mit der Regel CHF 3.00 und nach dem Entfernen wieder CHF 6.00 kosten. Netzwerkzugriffe ausserhalb des Testservers sind deaktiviert.
