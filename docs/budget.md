[← Zurück zu KickAdvisor Plus](../README.md)

# So liest du den Budgetbericht

**Budget** ist der Kontostand. **Total Wealth** ist die Summe aus Kontostand und Kaderwert. Bei **Available Budget** addiert KickAdvisor Plus zum Kontostand 33 % dieses Gesamtvermögens, abgerundet auf ganze Euro. **Max Negative** zeigt die entsprechende Untergrenze als negativen Betrag.

Beispiel aus der [Vorschau](report-demo.png) für „Du“:

```text
  32.500.000 €  Kontostand
+127.500.000 €  Kaderwert
──────────────
 160.000.000 €  Gesamtvermögen

  32.500.000 €  Kontostand
+ 52.800.000 €  33 % des Gesamtvermögens
──────────────
  85.300.000 €  Rechnerischer Spielraum
```

Offene Gebote sind nicht enthalten. Die App kann deshalb im Moment der Gebotsabgabe einen anderen Betrag zulassen.

## Woher kommen die Beträge?

Die Tabelle **Budget details · Debug** steht unter den Markt- und Kaderprognosen. Um die Schätzung für einen Manager nachzurechnen, beginne mit dem Startbudget aus der Ligaübersicht und addiere die folgenden Posten.

| Spalte | Was einfließt |
| --- | --- |
| Net Trades | Verkaufserlöse abzüglich Kaufpreise aus der Transferhistorie des Managers |
| Auto Sales | Zusätzliche Zwangsverkäufe aus dem Liga-Feed, sofern derselbe Verkauf nicht schon in der Transferhistorie steht |
| Point Cash | 1.000 € je positivem Spieltagspunkt aus abgerechneten Spieltagen in Bundesliga Classic |
| Login | Eigene Gutschriften aus dem Feed oder angenommene Loginserie für die anderen Manager |
| Awards | Eigene Erfolgsereignisse oder aus sichtbaren Ereignissen abgeleitete Prämien |

**Possible extra** bleibt außerhalb der Summe. Die Spalte zeigt den Wert konkreter, ungeklärter Prämien. Auch bei einer Null können andere Daten fehlen.

### Was die Hinweise bedeuten

- **API** kennzeichnet den echten Kontostand deines eingeloggten Accounts. Eine Differenz zur Rechnung steht in den Hinweisen.
- **Projected** ist die Schätzung für einen anderen Manager. Die Rechnung geht davon aus, dass er ab dem ersten Berliner Kalendertag nach dem Reset täglich einloggt. Sie beginnt mit 10.000 € und steigt jeden Tag um 10.000 € bis maximal 100.000 € pro Tag.
- **Partial** weist auf zusätzliche Unsicherheiten hin, zum Beispiel einen lückenhaften Feed, einen ungeklärten Gleichstand oder einen angenommenen Erfolgsbonus beim Zwangsverkauf.

### Was nach dem Reset passiert

Bei einem [Soft oder Hard Reset](https://help.kickbase.com/help/winterreset) beginnt die Geldrechnung am Zeitstempel der Ligaübersicht. Der zugeloste Kader kostet kein zusätzliches Startgeld. Für die Spieltagsprämie zählt das Abrechnungsereignis im Feed. Dadurch kann ein vor dem Reset angepfiffener Spieltag noch im neuen Budget landen, wenn er erst danach abgerechnet wird.

Falls die Ligaübersicht falsche Daten liefert, ändere in [daily_predictions.py](../daily_predictions.py) nur den betroffenen Wert. Das folgende Beispiel zeigt einen Reset am 23. Dezember um 10 Uhr deutscher Zeit mit 50 Mio. € Startgeld.

```python
league_start_date = "2026-12-23T10:00:00+01:00"
start_budget = 50_000_000
```

Gib die genaue Uhrzeit mit Zeitzone an. In Deutschland gilt im Winter `+01:00`, im Sommer `+02:00`. Zum Startgeld zählt nur das Bargeld. Ein manuell gesetzter Wert hat auch beim nächsten Reset Vorrang. Setze ihn wieder auf `None`, sobald die Ligaübersicht stimmt.

## Wie Erfolge zählen

Mit `python daily_predictions.py --achievements` siehst du die Bedingungen, Einzelbeträge und die abgeleiteten Erfolge je Manager. Die Liga-API liefert den Katalog und die Erfolge deines Accounts. Die vollständige private Auszahlungshistorie anderer Manager ist darüber nicht einsehbar.

- **Wiederholbare Erfolge.** Pro Ereignis zählt die Prämie einmal. Ein historischer Zähler von 33 bedeutet beispielsweise nicht, dass die nächste Bronze-Prämie 33-mal ausgezahlt wird.
- **Transfergewinne.** Die Schwellen bei 3, 5, 10 und 25 Mio. € Gewinn können zusammen zählen. Der Spieler muss vom Markt gekauft und an den Markt verkauft worden sein. Zugeloste Spieler und direkte Deals zwischen Managern lösen hier keine Gewinnprämie aus. Bei Zwangsverkäufen fließt der tatsächliche Erlös ein. Eine zusätzliche Gewinnprämie wird nach derselben Regel geschätzt und gekennzeichnet.
- **Spieltage.** Die Berechnung berücksichtigt unter anderem Spieltagssiege, Punkteschwellen und die Leistung aufgestellter Spieler. Fehlt für einen älteren Spieltag die eindeutige MVP-Zuordnung, erscheint ein Hinweis.
- **Kaderwert.** Das Tool rekonstruiert den Kader zum angenommenen Bewertungszeitpunkt um 22 Uhr Berliner Zeit. Es prüft, ob der Kontostand bereits vor den Boni positiv war. Fehlende Tagespreise oder unklare Voraussetzungen können eine sichere Zuordnung verhindern.
- **Einmalige Erfolge.** Frühere Qualifikationen bleiben getrennt von bestätigten Auszahlungen gespeichert. Beim Soft Reset bleiben sie berücksichtigt. Für Kaderwertstufen ab Silber geben die [allgemeine Erfolgsübersicht](https://help.kickbase.com/help/welche-erfolge-kann-ich-in-der-app-erhalten) und die [Reset-Hinweise](https://help.kickbase.com/help/ich-habe-meinen-erfolg-nicht-erhalten) unterschiedliche Auskünfte. Nach einem Hard Reset behandelt der Bericht solche Fälle vorsichtig.

## Wie du die Schätzung prüfst

Der lokale Budgetcheck zeigt für dein Konto drei Zahlen. `public projection` verwendet dieselben Regeln wie für die anderen Manager. `private replay` ersetzt geschätzte Logins und Erfolge durch deine sichtbaren Ereignisse. `API` ist dein tatsächlicher Kontostand. Unter `unexplained` siehst du, was nach Berücksichtigung der privaten Ereignisse noch fehlt.

Die Historie hält abweichende Prüfungen pro Tag fest. Eine Übereinstimmung bei deinem Konto ist ein guter Test für diesen Zeitpunkt. Für andere Manager können abweichende Logins, verzögerte Prämien oder manuelle Eingriffe weiterhin einen Unterschied machen.

## Warum regelmäßige Läufe wichtig sind

In unserer Liga reichte der Feed nur etwa einen Monat zurück. Starte möglichst direkt nach dem Reset und nutze bei lokalen Läufen immer denselben Projektordner. Die Historie unter `.budget-history/` trennt Liga, Account und Reset-Zeitpunkt.

Lokal liegt die Historie ohne `BUDGET_HISTORY_KEY` als JSON vor. Mit Schlüssel nutzt sie eine eigene verschlüsselte Datei. GitHub Actions speichert ausschließlich die verschlüsselte Variante im Cache. Ein gelöschter Cache oder ein später Einstieg kann Lücken hinterlassen. Bewahre deinen Schlüssel auf und veröffentliche weder die Historie noch deine `.env`.
