# Den Online-Einkauf übertragen

Der Helfer ist optional. Auf deutschen Migros-Produktseiten kannst du pro Artikel die geplante Anzahl Packungen bestätigen. Bei Coop erhältst du eine Liste mit direkten Produktlinks und füllst den Warenkorb von Hand. Die Bestellung schliesst du immer selbst im Shop ab.

## Einrichten

1. Verwende am Computer einen Browser mit Tampermonkey oder Violentmonkey. Auf einem Galaxy S26 eignet sich Firefox für Android mit einem dort verfügbaren Userscript-Manager. Der Ablauf setzt eine solche Erweiterung voraus.
2. Öffne [warenkorb.user.js](../static/warenkorb.user.js) über deine eigene Rappen-Installation. Prüfe den Quelltext und bestätige die Installation im Userscript-Manager. Falls der Browser die Datei nur anzeigt, füge den gesamten Text im Manager als neues Skript ein und speichere es.
3. Erlaube das Skript nur auf den angegebenen Produktseiten von www.migros.ch und www.coop.ch. Öffne die erste Produktseite in einem normalen Browser-Tab. Eine bereits offene Seite einmal neu laden.

## Einen Plan übernehmen

1. Wähle in Rappen den Online-Einkauf für deine PLZ und kopiere den Plan für **einen** Shop. Kopiere nur einen selbst geprüften Plan.
2. Wähle bei Migros im Shop **Online bestellen** und den passenden Lieferort. Öffne das erste Produkt. Bei Coop öffne einen Produktlink aus Rappen.
3. Tippe unten rechts auf **Rappen**, füge den kopierten Text ein und tippe auf **Plan prüfen**. Kontrolliere PLZ, Packungen, Preis pro Packung und die übrigen Artikel unter **Einkaufsplan ansehen**. Die Summe schliesst Liefergebühren aus. Bei Wiegeartikeln kann der Endpreis abweichen.
4. Bei Migros bestätigst du jeden Artikel einzeln mit **× hinzufügen**. Nach jeder Packung wartet das Skript auf die Mengenanzeige am Produkt. Erst nach der letzten bestätigten Menge lädt es den nächsten Artikel im selben Tab. **Stopp** bricht den Vorgang ab. Bei Coop öffnest du die Links aus der Liste und fügst die Artikel selbst hinzu.
5. Prüfe im Shop den vollständigen Warenkorb, Aktionen, Lieferfenster und Gebühren. Ein Häkchen bedeutet, dass die Shopseite die erwartete Menge angezeigt hat. Die endgültige Bestätigung gibt der Shop. Lösche den Plan nach dem Einkauf.

## Falls es stoppt

- Bei falscher PLZ, abweichendem Titel oder Preis, bereits angezeigter Menge, verdecktem Knopf oder anderem Seitenaufbau kann der Helfer aussetzen. Öffne bei Bedarf den Artikel über den Plan und prüfe ihn selbst.
- Wenn sich die Menge nach einem Klick nicht eindeutig ablesen lässt, hält der Helfer an. Auch ein Neuladen löst keinen weiteren Klick aus. **Prüfe zuerst, was im Warenkorb liegt.** Ergänze fehlende Packungen von Hand. Ein neu eingefügter Plan beginnt wieder beim ersten Produkt.
- Abbrechen und Löschen entfernen keine Artikel aus dem Shop. Während eines laufenden Klicks kann noch eine Packung hinzukommen. Bei einer Zugangssperre oder fehlendem Rappen-Knopf benutze die direkten Links in Rappen. Der Helfer umgeht keine Schutzseite.

## Datenschutz und Grenzen

Das Skript liest weder Zugangsdaten noch Cookies oder die Zwischenablage. Es sendet selbst keine API-Anfragen. Öffnen und Anklicken lösen die normalen Anfragen des Shops aus. Der eingefügte Plan mit PLZ und Fortschritt liegt im Sitzungsspeicher des Shop-Tabs. Andere Skripte des betreffenden Shops können ihn lesen. Nach 20 Minuten verfällt der Plan. Auf einer offenen Produktseite wird er dann gelöscht, andernfalls beim nächsten Start des Helfers im Tab. Du kannst ihn jederzeit mit **Plan löschen** entfernen. Die Zwischenablage des Geräts bleibt unverändert.

Der Migros-Startknopf und die Preisanzeige wurden an einer geladenen Produktseite geprüft. Die anschliessenden Mengenänderungen wurden ausschliesslich mit simulierten Seiten getestet. Der Live-Shop kann andere Bedienelemente anzeigen. Für Coop lag keine verlässlich prüfbare Warenkorbsteuerung vor. Der mobile Test emuliert Touch in Chromium. Ein Test auf einem physischen S26 mit Firefox und Erweiterung steht aus.

Den lokalen Test mit installiertem Playwright und Chromium im Projektverzeichnis starten.

```sh
.venv/bin/python qa/test_cart_helper.py
```
