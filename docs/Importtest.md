# Importtest vom 26. Dezember 2026

Ausgangspunkt war Commit `0a6777f`. Für jeden Durchgang wurde ein neues lokales Testkonto mit eigener SQLite-Datenbank verwendet. Die Bilder gingen im Originalformat als Multipart-Dateien an `/api/extract`. Für die Prüfung waren die optionale KI und der Hintergrundabruf ausgeschaltet.

## Öffentliche Testbilder

Alle Beispiele sind synthetisch. Die folgenden Zahlen beschreiben nur diese Stichprobe.

- [receipt-extract](https://github.com/Tobjoe/receipt-extract/tree/8d2ebf81c17955504c62dfb99bc71863b2c6db44/data/golden) enthält kleine PNGs mit englischen Artikelbezeichnungen. Bei Migros (easy_2), Denner (easy_4) und Coop Pronto (hard_2) stimmen nach der Änderung alle sechs Artikel mit Namen, Stückzahl und Betrag mit den Referenzdateien überein. Vorher war keine Zeile vollständig richtig. Auch Kaufdatum, Händler und Bonbetrag stimmen. Fehlende Packungsgewichte verhindern belastbare Preisvergleiche. Das Café Bern (easy_1) bleibt ohne Zuordnung zu einer Kette.
- [BelegBench v3-ch](https://huggingface.co/datasets/keyvan-ai/belegbench/viewer/v3-ch/test) enthält komplexere Bons fiktiver Geschäfte. Für jede Datei sind die positiven Zeilenbeträge in Rappen mit den Sollwerten abgeglichen. Ein Betrag zählt höchstens so oft, wie er pro Datei in der Referenz vorkommt. Das prüft weder die Zuordnung zum richtigen Produkt noch Gewichte, Namen oder die vollständige Rechnung. Die vier Rabattzeilen sind von dieser Metrik ausgenommen. Die Tabelle verwendet die deutschen und englischen Tesseract-Sprachdaten aus dem Docker-Image. Fiktive Läden wurden keiner realen Kette zugeordnet.

| Datensatzzeile | Soll | Treffer vorher | Treffer nachher | Zusätzliche Beträge nachher |
| --- | ---: | ---: | ---: | ---: |
| 35 | 15 | 14 | 15 | 0 |
| 417 | 19 | 15 | 16 | 0 |
| 429 | 6 | 5 | 6 | 0 |
| 454 | 13 | 13 | 13 | 0 |
| 493 | 24 | 20 | 22 | 0 |
| 719 | 22 | 4 | 17 | 3 |
| 751 | 12 | 6 | 12 | 0 |
| **Summe** | **111** | **77** | **101** | **3** |

Vorher gab es 18 zusätzliche Beträge, unter anderem Rückgeld und Steuerzeilen. Beim ersten lokalen Durchgang mit ausschliesslich englischen Sprachdaten waren es 83 Treffer und 19 zusätzliche Beträge. Bei Foto 719 wurden drei Beträge weiterhin falsch gelesen. Auch 417 und 493 haben Lücken. Prüfe die Zeilen im Original, bevor du Beträge für den Coach freigibst.

## Listen und Vergleich

Vier Zutatenlisten wurden aus den öffentlichen Rezepttabellen von Swissmilk als Textdateien mit einer Zeile je Zutat eingelesen, geprüft und jeweils separat über `/api/items/import` übernommen. Bei höchstens zwei Läden fand der lokale Preisvergleich für [Kartoffelgratin](https://www.swissmilk.ch/de/rezepte-kochideen/rezepte/LM_div_0812_03/kartoffelgratin/) 9 von 9, [Pancakes](https://www.swissmilk.ch/de/rezepte-kochideen/rezepte/SM2017_DIVE_05/pancakes/) 6 von 8, [Mailänderli](https://www.swissmilk.ch/de/rezepte-kochideen/rezepte/LM199906_47_MEN906B046C/mailaenderli/) 6 von 10 und [Kürbissuppe](https://www.swissmilk.ch/de/rezepte-kochideen/rezepte/LM201010_45/kuerbissuppe/) 10 von 11 Positionen. Die Ergebnisse rechnen mit ganzen Packungen. Fehlende Artikel ergeben Teilbeträge.

Sechs weitere Textbons verwendeten Produktnamen, Mengen und Preise aus einem lokalen Katalog mit 3’560 Webpreisen von Migros, Coop, ALDI, Denner, Lidl und OTTO’S. Je Artikel wurde ein Angebot aus der Mitte der nach Kosten sortierten Auswahl verwendet. Kleine Sortimente wurden für den Test auf fünf Positionen ergänzt. Die Bons enthielten eine getrennte Mengenspalte. Vorher stimmten Menge, Einheit und Zeilenpreis bei 104 von 108, nachher bei allen 108 Positionen. Die bestätigten Zeilen wurden über `/api/imports` gespeichert, mit `/api/coach` ausgewertet und wieder entfernt. Beim Migros-Beispiel bleiben sieben statt zehn Wechsel mit zusammen CHF 23.30 möglichem Preisunterschied. Der Vergleich schliesst unter anderem rote statt grüner Linsen und andere Eiergrössen aus.

Die [Familienliste](../qa/family.json) umfasst 30 Positionen. Derselbe Preisstand, maximal zwei Läden und keine Fahrtkosten ergaben CHF 110.41 anstelle von CHF 118.16. Geänderte Kataloge, unterschiedliche Filialpreise oder Haushaltspräferenzen können zu anderen Ergebnissen führen.

## Automatisierte Prüfung

`python -m pytest -q` prüft die Berechnungen, das Einlesen, den Zugriffsschutz und die Trennung der Listen. Mit den Abhängigkeiten aus `qa/requirements.txt`, lokalem Chromium, Tesseract und Poppler testet `python qa/documents_touch.py` den Upload, Korrekturen, Abweichungen, den Preisverlauf und die Listenübernahme bei 360 und 412 CSS-Pixeln. Der Test erzeugt seine eigenen Dateien. CI braucht keinen Zugriff auf die externen Beispielbilder oder auf private Belege.
