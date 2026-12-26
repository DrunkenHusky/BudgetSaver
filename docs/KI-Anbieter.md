# KI für die Produktsuche einrichten

Die Produktsuche funktioniert auch ohne KI. Wenn du die KI-Suche aktivierst, kann ein Modell ähnliche Produkttitel erkennen und mögliche Ersatzprodukte vorschlagen. Die Preise stammen weiterhin aus dem Katalog. Prüfe besonders Allergene, Packungsgrössen und die Zubereitungsart selbst.

## 1. Dienst auf dem Server einrichten

Bei Docker Compose gehören die Werte in die geschützte `.env` neben der Compose-Datei. Bei einem direkten Python-Start kannst du dieselben Variablen in der Umgebung des App-Prozesses setzen. Halte die Datei aus Git, öffentlichen Freigaben und Support-Protokollen heraus.

Für OpenAI kannst du mit diesen Werten beginnen. Setze `AI_API_KEY` auf dem Server auf deinen eigenen, für das Projekt vorgesehenen Schlüssel. Das leere Feld im Beispiel lässt die externe KI ausgeschaltet.

```dotenv
AI_BASE_URL=https://api.openai.com/v1
AI_API_KEY=
AI_MODEL=gpt-4.1-mini
AI_MODELS=gpt-4.1-nano,gpt-4.1
AI_EMBED_MODEL=text-embedding-3-small
```

| Variable | Bedeutung |
| --- | --- |
| `AI_BASE_URL` | Basis-URL des Anbieters inklusive API-Pfad. Standard ist `https://api.openai.com/v1`. |
| `AI_API_KEY` | Geht als Bearer-Schlüssel ausschliesslich an die konfigurierte API. Externe Dienste erfordern HTTPS und einen Schlüssel. |
| `AI_MODEL` | Standardmodell für die Suche. Ohne Angabe gilt `gpt-4.1-mini`. |
| `AI_MODELS` | Weitere erlaubte Modell-IDs, durch Kommas getrennt. Das Standardmodell steht immer zur Auswahl. |
| `AI_EMBED_MODEL` | Optionales Modell für die Ähnlichkeitssuche. Bei fehlender Variable wird nur für die OpenAI-Standardadresse `text-embedding-3-small` verwendet. Mit `AI_EMBED_MODEL=` schaltest du diese Zusatzabfragen aus. |

Nach Änderungen an der Serverkonfiguration den App-Prozess neu starten oder den Container mit der geänderten Umgebung neu erstellen. Im Compose-Projektverzeichnis genügt dafür `docker compose up -d --force-recreate rappen`.

## 2. Modell im Haushalt wählen

Öffne **Produktsuche & Haushalt**, aktiviere **KI-Produktsuche**, wähle das Modell und speichere. Du kannst zwischen den freigegebenen Modellen ohne Neustart wechseln. **Standard** folgt der Servereinstellung `AI_MODEL`. Der angezeigte Host und die Modellliste stammen aus der Konfiguration. Rappen führt dafür keinen kostenpflichtigen Testaufruf aus.

Für einen ersten Vergleich eignen sich einfache Suchbegriffe wie «Rüebli» und «Joghurt Nature». Ein Anbieter kann bereits für diesen Vergleich Gebühren erheben. Prüfe vorher seine Tarife und richte bei Bedarf ein Ausgabenlimit ein. Wenn du die Suche ohne externe KI fortsetzen möchtest, schalte **KI-Produktsuche** wieder aus.

## Anderen Anbieter verwenden

[Archivist-Supreme](https://github.com/DrunkenHusky/Archivist-Supreme) verwendet in seinem [Scanner](https://github.com/DrunkenHusky/Archivist-Supreme/blob/main/backend/scanner.py) ebenfalls eine OpenAI-kompatible API. Du kannst dieselbe Modell-API verwenden, sofern sie Textantworten in JSON unterstützt. Verwende dafür die Basis-URL, die dort `LLM_BASE_URL` heisst, und eine passende Modell-ID wie in `LLM_MODEL_NAME`. Rappen liest keine Archivist-Konfigurationsdateien. Hinterlege für einen externen Anbieter einen eigenen Schlüssel.

Der Dienst muss `POST /chat/completions` relativ zur Basis-URL anbieten und ein JSON-Objekt als Nachricht zurückgeben. Rappen ergänzt den Pfad selbst. Für die optionale Vektorsuche braucht derselbe Anbieter zusätzlich `POST /embeddings`. Fehlt diese Funktion, lasse `AI_EMBED_MODEL` leer. Trage nur Modell-IDs ein, die dein Anbieter für das Konto freigegeben hat.

Die folgenden Beispielwerte gelten für einen OpenAI-kompatiblen Modellserver im Heimnetz mit lokal installiertem Modell.

```dotenv
AI_BASE_URL=http://192.168.1.50:11434/v1
AI_API_KEY=
AI_MODEL=gemma3:4b
AI_MODELS=
AI_EMBED_MODEL=
```

Ersetze die Beispieladresse und Modell-ID durch die deines Servers. HTTP ist nur für explizite private IP-Adressen, Loopback und `localhost` zugelassen. In einem Container verweist `localhost` auf den Container selbst. HTTP überträgt Anfragen unverschlüsselt. Verwende es nur in einem vertrauenswürdigen Netz und entferne beim Wechsel zu einem lokalen Dienst den bisherigen Cloud-Schlüssel.

## Daten und Fehler

Die KI-Suche übermittelt Suchbegriffe und öffentliche Produkttitel. Vermeide persönliche Angaben in den Artikelnamen. Für einen Vergleich können mehrere Anfragen anfallen. Die Vektorsuche bündelt höchstens 64 Texte pro Anfrage. Rappen speichert Ergebnisse lokal getrennt nach Anbieter und Modell zwischen. Belege und Fotos werden über diese Schnittstelle zur Produktsuche nicht gesendet. Für den Belegimport gilt die [separate Anleitung](Dokumente.md).

Wenn der Dienst nicht erreichbar ist, das Modell keine gültige JSON-Antwort liefert oder das Kontingent erschöpft ist, bleibt die normale Suche nutzbar. Prüfe die Basis-URL, den Schlüssel und die genaue Schreibweise der Modell-IDs. Die API-Adresse muss direkt erreichbar sein. Rappen folgt keinen Weiterleitungen und verwendet keine Proxy-Einstellungen aus der Prozessumgebung.

Mit `python -m pytest tests/test_ai_provider.py -q` kannst du den Adapter ohne Internet, Schlüssel und API-Kosten prüfen.
