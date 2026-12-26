# Wo lässt sich beim nächsten Einkauf sparen?

Der Coach vergleicht bestätigte Kassenbons eines Kalendermonats mit heutigen Angeboten, früheren Preisen und eigenen Zielen. Der Monat des letzten Imports lässt sich im Auswahldialog wechseln. Die Preisberechnungen laufen im BudgetSaver-Container. Das Öffnen der Berichte löst keine Modellanfragen, Bestellungen oder Änderungen in Orbit aus.

## Einen Einkauf prüfen und Monate vergleichen

1. Unter **Belege** einen gespeicherten Bon öffnen und **Diesen Bon auswerten** wählen. Die Auswertung enthält die bezahlten Zeilen, die acht Warengruppen und die Spartipps dieses Einkaufs. Weicht die erfasste Summe vom gespeicherten Bonbetrag ab, wird die Differenz angezeigt.
2. Über **Ausgaben** eine Kategorie antippen. Jede Zeile zeigt die Zuordnung. Eine Änderung gilt im ganzen Haushalt für denselben Artikelnamen beim selben Händler, auch rückwirkend und auf künftigen Bons. Mit **Automatisch** lässt sich die eigene Zuordnung entfernen. Sie bleibt unabhängig von einzelnen Importen gespeichert.
3. **Ganzen Monat anzeigen** fasst alle bestätigten Bons des Monats zusammen. Die Balken zeigen den Anteil der Kategorie an diesen Ausgaben. Monatsziele und der Vergleich zum Vormonat beziehen sich auf die Monatsansicht.
4. Unter **Verlauf** eine Kategorie und eine Säule auswählen. Der Verlauf enthält immer die letzten sechs Kalendermonate bis zum ausgewählten Monat und alle Bons dieser Monate. Ein Strich bedeutet, dass Belege fehlen. Null bedeutet, dass Bons erfasst wurden, aber diese Kategorie fehlte. Ein Stern kennzeichnet eine Abweichung vom Bonbetrag.

Die Chat-App erhält über `shopping_coach(month="JJJJ-MM")` dieselben Zahlen in Rappen. Für einen einzelnen Einkauf zusätzlich die gewünschte ID aus `baskets` als `batch` angeben. In der Antwort beschreibt `trend` ganze Monate, `incomplete` zählt abweichende Bons in der Auswahl.

## Ausgaben einordnen

- Die App zählt die bezahlte Summe jeder erfassten Bonzeile genau einmal pro Import. Prospekte und offene Einkaufslisten zählen nicht als Ausgaben. Gleiches Datum, gleicher Laden und identische Bonpositionen ergeben eine Warnung. Lösche einen versehentlich doppelt importierten Bon unter **Belege**. Der Coach zieht ihn nicht eigenmächtig ab.
- Der Coach ordnet die Zeilen anhand deutscher Produktnamen acht Kategorien zu. Stark gekürzte Bezeichnungen landen teilweise unter **Sonstiges**. Korrigiere Produkt, Gesamtmenge und Zeilenpreis schon beim Import. Rabatte für den gesamten Einkauf müssen in den Zeilen berücksichtigt sein.
- Unter **Budgetziele setzen** kannst du ein Monatsbudget und davon unabhängige Ziele für einzelne Kategorien speichern. Sie gelten für alle Monate und Benutzer des Haushalts. 0 entfernt ein Ziel. Für laufende Monate vergleicht die App die erfassten Ausgaben mit dem Anteil bis zum heutigen Tag. Beim Vormonat zählt der gleiche Zeitraum, bei abgeschlossenen Monaten der ganze Monat.
- Beispiel für einen Monat mit 30 Tagen und einem Gemüseziel von CHF 90. Nach 10 Tagen beträgt der zeitanteilige Wert CHF 30. Sind CHF 18 erfasst, liegt der Haushalt CHF 12 darunter. Das ist keine Aussage über die verzehrte Menge, die Ernährung oder den Bedarf. Ohne Ziel zeigt die App stattdessen vorhandene Vergleichswerte aus dem Vormonat. Es gibt keinen automatischen Mindestkonsum.
- Die [Budgetberatung Schweiz](https://budgetberatung.ch/budget-umsetzen) schlägt für die Wochenplanung das Monatsbudget geteilt durch 4,3 vor. [Budgetbeispiele](https://budgetberatung.ch/budgetbeispiele) ersetzen keine Haushaltsrechnung. Deshalb gibt es keine festen Vorgaben für eine vierköpfige Familie.

## Konkrete Spartipps

1. **Im gleichen Laden günstiger.** Pro Produkttitel, Menge, Einheit und Laden zählt der letzte Bon im ausgewählten Monat. Für einen Austausch müssen Produktgruppe, erkannte Merkmale und Masseinheit passen. 2,5 l Bedarf bedeuten zum Beispiel drei ganze Literpackungen. Es zählen der tatsächliche Preis dieser Packungen und höchstens 50 % zusätzliche Menge. Angebote mit fehlender Eignung, abgelaufenen Aktionen oder unerfüllten Bedingungen fallen weg. Ausschlüsse aus dem Haushaltsprofil haben Vorrang. Die [Stiftung für Konsumentenschutz](https://www.konsumentenschutz.ch/online-ratgeber/so-muessen-preise-im-laden-und-online-angegeben-werden/) erläutert Grundpreise und verschiedene Bezugspreise für Rabatte.
2. **Über dem früheren Preis.** Für einen gleich benannten Artikel im gleichen Laden vergleicht die App CHF pro Liter oder Kilogramm mit dem Median der erfassten Tagesbestpreise der 90 Tage vor dem Bon. Sie braucht mindestens drei verschiedene Beobachtungstage. Ab 15 % Aufpreis gibt es einen Hinweis. Dieser Grenzwert ist eine Entscheidung für diese App.
3. **Ausserhalb der Schweizer Saison.** Der [Kalender für 36 Arten](Saison.md) unterscheidet Ernte und Lagerware. Die App prüft den Kaufmonat und gibt Anregungen für andere Gemüse- und Fruchtarten. Gibt es heute einen günstigeren Treffer für mindestens das gleiche Gewicht im selben Laden, steht der Preis dabei. Der Vergleich mit einer anderen Frucht belegt keinen saisonbedingten Aufpreis. Ein saisonaler Wechsel erfolgt nie automatisch.
4. **Vorrat prüfen.** Für offene Artikel vergleicht die App die letzten sieben Tage mit der Einkaufsliste. Eine schon gekaufte Produktgruppe löst die Bitte aus, den Vorrat zu prüfen. Enthalten die Packungen mindestens 20 % mehr als gewünscht, erscheint die Mehrmenge. Diese Grenzen sind Faustregeln des Coachs. [foodwaste.ch](https://foodwaste.ch/wissen/5-schritte-gegen-food-waste/) und [Save Food](https://www.savefood.ch/de/das-kannst-du-tun/einkaufsplanung.html) empfehlen, Vorräte und den tatsächlichen Bedarf bei Grosspackungen zu berücksichtigen.

Angebote sind Momentaufnahmen aus den verfügbaren Sortimenten. Coop-Onlinepreise dienen für Filialen als Näherung. Angebot, Packung, Qualität, Herkunft, Zutaten und Lagerbestand vor dem Kauf kontrollieren. Vergleichbare Titel garantieren keine identische Zusammensetzung oder Allergieverträglichkeit. Die App addiert die einzelnen Unterschiede nicht zu einer angeblich bereits erzielten Ersparnis.

## Sparmöglichkeiten nach Kategorie

Die Rangliste für passende Alternativen summiert die Differenzen pro Kategorie. Sie zeigt, wie viel der nächste Kauf der verglichenen Mengen beim gleichen Händler heute weniger kosten könnte. Ein Tipp zählt einmal für den letzten Einkauf desselben Produkts in derselben Menge. Oben in der Rangliste kann daher eine andere Kategorie stehen als bei den Ausgaben. Antippen öffnet die passenden Tipps.

## Sechs Läden im Vergleich

Öffne **Coach → Läden** und tippe auf einen Händler, um die jeweiligen Artikel, Grundpreise und Quellen zu sehen. Die Rechnung deckt den Bedarf mit ganzen Packungen. Identische Zeilen mit derselben Einheit werden pro Bon zusammengezählt. Verschiedene Einkaufstage und verschiedene Bons bleiben getrennt. Bei einem einzelnen Bon gibt es zwei Preisstände.

- Standardmässig gelten die aktuell gültigen Katalog- und Prospektpreise. Für Coop und Migros nutzt der Abruf freie Plätze nach den offenen Listeneinträgen für wechselnde Standardprodukte. Bontexte werden dafür nie an Händler geschickt. Die Kataloge sind unvollständig.
- **Preise vom Einkaufstag** zeigt nur Angebote, die an diesem Tag erfasst wurden oder bereits vorher mit passender Gültigkeit vorlagen. Spätere Daten ergänzen fehlende Preise nicht rückwirkend. Der Schalter bezieht sich allein auf diesen Abschnitt.

Vergleiche jeden **Teilbetrag** mit dem Betrag für dieselben Bonzeilen. Ein fehlender Preis bleibt offen. Bei einem gemeinsamen Teilkorb aller sechs Läden erscheinen dessen Preise separat. Eine Rangfolge setzt mindestens zwei vollständige Körbe und widerspruchsfreie Bonsummen voraus. Grundlage sind Warenpreise ohne Fahrt, Lieferung oder Zeitaufwand.

- **Hier hast du gut eingekauft** zeigt Positionen, bei denen sowohl der bezahlte Betrag als auch der Grundpreis mindestens so gut wie die Vergleichsangebote aus mindestens zwei Läden sind. Bereits verrechnete, erkannte Einzelrabatte sind im Bonpreis enthalten.
- **Günstigere Eigenmarken** zeigt pro Artikel die günstigste andere erkannte Handelsmarke mit Preisvorteil. Die Zuordnung erfordert einen passenden Namen und Händler. Eine fehlende Kennzeichnung bedeutet keine Aussage über den Hersteller.
- **Auch andere Varianten einrechnen** erlaubt bei der Korbrechnung zusätzlich abweichende Produkte aus 67 Gruppen. Der Coach prüft Menge und erkennbare Merkmale. Bis zur doppelten Einkaufsmenge ist bei Varianten möglich, im engeren Vergleich höchstens 50 % Mehrmenge. Prüfe insbesondere Abtropfgewicht, Zutaten, Qualität und Verwendungszweck.
- **Sortenwechsel im selben Laden** ersetzt pro Artikelgruppe nur einen günstigeren Kandidaten beim jeweiligen Bonhändler. Die übrigen Preise bleiben unverändert. Das Beispiel ist keine vollständige heutige Neuberechnung. Diese Wechsel sind keine automatischen Sparregeln. Preise aus den verschiedenen Szenarien können dieselbe Position betreffen und dürfen nicht addiert werden.

`receipt_comparison(month="JJJJ-MM", batch=123, historical=True, offset=0)` liefert in der Chat-App zehn Detailgruppen ab `offset`. Die ID stammt aus `shopping_coach`. Ohne `batch` wird der ganze Monat mit aktuellen Preisen verglichen. Die Felder `strict` und `flexible` trennen die beiden Rechnungen. Pro Laden gehört `subtotal` zu `paid`. Nur bei vollständiger Abdeckung gibt es `total`. `switches` berücksichtigt die Mengen aller ausgewählten Bons, die Einzelhinweise in `categories.optional` nur den letzten Kauf je Produkttitel und Menge.

## Kaufgewohnheiten und weitere Alternativen

Unter **Familie** zeigt der Coach [wiederkehrende Aktionen, Zielpreise, Vorrat und Kaufgewohnheiten](CoachVerlauf.md). Unter **KI** kannst du den [Vergleich anderer Produktarten](CoachKI.md) mit dem [konfigurierten Dienst](KI-Anbieter.md) einzeln anfordern. Diese Funktion sendet allgemeine Produktbegriffe. Beim separaten KI-Import von Dokumenten gelten die Übertragungshinweise des Imports.

Im Abschnitt **Wie viel brauchst du wirklich?** lässt sich für mehrfach gekaufte Positionen jeweils eine weniger durchrechnen. Das ist nur sinnvoll, wenn der Vorrat reicht. Die Beispiele können sich überschneiden und dürfen nicht zusammengezählt werden.

## Sparregeln

**Sparregel speichern** bestätigt den gezeigten Wechsel für den betreffenden Laden und den ursprünglichen Produkttitel oder die allgemeine Produktgruppe. Der Coach prüft beim Speichern nochmals Angebot und Betrag. Im Einkaufsplan, bei der Lieferung und über MCP prüft er die aktuellen Preise neu. Der Ersatz muss für die damalige Menge innerhalb des akzeptierten Betrags bleiben. Eine gleichwertige günstigere Wahl für die tatsächliche Listenmenge hat Vorrang. Die Regel verändert weder die Listeneinträge noch den Warenkorb beim Händler.

Die Regel bezieht sich auf den heutigen Ersatzpreis. Bei 2 l für CHF 6 und einer Alternative für 2 × CHF 1.50 gilt die Grenze von CHF 3 für 2 l. Kostet die Alternative später mehr, setzt die Regel aus. Allgemeine Suchbegriffe wie «Vollmilch» können das Produkt weiterhin über den normalen Preisvergleich finden. Unter **Deine Sparregeln** lässt sich ein Wechsel rückgängig machen. Beim Löschen des Quellbons entfällt die zugehörige Regel ebenfalls.

Die Schweizer Informationsseiten wurden am 26.12.2026 geprüft. Der Coach ruft sie für die Bonanalyse nicht auf.
