# BudgetSaver · Rappen

Rappen vergleicht Schweizer Einkaufspreise für einen Haushalt. Du kannst eine eigene Liste führen oder offene Artikel aus Orbit einlesen. Die Web-App und der MCP-Server verwenden dieselben Preise und denselben Einkaufsplan.

## Synology Container Manager

Voraussetzungen sind ein NAS mit Container Manager für amd64 oder arm64, ein für das Handy erreichbarer DNS-Name und ein dazu passendes Zertifikat in DSM. Das Beispiel verwendet `rappen.example.ch`. Ersetze den Namen durch deine eigene Adresse.

1. Lade die [Projektdatei docker-compose.yml](https://raw.githubusercontent.com/DrunkenHusky/BudgetSaver/main/docker-compose.yml) herunter. Ersetze darin `https://rappen.example.ch` durch deine externe HTTPS-Adresse, ohne Pfad und ohne Schrägstrich am Ende. Bei einem abweichenden Port gehört er in die URL.
2. Erstelle in File Station den Ordner `docker/budgetsaver`. Öffne **Container Manager → Projekt → Erstellen**. Wähle den Namen `budgetsaver`, den Ordner und **docker-compose.yml hochladen**. Starte das Projekt. Web Station ist nicht erforderlich.
3. Richte in **Systemsteuerung → Anmeldeportal → Erweitert → Reverse Proxy** die Regel aus der Tabelle unten ein. Ordne unter **Sicherheit → Zertifikat → Einstellungen** das passende Zertifikat zu.
4. Öffne das Terminal des Containers oder verwende SSH. Lies den einmaligen Code mit `cat /data/setup-code` im Container oder `sudo docker exec budgetsaver cat /data/setup-code` auf dem NAS aus. Er gehört nur in die Einrichtung deiner eigenen App.
5. Öffne die HTTPS-Adresse und erstelle das erste Konto mit dem Code und einem Passwort ab 12 Zeichen. Die App entfernt den Code. Für die eigene Liste wähle **Wocheneinkauf → Meine Liste** oder **Orbit verbinden**.

| Reverse-Proxy-Einstellung | Externe Quelle | Internes Ziel |
| --- | --- | --- |
| Protokoll | HTTPS | HTTP |
| Hostname | rappen.example.ch | 127.0.0.1 |
| Port | 443 | 8731 |

DSM terminiert TLS. Der Container lauscht intern auf HTTP 3000. Der Host veröffentlicht ihn ausschliesslich über Loopback. Die Adresse `RAPPEN_URL` bestimmt die sichere Cookie-Einstellung, den erlaubten Browser-Origin und die OAuth-Rücksprungadresse. Der Proxy sollte Host und Authorization durchreichen, Uploads bis mindestens 21 MiB und für OCR eine Antwortzeit von 180 Sekunden zulassen. Der Dienst benötigt den Stamm der Subdomain. Vermeide vollständige Query-Strings in Proxy-Logs. Öffne nur den benötigten HTTPS-Zugang, idealerweise über dein privates VPN.

### Einrichtung per SSH als Alternative zur DSM-Oberfläche

Das folgende Beispiel geht von Volume 1 und Docker Compose V2 aus. Bei älteren DSM-Installationen mit eigenem `docker-compose` ersetze `docker compose` entsprechend. Bei der Installation über die Oberfläche verwaltest du das Projekt weiterhin dort.

```sh
sudo mkdir -p /volume1/docker/budgetsaver
cd /volume1/docker/budgetsaver
sudo curl -fsSL https://raw.githubusercontent.com/DrunkenHusky/BudgetSaver/main/docker-compose.yml -o docker-compose.yml
sudo sed -i 's|https://rappen.example.ch|https://einkauf.deine-domain.ch|g' docker-compose.yml
sudo docker compose config --quiet
sudo docker compose pull
sudo docker compose up -d
sudo docker compose ps
sudo docker exec budgetsaver cat /data/setup-code
curl -fsS http://127.0.0.1:8731/healthz
```

Ersetze `einkauf.deine-domain.ch` vor dem Ausführen. Der erste Start dauert einige Sekunden. Falls der Container noch startet, warte auf den Status `healthy` und wiederhole den Befehl für den Code. Nach erfolgreicher Einrichtung existiert die Datei absichtlich nicht mehr.

**Falls GHCR die Anmeldung verlangt**, melde dich auf dem NAS einmalig mit einem GitHub-Konto mit Lesezugriff an. Für das Passwort einen klassischen Personal Access Token mit `read:packages` verwenden. Gib den Token nur bei der verdeckten Eingabe ein. Ein lokal geladenes Image kann auch der Container Manager verwenden.

```sh
sudo docker login ghcr.io -u DEIN_GITHUB_NAME
sudo docker pull ghcr.io/drunkenhusky/budgetsaver:latest
```

Die Sichtbarkeit eines GHCR-Pakets ist von der des Repositorys unabhängig. Wenn du das Paket privat hältst, braucht jeder NAS-Host einen eigenen berechtigten Zugang zum Abrufen.

### Konten und Sicherung

Alle Konten teilen Listen, Preisverlauf, Importe, Einstellungen und Orbit-Verbindung eines Haushalts. Jedes Konto hat eigene Anmeldedaten und Sitzungen. Die Auswahl **30 Tage angemeldet bleiben** setzt eine absolute Gültigkeit von 30 Tagen. Ohne Häkchen endet die Sitzung spätestens nach 12 Stunden und das Cookie ist ein Browser-Sitzungscookie. **Einstellungen → Abmelden** widerruft die aktuelle Sitzung. Ein Passwortwechsel oder das Entfernen eines Kontos widerruft dessen Sitzungen. Die folgenden Befehle fragen neue Passwörter interaktiv ab.

```sh
sudo docker exec -it budgetsaver python -m auth add alex
sudo docker exec budgetsaver python -m auth list
sudo docker exec -it budgetsaver python -m auth passwd alex
```

Alle persistenten Daten liegen im benannten Docker-Volume `budgetsaver-data` unter `/data`. Sichere dieses Volume regelmässig, für eine einfache Dateikopie bei gestopptem Container. Schütze Sicherungen wie Anmeldedaten. SQLite enthält die lokalen Konten mit Argon2id-Hashes, Listen, Preise und nach Freigabe auch Orbit-Token. Die Datenbank ist nicht separat verschlüsselt. Originalbelege werden nur zur Auswertung an den Server übertragen. `docker compose down -v` würde die Daten löschen.

Ein Update übernimmt das bestehende Volume. In DSM das Image aktualisieren und das Projekt mit den bestehenden Einstellungen neu erstellen oder im Projektverzeichnis ausführen.

```sh
sudo docker compose pull
sudo docker compose up -d
sudo docker compose ps
```

## Einkaufscoach

1. Unter **Belege** einen Kassenbon hochladen. Korrigiere die erkannten Zeilen vor dem Speichern. Für zwei Packungen Milch zu je CHF 1.50 erfasst du zusammen 2 l und CHF 3.00, sofern jede Packung einen Liter enthält.
2. Unter **Coach** einen Monat oder einzelnen Bon auswählen. Tippe für Details und Korrekturen auf die Kategorie. Über **Verlauf** vergleichst du sechs Monate. Die Ranglisten trennen passende Angebote und mögliche Variantenwechsel. In der Monatsansicht lassen sich Gesamtbudget und Kategorieziele in CHF setzen. Der Coach berücksichtigt bestätigte Bons, kennzeichnet mögliche doppelte Importe und berechnet Ausgaben nach Laden und Kategorie. Ein Betrag unter dem Ziel kann auch auf fehlende Belege oder Vorräte zurückgehen.
3. **Sparregel speichern** übernimmt einen konkreten Produktwechsel für den nächsten Einkauf. Die Regel prüft die aktuelle Packungsmenge und den Preis erneut. Sie lässt sich im Coach löschen.
4. **Läden** vergleicht die erfassten Bonzeilen bei sechs Händlern. Tagespreise, Eigenmarken, gute Käufe und Variantenwechsel lassen sich einzeln prüfen. Bei einem Bon ist ein Vergleich zum damaligen Preisstand möglich.
5. **Familie** prüft [Kaufgewohnheiten, Aktionen und Vorrat](docs/CoachVerlauf.md). Unter **KI** lassen sich [weitere Produktarten](docs/CoachKI.md) einzeln beim freigegebenen Modell prüfen.
6. Die [Berechnungen und Schweizer Quellen](docs/Einkaufscoach.md) sowie der [Ernte- und Lagerkalender](docs/Saison.md) erklären die einzelnen Hinweise. Der Coach funktioniert ohne KI-Zugang. Eigene Belege werden dafür lokal ausgewertet.

## Produktsuche und Haushaltsprofil

Unter **Einstellungen → Produktsuche & Haushalt** kannst du Bio-Produkte, Schweizer Herkunft, Eigenmarken oder konkrete Marken bevorzugen. Ausschlüsse prüfen den Produkttitel. Prüfe Zutaten und Allergene immer auf der Packung. **Merken** im Preisvergleich speichert deine Auswahl. Auf Wunsch lernt die App zusätzlich aus bestätigten Kassenbons der letzten 90 Tage. Das [Haushaltsprofil](docs/Haushalt.md) bleibt lokal und gilt für alle Konten.

Die [optionale KI-Suche mit drei Konfigurationsvorlagen](docs/KI-Anbieter.md) unterstützt Anthropic Messages, ein dazu kompatibles Claude-Code-Gateway oder OpenAI Chat Completions wie bei Archivist-Supreme. Du brauchst einen eigenen API- oder Gateway-Zugang. Übernimm beim Aktualisieren die sieben `AI_*`-Einträge aus der aktuellen [Compose-Datei](docker-compose.yml). Behalte deine Adresse und das bestehende Volume. Hinterlege die Werte in der privaten `.env` und erstelle den Container neu. Unter **Einstellungen → Produktsuche & Haushalt** kannst du vor der Aktivierung ein Modell mit einem festen Testtext prüfen und später ohne Neustart wechseln. Der Test kann API-Kosten verursachen.

- Die App prüft nach der Aktivierung die ersten 40 unterschiedlichen offenen Suchbegriffe der angezeigten Einkaufsliste im Hintergrund. Das schliesst aktive Orbit- und Beispiellisten ein. Die Eingabe einzelner Buchstaben löst keine Modellanfrage aus. In den Aktionen und beim Liefervergleich kannst du die KI-Prüfung gezielt starten.
- Nur Suchbegriffe und öffentliche Produkttitel kommen in die Modellanfrage. Zu unklaren Wünschen kann das Modell kurze zusätzliche Suchbegriffe für Händler liefern. Pro Durchlauf sind höchstens 256 Texte für die Vektorsuche vorgesehen. Die App prüft bis zu zehn Kandidaten je Suchbegriff mit dem Sprachmodell. Die Klassifikation gilt bis zu sieben Tage, der Vektorspeicher bis zu 30 Tage. Ein anderer Anbieter, ein Modellwechsel oder geänderte Produktnamen können neue kostenpflichtige Anfragen auslösen.
- Bei der Auswahl haben aktuelle Preise, passende Mengen, Ausschlüsse und der Aufpreisrahmen Vorrang. Als unsicher eingestufte Alternativen erscheinen separat im Artikeldetail. Mit **Ersatz merken** bestätigst du sie für zukünftige Vergleiche. Bei einem Ausfall bleiben die lokale Suche und das Haushaltsprofil verfügbar.
- Auch die MCP-Werkzeuge `shopping_plan`, `price_comparison` und bei Live-Suche `delivery_comparison` nutzen die freigeschaltete KI. Mit `"use_ai":false` bleiben neue Modellanfragen aus. Der Rechnungsbetrag wird immer in ganzen Rappen berechnet.

## Wie der Vergleich funktioniert

- Der erste Start legt eine Beispielliste mit zehn Artikeln an und beginnt den Abruf. Die Preisangaben kommen von den Quellen. Im Image sind keine Beispielpreise und keine privaten Datensätze enthalten.
- Rappen ruft standardmässig alle 12 Stunden ausgewählte öffentlich zugängliche Preise ab, solange der Container läuft. Der Aktualisierungsknopf respektiert fünf Minuten Mindestabstand. In der Artikelansicht kannst du Coop und Migros zusätzlich durchsuchen. Diese Suchbegriffe werden für zwei Stunden zwischengespeichert.
- Pro Artikel rechnet Rappen Gewicht und Volumen um und rundet die Zahl gleichartiger Packungen auf. **Stück** steht bei einer Gewichts- oder Volumenpackung für die Packung. Für zuverlässige Vergleiche möglichst die gewünschte Gesamtmenge in g, kg, ml oder l eintragen. Lose Ware und ungefähre Gewichte können an der Kasse abweichen.
- Die App prüft jede Kombination der ausgewählten Läden bis zum eingestellten Maximum. Sie deckt zuerst möglichst viele Artikel ab. Ohne Vorlieben gewinnt die günstigste Route inklusive optionaler Zusatzkosten. Mit Vorlieben gilt der gewählte Aufpreisrahmen pro Position und für den Filialplan insgesamt. Sie kombiniert pro Position keine unterschiedlichen Packungsgrössen. Der Referenzbetrag ist der günstigste vollständige Einkauf in einem Laden. Die App weist unvollständige Vergleiche als Teilbeträge aus.
- Allgemeine Begriffe erlauben unterschiedliche Marken. Die Zuordnung basiert auf Namen, Synonymen und Ausschlussregeln. Bei Allergien, Bio-Anforderungen oder besonderen Sorten die Produktauswahl unbedingt prüfen. Ein Treffer ist keine Bestandszusage.
- Undatierte Aktionen gelten am Erfassungstag, reguläre Preise ohne Ablaufdatum höchstens drei Kalendertage. Erkannte Bedingungen wie Kundenkarten oder regionale Einschränkungen sind von der automatischen Empfehlung ausgeschlossen. Bestätigte Kassenbons erscheinen im Verlauf, befristete Prospekte auch in den aktuellen Aktionen.
- Die Historie zeigt beobachtete Tagesbestpreise und deren Mittelwert. Sie baut sich mit jedem Erfassungstag auf. Historische Werte füllen keine Lücken im aktuellen Gesamtbetrag.

| Laden | Abgerufener Teil des Angebots |
| --- | --- |
| ALDI SUISSE | Öffentliche Kategorien, Angebotsseiten und Folgeseiten mit Mengenangaben |
| Lidl Schweiz | Produktkarten auf Sortimentsseiten, vor allem datierte Aktionen |
| Denner | Wochenaktionen, ausgewählte Sortimentsseiten und Grundnahrungsmittel |
| Coop | Öffentliche Katalogsuche und Aktionsübersicht, Onlinepreise |
| Migros | Öffentliche Produktsuche als Gast und nationale Filialpreise |
| OTTO’S | Ausgewählte Kategorien mit Rücksicht auf den vom Händler vorgegebenen Abrufabstand |

Die Quellen in [sources](sources) sind begrenzt und können sich ändern. Sie decken keine vollständigen Filialsortimente ab. Coop und Migros erhalten bei der Preissuche einzelne offene Artikelnamen, höchstens 24 Suchbegriffe je Lauf mit täglicher Rotation. Namen von Personen, private Notizen und Fotos werden nicht als Suchanfragen übermittelt. Auf Händlerseiten können regionale Bedingungen und abweichende Preise gelten.

## Vor Ort oder liefern lassen

Öffne **Lieferung**, gib deine vierstellige Liefer-PLZ ein und tippe auf **Vergleichen**. Rappen prüft die offenen Artikel der aktiven Liste. Du siehst den Preis vor Ort gemäss deinen Ladeneinstellungen, bei Bedarf zusätzlich den günstigsten vollständigen Einkauf in einer Filiale und die geschätzten Gesamtkosten je Lieferdienst. Jeder Online-Warenkorb umfasst genau einen Händler und eine Lieferung. Fehlende Artikel oder ein zu kleiner Warenwert führen zu einem Teilbetrag ohne Sparversprechen.

- **Migros Online** (früher LeShop) liefert beim Gastabruf für die PLZ ein mögliches Zeitfenster und Lagerbestände. Rappen verwirft einen zurückgegebenen Ersatzort. Es wird kein Zeitfenster reserviert.
- **Coop Supermarkt** liefert bei der öffentlichen Onlinesuche schweizweite Preise und die allgemeine Bestellbarkeit. Die genaue Adresse, Verfügbarkeit und Gebühren prüfst du im Shop. Coop-Katalogpreise dienen im Filialvergleich weiterhin als Näherung.
- **ALDI SUISSE** bleibt im Filialvergleich. [ALDI NOW hat den Lieferdienst Ende August 2026 eingestellt](https://www.blick.ch/wirtschaft/aldi-schweiz-stoppt-lieferdienst-aldi-now-ende-august/z1vtbjx).

| Geschätzte Lieferkosten in CHF | Mindestwert | Bis 159.99 | 160 bis 199.99 | Ab 200 | Zuschlag |
| --- | ---: | ---: | ---: | ---: | --- |
| [Migros](https://support.migros.ch/hc/de/articles/4407886873618-Lieferkostenrichtlinie) | 99.00 | 7.90 | 4.90 | 0 | 0, 1 oder 2 je nach Zeitfenster |
| [Coop](https://www.coop.ch/de/promotionen/gratislieferung_ab_200.html) | 99.90 | 7.90 | 4.90 | 0 | 5 bei Lieferung am gleichen Tag |

Tarifstand 26.12.2026. Die Coop-Stufen stützen sich auch auf [Schweiz.blog](https://www.schweiz.blog/coop-ch-vs-migros-online/). Tarife sind in [shipping.py](shipping.py) hinterlegt. In **Lieferfenster und Zusatzkosten** kannst du den tatsächlichen Zuschlag, einen gültigen Migros-Lieferpass, die befristete erste Gratislieferung oder weitere Kosten eintragen. Behältst du die Migros-Tiefkühlbox, kommen CHF 20 Depot dazu. Massgeblich ist der Shop beim Abschluss.

**Warenkorb prüfen** zeigt die vorgeschlagenen Packungen mit Produktlinks. Vergleiche Sorten, Frisch- oder Tiefkühlware, geschätzte Gewichte und Aktionen. Wähle andere Treffer oder ergänze Packungen. Die Einkaufsliste bleibt unverändert. Ein neuer Preisabruf setzt die Auswahl zurück. Du kannst die Liste kopieren oder den [optionalen Warenkorbhelfer](docs/Warenkorb.md) verwenden. Migros benötigt deine Freigabe je Artikel, Coop wird manuell befüllt. Rappen speichert keine Shop-Anmeldedaten und löst keine Bestellung aus.

Der Liefervergleich sendet bis zu 40 unterschiedliche Suchbegriffe an beide Händler und die PLZ an Migros. Der Haushalt teilt sich die gespeicherte PLZ und die Einstellung für automatische Abrufe. Diese sind standardmässig aus. Nach Aktivierung prüft der Hintergrunddienst ungefähr alle 15 Minuten, ob Preise für die aktive Liste fehlen oder veraltet sind. Online-Ergebnisse gelten maximal drei Stunden, längstens bis Tageswechsel oder Ablauf des geprüften Lieferfensters. **Neu abrufen** ist auf einen Abruf je Angebotssuche in fünf Minuten begrenzt. Der Zwischenspeicher für Lieferpreise ist von der Filialhistorie getrennt.

## Orbit, Dokumente und Chat

Wähle **Orbit verbinden** und erteile den Lesezugriff auf die gewünschten Bereiche. Die App nutzt OAuth mit PKCE und den MCP-Endpunkt von Orbit. Sie synchronisiert die offenen Artikel ungefähr alle 15 Minuten. Häkchen in Rappen beeinflussen Orbit nicht. Die Variable `ORBIT_LIST_ID` begrenzt den Abruf optional auf eine Liste. Ohne sie gelten alle aktiven Listen der freigegebenen Bereiche. Die Freigabe lässt sich auch in Orbit widerrufen.

Unter **Belege → Einkaufszettel** lädst du Listen ohne Preise hoch. Prüfe Mengen und Artikel vor dem Anhängen an **Meine Liste**. Bei Kassenbons wird die Positionssumme mit dem erkannten Total verglichen. [Importtest mit Schweizer Beispielen und Grenzen](docs/Importtest.md).

Unter **Belege** kannst du Fotos, PDF-Dateien und Text mit Tesseract und optional einem lokalen Ollama-Modell auswerten. Siehe [Anleitung für Kassenbons, Prospekte und Ollama](docs/Dokumente.md). In der Compose-Datei sind `OLLAMA_HOST`, `OLLAMA_PORT` und `OLLAMA_MODEL` über die lokale `.env` konfigurierbar. Für Ollama auf einer anderen Maschine die private IPv4-Adresse des Modellservers verwenden.

### MCP für die Chat-App

Standardmässig ist der HTTP-Zugang zum MCP-Server deaktiviert. Aktiviere ihn nur für einen Client mit sicherer Bearer-Token-Unterstützung. Erzeuge einmal einen zufälligen Schlüssel, z. B. mit `openssl rand -hex 32`, und hinterlege ihn als `RAPPEN_MCP_TOKEN` in einer lokalen, geschützten `.env` im Projektverzeichnis. Lade das Projekt neu. Der Zugriff auf den MCP-Server ist unabhängig vom Browser-Login und gilt für den gemeinsamen Haushalt. Sende den Schlüssel nur als HTTP-Header.

| Einstellung | Wert |
| --- | --- |
| Transport | Streamable HTTP |
| URL | `https://rappen.example.ch/mcp` |
| Header | `Authorization: Bearer DEIN_GEHEIMER_SCHLUESSEL` |

Bei einem lokalen Client mit stdio auf dem Docker-Host kann die Konfiguration wie folgt aussehen. Der ausführende Benutzer braucht bereits Docker-Zugriff. Bei SSH- oder Cloud-Clients eignet sich der HTTPS-Endpunkt. Clients, die ausschliesslich OAuth für eigene MCP-Server erlauben, benötigen einen passenden Gateway.

```json
{
  "mcpServers": {
    "rappen": {
      "command": "docker",
      "args": ["exec", "-i", "budgetsaver", "python", "-m", "mcp_server"]
    }
  }
}
```

| Werkzeug | Zweck |
| --- | --- |
| `sync_orbit` | Offene Artikel mit eigener Orbit-Freigabe einlesen |
| `shopping_plan` | Liste planen, z. B. mit `{"shopping_list":"orbit","max_shops":2}`. Alternativ direkt `items` übergeben |
| `delivery_comparison` | Offene Artikel vor Ort und geliefert, z. B. `{"postcode":"5013","shopping_list":"orbit","live":true}`. Alternativ `items` übergeben. Ohne `live` nur gespeicherte Angebote. Zuschläge in Rappen, z. B. `"migros_slot":100` oder `"coop_slot":500` |
| `price_comparison` | Aktuelle Angebote je Laden. `live: true` ergänzt die Online-Suche |
| `receipt_comparison` | Preisvergleich aller sechs Läden für Monat und optional Bon-ID, zehn Gruppen pro Seite. Mit `historical` den Einkaufstag prüfen |
| `shopping_coach` | Ausgaben, Ziele, gleiche Läden, saisonale Alternativen und Sparregeln. Optional `{"month":"2026-12"}`. Liefert bis zu 20 Tipps, keine Änderungen |
| `price_history` | Historische Bestpreise und Durchschnitt nach Laden |
| `price_sources` | Abdeckungs- und Abrufstatus |
| `refresh_prices` | Die Preisquellen aktualisieren |

Alle API-Geldbeträge in den Vergleichsergebnissen sind Rappen. Beispiel für `price_comparison` ist `{"article":{"name":"Butter","quantity":250,"unit":"g"},"live":true}`. Ein Chat mit dem eigenen Orbit-MCP kann auch dessen offene Artikel direkt als Liste an `shopping_plan` übergeben.

## Entwicklung und Docker-Build

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 3000 --no-access-log
```

Die lokale Standardadresse lautet `http://127.0.0.1:3000`. Der Ersteinrichtungscode steht lokal in `data/setup-code`. Für OCR und PDF-Verarbeitung unter Linux müssen Poppler, Tesseract und die Sprachdateien vorhanden sein. Das Docker-Image bringt sie mit. Ein lokales Image lässt sich aus dem Repository mit `docker build -t ghcr.io/drunkenhusky/budgetsaver:latest .` erstellen.

[GitHub Actions](.github/workflows/image.yml) testet Pull Requests und Pushes auf `main`. Nach erfolgreichen Python-Tests und Starttests für Linux amd64 und arm64 veröffentlicht der Workflow auf `main` ein mehrplattformfähiges Image in GHCR mit `latest` und `sha-<vollständige Commit-ID>`. Für die Rückkehr zu einem früheren Stand den entsprechenden SHA-Tag in Compose setzen. Ein manuelles Auslösen auf `main` ist ebenfalls möglich.

[Händlersymbole und Quellen](docs/Logos.md) · [DM Sans](static/dmsans-LICENSE.txt) · [Lucide](static/lucide-LICENSE.txt)

[Mobile Touch-Tests](qa/README.md) prüfen bei jedem Build den Einkauf von 30 Artikeln mit künstlichen Preisen. Der Test lässt sich lokal mit aktuellen Shopdaten und einem separaten Test für Bons und Prospekte wiederholen.
