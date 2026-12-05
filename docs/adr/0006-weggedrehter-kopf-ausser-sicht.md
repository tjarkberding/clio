# Ein weggedrehter Kopf bleibt weggedreht, wenn er aus dem Blick gerät

Das Gesichtsmodell verliert ein weit weggedrehtes Gesicht. Am Pi machte ganz wegdrehen die Companion-Augen deshalb nie böse, obwohl es das deutlichste Abschweifen ist. Ausnahme vom Ausschlussprinzip (ADR 0001): Ist die Kopfdrehung unbekannt, während die Person anwesend ist, und war die zuletzt bekannte (geglättete) Kopfdrehung weggedreht oder zeigen mindestens zwei der letzten fünf Bilder mit Gesicht den Kopf weggedreht, gilt der Kopf weiter als weggedreht, bis wieder eine Kopfdrehung in Arbeitsrichtung vorliegt.

Die einzelnen Bilder braucht es, weil beim zügigen Drehen über die Schulter zwischen der Schwelle und dem Verlust oft nur wenige Bilder liegen und der Median über 0,5 s nicht mitkommt. Fünf statt drei, weil beim Wegdrehen auch ungedrehte Messwerte dazwischenliegen: Mit drei hing eine von vier Drehungen an 0,1 Grad (eine Aufzeichnung am Pi, 05.12.2026, eine Person).

Verworfen haben wir, jedes verlorene Gesicht zu zählen: Beim Kopfsenken zum Lesen geht es ebenfalls verloren.

Folgen: Wer zur Seite schaut und sich dann so tief über ein Blatt beugt, dass kein Gesicht erkannt wird, gilt fälschlich als abgelenkt. Wer so schnell wegdreht, dass weniger als zwei weggedrehte Bilder entstehen, bleibt unerkannt.
