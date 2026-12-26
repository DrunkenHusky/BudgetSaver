# KI für die Produktsuche einrichten

BudgetSaver kann deine Suchbegriffe ergänzen und ähnliche Produkte im Katalog erkennen. Preise und Packungsgrössen kommen aus dem Katalog. Der Einkaufscoach und der Preisvergleich funktionieren auch ohne KI. Prüfe Zutaten und Allergene am Produkt.

## 1. Zugang wählen

Pro Installation ist **ein Dienst** aktiv. Innerhalb dieses Dienstes kannst du mehrere Modelle freigeben und in der App wechseln. Für einen ersten Versuch eignet sich das jeweils kleinere Modell. Lege beim Anbieter nach Möglichkeit ein Budget oder eine Kostenwarnung fest.

| Du hast … | Passende Vorlage | Benötigter Zugang |
| --- | --- | --- |
| Einen API-Zugang von Anthropic | [Claude direkt](ki/anthropic.env.example) | Schlüssel der [Claude Console](https://platform.claude.com/) |
| Ein Claude-Code-Gateway mit Messages API | [Claude über Gateway](ki/claude-gateway.env.example) | Gateway-Adresse, Dienstschlüssel und freigegebene Modell-IDs |
| Eine OpenAI-API oder einen kompatiblen Server | [OpenAI und kompatible Server](ki/openai.env.example) | [OpenAI-Projektschlüssel](https://platform.openai.com/api-keys) oder Zugang des Serverbetreibers |

**Ein Chat-Abo allein genügt nicht.** BudgetSaver verwendet eine HTTP-API. Die Anmeldung in ChatGPT, Claude oder der Claude-Code-CLI richtet keinen API-Zugang in BudgetSaver ein. Verwende nur Schlüssel, die der Anbieter für diese Anwendung ausstellt. Browser-Cookies und persönliche Anmeldetoken gehören nicht in die Konfiguration. [OpenAI erklärt die separate Abrechnung](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform).

## 2. Die sieben Werte für deinen Dienst

Wähle genau einen der folgenden Blöcke. Trage in `AI_API_KEY` den Schlüssel ohne `Bearer ` ein. Passe Modellnamen an dein Konto an. `AI_MODEL` ist das Standardmodell. `AI_MODELS` enthält weitere erlaubte IDs, getrennt durch Kommas. Ein leeres Feld für weitere Modelle ist zulässig. BudgetSaver lädt keine Modellliste vom Anbieter.

### Anthropic direkt

```dotenv
AI_PROVIDER=anthropic
AI_AUTH_MODE=auto
AI_BASE_URL=https://api.anthropic.com/v1
AI_API_KEY=
AI_MODEL=claude-haiku-4-5
AI_MODELS=claude-sonnet-4-6,claude-opus-4-6
AI_EMBED_MODEL=
```

Die App sendet `POST /v1/messages` mit `x-api-key` und `anthropic-version: 2023-06-01`. `auto` wählt bei Anthropic den Header `x-api-key`. Die Suche nutzt bei Claude ausschliesslich Textnachrichten. Eine Angabe für `AI_EMBED_MODEL` wird ignoriert. Siehe [Messages API](https://platform.claude.com/docs/en/api/messages/create), [Claude-Modelle](https://platform.claude.com/docs/en/models/overview) und [Embeddings](https://platform.claude.com/docs/en/build-with-claude/embeddings).

### Claude über ein Gateway

```dotenv
AI_PROVIDER=anthropic
AI_AUTH_MODE=bearer
AI_BASE_URL=https://gateway.example.ch/claude
AI_API_KEY=
AI_MODEL=claude-haiku-4-5
AI_MODELS=claude-sonnet-4-6
AI_EMBED_MODEL=
```

Ersetze zuerst die Beispieladresse und die Modell-IDs. Setze den Schlüssel erst ein, nachdem du die Zieladresse geprüft hast. Für ein [Gateway wie bei Claude Code](https://code.claude.com/docs/en/llm-gateway-connect#set-the-credential-variable) gelten folgende Zuordnungen.

| Einstellung am Gateway | Wert in BudgetSaver |
| --- | --- |
| `ANTHROPIC_BASE_URL` | Adresse in `AI_BASE_URL` übernehmen. Beim Beispiel lautet das Ziel `https://gateway.example.ch/claude/v1/messages`. Ein vorhandenes `/v1` oder `/v1/messages` wird nur einmal verwendet. |
| Zugang über `ANTHROPIC_AUTH_TOKEN` | Dienst-Token in `AI_API_KEY`, dazu `AI_AUTH_MODE=bearer`. Gesendet wird `Authorization: Bearer …`. |
| Zugang über `ANTHROPIC_API_KEY` | Dienstschlüssel in `AI_API_KEY`, dazu `AI_AUTH_MODE=x-api-key` oder `auto`. Gesendet wird nur der Schlüssel im Header `x-api-key`. |

Verwende genau eine Anmeldeart. BudgetSaver liest keine lokalen Claude-Code-Einstellungen. Das Gateway muss Messages mit Systemanweisung annehmen und eine vollständige Textantwort mit `stop_reason=end_turn` zurückgeben. Bietet es ausschliesslich Chat Completions an, verwende die folgende Variante.

### OpenAI oder ein kompatibler Dienst

```dotenv
AI_PROVIDER=openai
AI_AUTH_MODE=auto
AI_BASE_URL=https://api.openai.com/v1
AI_API_KEY=
AI_MODEL=gpt-5.4-nano
AI_MODELS=gpt-5.4-mini,gpt-5.4
AI_EMBED_MODEL=text-embedding-3-small
```

`auto` verwendet hier einen Bearer-Schlüssel. BudgetSaver ergänzt `/chat/completions` zur Basisadresse. Der Anbieter muss [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) mit JSON im Nachrichtentext unterstützen. Ein reiner Responses-Endpunkt reicht dafür nicht aus. [Informationen zum Standardmodell](https://developers.openai.com/api/docs/models/gpt-5.4-nano).

Du kannst die OpenAI-kompatible Schnittstelle des [Archivist-Scanners](https://github.com/DrunkenHusky/Archivist-Supreme/blob/main/backend/scanner.py) verwenden. Übernimm `LLM_BASE_URL` inklusive Versionspfad als `AI_BASE_URL`, `LLM_MODEL_NAME` als `AI_MODEL` und trage passende weitere Modelle oder `AI_MODELS=` ein. BudgetSaver liest die Archivist-Konfiguration nicht selbst ein.

**Optionale Vektorsuche.** Setze `AI_EMBED_MODEL=` für einen Anbieter ohne `/embeddings` oder wenn du Zusatzkosten vermeiden möchtest. Ohne die Variable ist nur bei der offiziellen OpenAI-Adresse `text-embedding-3-small` voreingestellt. Ein leerer Wert deaktiviert die Zusatzabfragen ausdrücklich. Pro Anfrage werden bis zu 64 Texte gebündelt.

## 3. Auf der Synology einrichten

1. Für eine neue Installation richte zuerst das [Synology-Projekt samt HTTPS](../README.md) ein. Bei einem Anbieterwechsel schalte **KI-Produktsuche** in der App aus und speichere. Das verhindert, dass die neue Verbindung gleich beim ersten Aufruf offene Artikel verarbeitet.
2. Öffne im bestehenden Projekt die [docker-compose.yml](../docker-compose.yml). Ältere Versionen enthalten nur fünf KI-Einstellungen. Übernimm alle sieben `AI_*`-Zeilen aus dem Bereich `services → rappen → environment` der aktuellen Projektdatei. Behalte die bisherige Adresse `RAPPEN_URL`, den Port, die Orbit-Einstellungen und das Volume `budgetsaver-data`.
3. Ergänze die private Datei `.env` neben der Compose-Datei um **einen** ausgefüllten Block. Lege sie bei Bedarf als Textdatei ohne Endung an. Ersetze bisherige KI-Zeilen und den alten Schlüssel. Erhalte alle anderen Einträge. Bei Sonderzeichen wie einem Dollarzeichen verwende in der Datei einfache Anführungszeichen um den Schlüssel. Gib die Datei nur den NAS-Administratoren und halte sie aus Git, Screenshots und Support-Protokollen heraus.
4. Verwaltest du das Projekt in **Container Manager → Projekt**, aktualisiere das Image und erstelle den Container im bisherigen Projekt mit der neuen Konfiguration neu. Prüfe, dass die Projektumgebung die Werte aus `.env` übernimmt. Bei einer Einrichtung per SSH verwende im Projektordner die folgenden Befehle. Passe den Pfad an dein Volume an.

```sh
cd /volume1/docker/budgetsaver
sudo chmod 600 .env
sudo docker compose config --quiet
sudo docker compose pull rappen
sudo docker compose up -d --force-recreate rappen
sudo docker compose ps
```

Warte auf den Status `healthy`. Bei einem Fehler in der Konfigurationsprüfung korrigiere die Datei vor dem nächsten Befehl. `config --quiet` prüft die Syntax ohne Ausgabe der Schlüssel. Ein einfacher Neustart übernimmt geänderte Umgebungsvariablen nicht. Das Datenvolume bleibt beim Neuerstellen erhalten.

## 4. Verbindung prüfen und Modell wechseln

1. Melde dich an und öffne **Einstellungen → Produktsuche & Haushalt**. Prüfe den angezeigten Anbieter und Host. Lass die KI-Suche zunächst ausgeschaltet.
2. Wähle unter **Modell** eine freigegebene ID. Öffne **KI-Dienst testen oder wechseln** und tippe auf **Modell testen**. Ein einzelner, möglicherweise kostenpflichtiger Aufruf sendet den festen Testinhalt `{"test":"API"}` und erwartet `{"ok":true}`. Er enthält keine Einkaufsdaten und prüft keine Embeddings. Das Öffnen des Dialogs allein startet keinen Test.
3. Bei Erfolg erscheint der Modellname mit einer Bestätigung. Aktiviere **KI-Produktsuche** und tippe auf **Speichern**. Probiere beispielsweise «Gschwellti» aus. Ob das Modell passende Kartoffeln findet, hängt vom Modell und vom Katalog ab.
4. Zum Wechseln wähle ein anderes Modell und speichere. **Standard** folgt dem Wert von `AI_MODEL`. Die Änderung gilt für den Haushalt und braucht keinen Neustart. Bei einem neuen Dienst, Schlüssel oder zusätzlichen Modell-IDs aktualisiere die Umgebung gemäss Abschnitt 3.

**Wichtig beim Update.** Die Freigabe ist an Protokoll und Zieladresse gebunden. Nach einem Wechsel und beim ersten Update von einer Version ohne diese Bindung musst du die KI-Suche einmal erneut aktivieren. Deine übrigen Vorlieben bleiben erhalten.

## Daten und Fehlersuche

Bei aktiver Suche können die ersten 40 verschiedenen offenen Artikel der angezeigten Liste, auch aus Orbit, sowie öffentliche Produkttitel an den Dienst gehen. Schreibe keine persönlichen Angaben in Artikelnamen. Ein Suchvorgang kann mehrere Anfragen auslösen. BudgetSaver speichert Ergebnisse lokal getrennt nach Protokoll, Adresse und Modell. Die [Belegverarbeitung](Dokumente.md) ist separat. Dieser Anschluss für die Produktsuche überträgt keine Bonbilder oder PDFs.

| Beobachtung | Prüfung |
| --- | --- |
| Die Auswahl fehlt | Prüfe die sieben Projektvariablen, den Schlüssel, die URL und das Standardmodell. Erstelle den Container neu. |
| Zugriff abgelehnt (401 oder 403) | Prüfe Schlüssel, Dienstberechtigung und Header. Entferne ein manuell vorangestelltes `Bearer `. |
| Ziel oder Modell fehlt (404) | Prüfe Versionspfad und die vollständige, beim Anbieter freigegebene Modell-ID. |
| Anfragelimit (429) | Prüfe Kontingent und Ausgabenlimit. Warte vor dem nächsten Test. |
| Keine gültige Antwort | Das Modell muss ein einzelnes JSON-Objekt als Text liefern. Abgebrochene Antworten oder Werkzeugaufrufe sind unzulässig. |

Die lokale Suche bleibt bei Ausfällen verfügbar. Bei Fehlern der automatischen Modellabfrage pausiert die betroffene Suche für 120 Sekunden. Es erfolgt kein automatischer Wechsel zu einem anderen Anbieter. Ein erfolgreicher manueller Test hebt die Pause für genau dieses Modell auf.

Externe Dienste erfordern HTTPS und einen Schlüssel. Die App folgt keinen Umleitungen. HTTP ist für private IP-Adressen, Loopback und `localhost` zugelassen. Nutze unverschlüsseltes HTTP nur in einem vertrauenswürdigen Netz. `localhost` im Docker-Container bezeichnet den Container selbst.

## Ohne API-Kosten nachprüfen

Im Quellverzeichnis mit installierten Entwicklungs- und QA-Abhängigkeiten sowie Chromium laufen diese Tests mit simulierten Anbietern. Die mobilen Tests starten die Anwendung mit temporären Konten und lokalen HTTP-Servern. Sie prüfen unter anderem Verbindungstest, Suche, Modellwechsel, Filter und Deaktivierung.

```sh
python -m pytest -q tests/test_ai_provider.py tests/test_smart_api.py
python qa/smart_touch.py --width 360 --out /tmp/budgetsaver-ki-360
python qa/smart_touch.py --width 412 --out /tmp/budgetsaver-ki-412
```
