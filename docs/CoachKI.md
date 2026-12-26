# Weitere Einkaufsalternativen mit KI prüfen

Die Funktion sucht auch dann nach einem Ersatz, wenn sich die Namen unterscheiden. So kann die KI etwa Hörnli für Fusilli oder Blumenkohl für Broccoli vorschlagen. Ob die andere Sorte zum geplanten Gericht passt, entscheidet der Haushalt. Die Vorschläge erzeugen keine Regel, verändern keine Einkaufsliste und fliessen nicht in eine garantierte Ersparnis ein.

## Bedienung und Datenschutz

1. Einen OpenAI- oder Anthropic-kompatiblen Dienst in der bestehenden KI-Konfiguration einrichten. Das gewählte Modell muss auf dem Server zugelassen sein.
2. Die KI im Haushaltsprofil freigeben. Die zusätzliche Prüfung im Coach jeweils ausdrücklich starten. Das Lernen aus Belegen ist dafür nicht erforderlich.
3. Produkt, verlinktes Angebot, benötigte Packungen und Betrag prüfen. Weitere Seiten werden nur auf Wunsch abgefragt.

Pro aufgerufener Seite gibt es höchstens eine Chat-Anfrage für zwölf Bonpositionen mit je bis zu zehn Alternativen. Es gibt keine automatische Wiederholung und keine Embedding-Anfragen. Jede Seite kann beim Anbieter Kosten verursachen. Ein Fehler führt zu keinem Wechsel des Dienstes oder Modells.

Die Anwendung bildet die Namen lokal auf einen festen Lebensmittelwortschatz ab. Im Datenfeld der Anfrage stehen ausschliesslich diese Bezeichnungen und laufende Nummern, beispielsweise «Fusilli» und «Hörnli». Originaltexte, Fotos, Marken, Datenbank-IDs, Laden, Belegdatum, Mengen, Preise, Links und Haushaltsprofil bleiben lokal. Die Kombination der Produktarten kann trotzdem Rückschlüsse auf das Einkaufsverhalten erlauben. Der konfigurierte Dienst erhält die Anfrage und kann sie nach seinen Bedingungen speichern.

## Was geprüft wird

- Der lokale Vergleich durchsucht aktuelle, frei erhältliche Webangebote mit Quellenlink aus derselben Ladenkette. Eine neue Preisbeobachtung für denselben Link verdrängt ältere Angebote. Filialbestand und tatsächlicher Kassenpreis können abweichen.
- Die Vorauswahl umfasst Teigwaren, Getreidebeilagen, Frühstücksflocken, Brot, Käse, Joghurt und Quark, Milch, Rahm, Fruchtsäfte, Öle, Tomatenkonserven, Obst, Gemüse sowie Salate. Unklare und bereits regulär vergleichbare Varianten fallen weg. Pro anderer Bezeichnung bleibt das günstigste geprüfte Angebot. Bei mehr als zehn Bezeichnungen kommen die zehn günstigsten in die Anfrage.
- Die benötigte Anzahl ganzer Packungen muss die gekaufte Menge abdecken und darf höchstens 50 % darüber liegen. Gewicht und Volumen werden getrennt umgerechnet. Reine Stückangaben werden ausgelassen. Die ausgewiesene Differenz vergleicht den bezahlten Zeilenbetrag mit dem heutigen Gesamtpreis für alle benötigten Packungen.
- Ausschlüsse aus dem Haushalt gelten für beide Namen. Die Prüfung erhält erkannte Merkmale wie Bio oder Vollkorn und lässt erkannte Sonderkost aus. Bei aktivierter Bio- bzw. Schweiz-Präferenz werden hier nur entsprechend gekennzeichnete Angebote berücksichtigt.
- Das Modell kann pro Position eine der vorgegebenen Nummern auswählen oder verzichten. Fremde Nummern, zusätzliche Erklärungen oder vom Modell genannte Preise werden nicht übernommen. Die Anzeige stammt aus dem lokalen Bon und dem Katalog.

**Bei Allergien immer die Packung kontrollieren.** Namen können Zutaten, Produktionsspuren, Herkunft und Verarbeitung unvollständig wiedergeben. Auch die Einordnung durch die KI kann falsch sein. Bei Unklarheit auf den Austausch verzichten.
