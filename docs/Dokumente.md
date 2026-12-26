# Einkaufszettel, Kassenbons und Aktionsprospekte

## Einkaufszettel ohne Preise

Wähle **Belege → Einkaufszettel** und lade eine Textdatei, ein Bild oder ein PDF hoch. Eine Zeile pro Artikel funktioniert am besten. Die Vorschau lässt sich vor dem Speichern ändern. Beispiel für eine Textdatei

```text
2 × 500 g Spaghetti
Eier 6 Stk
1½ kg Äpfel
[ ] 2 l Vollmilch
[x] Reis
```

Abgehakte Zeilen fallen weg. Ohne Einheit gilt Stück, bei Gewichtsware steht ein Stück für eine Packung. Bei Rezepten sind Küchenmasse, Alternativen und Mengenbereiche Näherungen. Bei «2 TL Backpulver» wird eine Packung vorgeschlagen. Bei «1–2» gilt die obere Menge. Prüfe, welche Vorräte schon vorhanden sind. Gleiche Zutaten in mehreren Zeilen können sonst mehrfach in den Preis eingehen.

Nach Bestätigung hängt die App die Zeilen an **Meine Liste** an und öffnet diese. Frühere Artikel bleiben erhalten. Orbit, Preisverlauf und Ausgaben bleiben unverändert. Die Vorschau arbeitet lokal. Für übernommene Artikelnamen gelten die normalen Einstellungen des Haushalts für Preisabruf und KI-Suche.

## Bon und Prospekt

Fotografiere den Bon flach und bei gleichmässigem Licht. Schneide Zahlungsdaten und Kundenkartennummern vor dem Hochladen weg. Bei Prospekten mit mehreren Spalten am besten jeweils ein Angebot oder eine Spalte mit dem zugehörigen Zeitraum ausschneiden.

1. Wähle **Kassenbon** für einen bezahlten Einkauf oder **Prospekt** für eine befristete Aktion.
2. Lade ein Foto, eine PDF-Datei oder UTF-8-Text hoch. Die Erkennung liefert einen Vorschlag.
3. Prüfe Laden, Datum, Produkte, Mengen, Preise und Bedingungen. Ein Bon über drei Packungen Butter zu je 250 g für insgesamt CHF 9.90 entspricht **750 g für CHF 9.90**. Bei einem Prospekt mit Treuerabatt muss die Kundenkarte als Bedingung angegeben sein. Entferne falsch erkannte Positionen vor dem Speichern.
4. Verwende pro Datei einen Laden und einen einzigen Aktionszeitraum. Trenne Angebote mit verschiedenen Gültigkeitsdaten.

Ein Foto kann Ziffern, Dezimaltrennzeichen und Packungseinheiten falsch wiedergeben. Werden nur Stück ausgewiesen, ist die Packungsgrösse oft unbekannt. Separat ausgewiesene Rabatte, Staffelpreise und Gutscheine erfordern besondere Aufmerksamkeit. Bei einem unklaren Beleg die Zeilen lieber einzeln erfassen.

Wenn ein Bon-Total lesbar ist, rechnet die App die erfassten Preise laufend zusammen. Eine Abweichung muss vor dem Speichern behoben oder ausdrücklich bestätigt werden. Bei zwei Summen mit einer klar gekennzeichneten Rundung bis zwei Rappen zählt der Betrag vor der Rundung. Der Coach verwendet die bestätigten Zeilen. Gutscheine und Gesamtrabatte werden nicht automatisch auf einzelne Produkte verteilt. Auch bei übereinstimmenden Summen sind Produktnamen, Anzahl und Einheit zu prüfen.

Bei langen, schmalen Bons sucht die App nach dem Papier im Foto und korrigiert die Schräglage. Bei ALDI erkennt sie unter anderem separate Gewichtszeilen, Stückpreise und unmittelbar folgende, zum Produktpreis passende Prozentrabatte. Die App zeigt die Zahl der erkannten Artikel neben der gedruckten Stückzahl an, sofern diese lesbar ist. Ein Mehrfachkauf kann eine einzige Preiszeile ergeben. Das aufgedruckte Total lässt sich in der Vorschau ergänzen oder korrigieren. Nach dem Speichern ist ein abweichender Bon im [Einkaufscoach](Einkaufscoach.md) gekennzeichnet.

Bei ALDI ergänzt die Vorschau einzelne abgekürzte Produktnamen oder Packungsgrössen, wenn Artikelnummer, Beschreibung und Preis zu einem eindeutigen aktuellen Angebot im lokalen Katalog passen. Bereits erkannte Gewichte und Volumina müssen übereinstimmen. Solche Zeilen sind markiert. Der Bon wird dafür an keinen Händler geschickt. Die Auswertung klappt auch ohne Katalog, dann fehlen unter Umständen Vergleiche.

## Lokale Erkennung

`documents.extract` verwendet zuerst eine vorhandene PDF-Textebene. Bei Fotos sowie PDF-Seiten ohne lesbaren Preis versucht Tesseract die Texterkennung. Regeln für Schweizer Beträge, Datumsbereiche, Gewicht, Volumen, Mehrfachpackungen und Kartenrabatte liefern auch ohne Sprachmodell Vorschläge. Die Regeln sind auf deutschsprachige Dokumente abgestimmt.

Auf Debian und Ubuntu installieren die folgenden Pakete Poppler und deutsche OCR-Sprachdaten.

```sh
sudo apt-get install poppler-utils tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng
```

Falls nur englische Tesseract-Sprachdaten installiert sind, verwendet der Parser diese. Der Parser verarbeitet PDF, JPEG, PNG, WebP und UTF-8-Dateien mit der Endung `.txt`. Grenzen pro Import sind 20 MiB, 26 Megapixel pro Foto, acht PDF-Seiten, 40 000 Zeichen und 100 Positionen. Bei grösseren Prospekten mehrere Teilbereiche einzeln einlesen.

## Optionales Modell über Ollama

Das Modell läuft auf dem App-Server oder einem vertrauenswürdigen Rechner im privaten Netz. Bei einem Cloud-Server erreicht der Upload diesen Server. Wer Belege vollständig zu Hause verarbeiten will, betreibt die App und Ollama dort. Der Parser verwahrt keine Originale und speichert selbst keine Preise. Er gibt den erkannten Text samt Vorschlägen zur Prüfung an die Oberfläche zurück.

1. Installiere Ollama und lade ein lokal ausführbares Modell, z. B. mit `ollama pull gemma3:4b`. Dieser Schritt lädt Modellgewichte herunter. Für die Verarbeitung den Ollama-Dienst mit `OLLAMA_NO_CLOUD=1` betreiben.
2. Setze die folgenden Variablen vor dem App-Start in derselben Shell. Bei einem reinen Textmodell `OLLAMA_VISION=0` verwenden.
3. Starte die App neu und lies einen Testbon ein. Bei erfolgreicher Modellauswertung enthält das Feld `method` den Namen Ollama. Entferne `OLLAMA_MODEL`, um ohne Sprachmodell zu arbeiten.

```sh
export OLLAMA_MODEL=gemma3:4b
export OLLAMA_PORT=11434
export OLLAMA_VISION=1
```

Standard ist `127.0.0.1`. Bei Docker ist das der App-Container selbst. Für Ollama auf einem anderen Gerät kann `OLLAMA_HOST` auf eine private IPv4-Adresse gesetzt werden, etwa `192.168.1.50`. Damit werden Dokumentinhalte per HTTP an genau diesen Rechner gesendet. Nur im vertrauenswürdigen Heimnetz einsetzen. Der Parser verwendet weder Umgebungs-Proxys noch Weiterleitungen und lehnt als Cloud-Modell erkennbare Einträge ab. Der Ollama-Dienst selbst muss vertrauenswürdig und für lokalen Betrieb eingerichtet sein.

Wenn die regelbasierte Auswertung eines Bons ohne Warnung zu Laden, Datum und aufgedruckter Summe passt und auch eine erkannte Stückzahl stimmt, entfällt die Modellanfrage. Damit bleiben geprüfte Rabatte und Mengen erhalten.

Das Modell erhält maximal 12 000 Zeichen und bei eingeschalteter Bilderkennung verkleinerte Bilder ohne EXIF-Daten. Die Ausgabe wird gegen ein JSON-Schema geprüft. Bei einem Fehler oder einer ungültigen Antwort bleiben die regelbasierten Vorschläge mit einem Hinweis erhalten. Bei langen oder grafikreichen Prospekten können Positionen fehlen. Auch formal gültige Antworten können falsche Daten enthalten.

## Testen

`python -m pytest tests/test_documents.py` prüft die Extraktion mit selbst erstellten Testbelegen. Für den PDF- und OCR-Test müssen Poppler und Tesseract installiert sein. Der Ollama-Test simuliert die lokale HTTP-Antwort. Er benötigt weder ein Modell noch Internetzugriff.
