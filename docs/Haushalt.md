# So berücksichtigt Rappen euren Haushalt

Das Profil gilt für alle Konten der Installation. Zu Beginn sind die Vorlieben, das Lernen aus Kassenbons und die KI-Produktsuche ausgeschaltet. Ihr könnt sie unabhängig voneinander verwenden.

## Auswahl und Aufpreis

Mit **Merken** ordnest du einem Listeneintrag ein Produkt zu. Bei «Milch» kann das beispielsweise «Bio Vollmilch» sein. Für denselben Eintrag ersetzt eine neue Auswahl die bisherige. Grossschreibung, Akzente und Trennzeichen wie der Bindestrich zwischen zwei Wörtern spielen dabei keine Rolle. Die Auswahl funktioniert auch ohne Lernen und ohne KI. Unter **Gemerkte Zuordnungen** könnt ihr einzelne oder alle Zuordnungen wieder löschen.

Der **maximale Aufpreis für Vorlieben** gilt pro Artikel für die benötigten ganzen Packungen. Kostet das günstigste vergleichbare Angebot CHF 4.00, kann ein Wunschprodukt bei der Voreinstellung von 25 % bis CHF 5.00 bevorzugt werden. Oberhalb dieses Betrags entfällt der Vorzug. Ihr könnt 0 bis 100 ganze Prozent einstellen. Bei 0 % entscheiden Vorlieben nur bei gleichem Preis.

Folgende Punkte werden für passende Produkte addiert.

| Grund | Punkte |
| --- | ---: |
| Für diesen Listeneintrag gemerkt | 100 |
| Derselbe Produkttitel auf bestätigten Kassenbons bei aktiviertem Lernen | 5 pro Bon, höchstens 20 |
| Bio, Schweiz, Eigenmarke, Lieblingsmarke | je 5 pro gewählter Kategorie |

Die Kategorien beruhen auf Begriffen im Produkttitel. Rappen erkennt beispielsweise «M-Budget» und «Prix Garantie» als Eigenmarken. Die Liste ist unvollständig. Für Herkunft und Zertifizierung sind die Angaben auf der Packung massgebend.

## Ausschlüsse

Unter **Begriffe im Produkttitel ausschliessen** könnt ihr bis zu 50 Begriffe mit je höchstens 80 Zeichen eintragen, durch Kommas getrennt. Dieselben Grenzen gelten für Lieblingsmarken. Ein Ausschluss hat Vorrang vor gemerkten Produkten und anderen Vorlieben. Längere einzelne Begriffe erfassen auch zusammengesetzte Wörter. «Milch» erfasst so «Vollmilch», «Gluten» auch «glutenfrei».

**Bei Allergien immer Zutaten und Hinweise zu Spuren auf der Packung prüfen.** Der Filter wertet nur den Titel aus. Er kann Allergene übersehen, etwa wenn Haselnüsse in einem Produkt mit dem Titel «Pralinés» enthalten sind.

## Was das Lernen speichert

Bei aktiviertem Lernen wertet Rappen für jeden Vergleich die bestätigten Kassenbons der letzten 90 Kalendertage einschliesslich heute aus. Massgebend ist das Belegdatum. Mehrere identische Positionen auf demselben Bon zählen einmal. Bei gleich häufig gekauften Produkten kommen neuere zuerst. Bis zu fünf passende Namen pro Listeneintrag dienen als Hinweise, die manuelle Zuordnung steht dabei an erster Stelle. Belegpreise bleiben historische Beobachtungen.

Rappen liest die Bons direkt aus der lokalen SQLite-Datenbank. Es entsteht keine dauerhafte zweite Liste der gelernten Titel. Wenn ihr einen Bon löscht oder das Lernen ausschaltet, entfällt sein Einfluss beim nächsten Vergleich. Eine von Hand gemerkte Zuordnung bleibt bestehen. Das Ausschalten des Lernens lässt die Belege im Preisverlauf.

Das Profil und die gemerkten Zuordnungen liegen in derselben lokalen Datenbank. Die Auswertung des Haushaltsprofils braucht keine Netzwerkverbindung. Die separat aktivierbare KI-Produktsuche kann Suchbegriffe und öffentliche Produkttitel an den eingerichteten Dienst übertragen. Vermeidet persönliche Angaben in Suchbegriffen.
