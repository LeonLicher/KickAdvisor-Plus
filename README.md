# KickAdvisor Plus

**Wer kann dich in Kickbase noch überbieten?** KickAdvisor Plus schätzt den finanziellen Spielraum deiner Mitmanager. Dazu bekommst du jeden Abend die Marktwertprognosen für deinen Kader und die interessantesten Spieler auf dem Transfermarkt. Alles in einer E-Mail, optimiert fürs Handy.

[**Lokal ausprobieren**](#lokal-ausprobieren) · [**Tägliche E-Mail einrichten**](#tägliche-e-mail-einrichten) · [**Budgetrechnung verstehen**](docs/budget.md)

![Zwei Ausschnitte der mobilen E-Mail mit fiktiven Daten. Links die Manager nach Gesamtvermögen, rechts die Marktwertprognosen für Transfermarkt und Kader.](docs/report-demo.png)

*Beispiel mit fiktiven Daten.* Flutlicht hat mit **170 Mio. €** das größte Vermögen der Liga. Davon stecken aber 161,6 Mio. € im Kader. Bei einem Gebot von **70 Mio. €** wäre Flutlicht nach der 33-%-Rechnung schon raus. Du hättest mit **85,3 Mio. €** noch Spielraum. Offene Gebote und spätere Verkäufe können das ändern.

## Was dieser Fork besser abdeckt

Wir spielen nach dem Winterreset in derselben Liga weiter. Die Punkte bleiben, das Geld ist neu verteilt. Genau dafür habe ich [LennardFes Kickbase Trading Advisor](https://github.com/LennardFe/Kickbase-Trading-Advisor) erweitert.

Die Marktwertprognose und der tägliche Versand stammen aus dem Original. Bei den Budgets geht dieser Fork einen anderen Weg. Das [Original](https://github.com/LennardFe/Kickbase-Trading-Advisor/blob/0883b338bc9d845717458f059e2316f87aa48406/features/budgets.py) schätzt fremde Erfolgsprämien anhand deiner Prämien und der jeweiligen Saisonpunkte. Dieser Fork prüft für jeden Manager, welche Erfolge sich aus seinen Transfers und Spieltagen ableiten lassen.

| In deiner Liga | So rechnet dieser Fork |
| --- | --- |
| Ihr setzt im Winter nur Geld und Kader zurück. | KickAdvisor Plus liest Startbudget und Reset-Zeitpunkt aus der Liga. Alte Punkte bleiben in der Tabelle, ohne ein zweites Mal Geld zu bringen. |
| Ein Spieler wird automatisch verkauft. | Der Bericht erfasst den Verkaufserlös aus dem Liga-Feed und prüft, ob der Verkauf schon im Transferverlauf steht. |
| Jemand macht 5 Mio. € Gewinn. | Bei einem qualifizierten Marktgeschäft zählt der Bericht Bronze und Silber zusammen. In unserer Liga ergibt das **750.000 €** Prämie. |
| Ein Transfer verschwindet aus dem Feed. | KickAdvisor Plus liest die Transferhistorie jedes Managers seitenweise aus und speichert flüchtige Ereignisse wie Zwangsverkäufe separat. |
| Eine Zahl sieht falsch aus. | Die zweite Budgettabelle schlüsselt Transfers, Prämien und offene Fragen auf. Für dein Konto prüft das Tool zusätzlich, wie weit die öffentliche Schätzung vom echten Kontostand abweicht. |

**Wie genau ist das?** Dein eigener Kontostand kommt direkt von Kickbase. Die anderen Budgets sind Schätzungen mit angenommenen täglichen Logins. Private Prämien, fehlende historische Daten und Admin-Eingriffe können Abweichungen verursachen. [So liest du die Zahlen und Hinweise](docs/budget.md).

**Was bedeutet „Forecast“?** Das Modell prognostiziert die nächste Marktwertänderung in Euro. Auf dem Transfermarkt erscheinen Spieler mit mehr als 5.000 € erwartetem Plus. Im eigenen Kader siehst du auch mögliche Verluste.

**Wie stark wächst mein aktueller Kader?** Unter **Your squad** zeigt **Squad value change (1d)** die Summe der letzten täglichen Marktwertänderungen aller Spieler, die du jetzt im Kader hast. Auch bei frischen Käufen zählt die volle Tagesänderung. Wertverluste werden abgezogen. Kaufpreise und Verkaufserlöse spielen dabei keine Rolle. Fehlen einzelne Marktwerte, zeigt **Partial change** die Teilsumme und die Anzahl der berücksichtigten Spieler.

Für alle Manager steht derselbe Tageswert in der ersten Tabelle direkt unter **Total Wealth**. Die kleine Zeile **1d** bezieht sich nur auf den aktuellen Kader. Kontobewegungen und Prämien bleiben außen vor. Ein Sternchen kennzeichnet eine Teilsumme, ein Strich fehlende Daten.

## Muss ich einen Reset eintragen?

**Nein.** Euer Admin setzt die Liga wie gewohnt in Kickbase zurück. Beim nächsten Lauf liest KickAdvisor Plus den neuen Zeitpunkt und das Startbudget automatisch aus der Ligaübersicht. Das gilt für den Soft Reset im Winter und den Hard Reset zum Saisonwechsel. Ihr müsst im Tool keinen Reset-Typ auswählen.

Lasst in [daily_predictions.py](daily_predictions.py) `league_start_date` und `start_budget` auf `None`. Mit `python daily_predictions.py --budgets-only` seht ihr lokal gleich zu Beginn, ab wann und mit welchem Betrag die Rechnung startet. [So korrigiert ihr falsche API-Werte](docs/budget.md#was-nach-dem-reset-passiert).

## Lokal ausprobieren

Du brauchst Python 3.11, ein Kickbase-Konto und eine Liga. Die Budgetregeln sind auf **Bundesliga Classic mit aktivierten Erfolgsprämien** ausgelegt.

1. Klone den Fork und installiere die Abhängigkeiten, am besten in einer virtuellen Umgebung.

   ```bash
   git clone https://github.com/LeonLicher/KickAdvisor-Plus.git
   cd KickAdvisor-Plus
   python -m pip install -r requirements.txt
   ```

2. Setze in [daily_predictions.py](daily_predictions.py) `league_name` auf den exakten Namen deiner Liga. Wenn du nur in einer Liga bist, reicht `league_name = ""`. Lass `start_budget` und `league_start_date` für die automatische Erkennung auf `None`.

3. Erstelle im Projektordner eine lokale Datei namens `.env`. Sie steht in der [Git-Ignore-Liste](.gitignore). Teile deine Zugangsdaten mit niemandem.

   ```dotenv
   KICK_USER=deine-mail@example.com
   KICK_PASS=dein-kickbase-passwort
   ```

4. Starte den ersten Budgetcheck. Er läuft ohne Modelltraining und ohne E-Mail.

   ```bash
   python daily_predictions.py --budgets-only
   ```

| Befehl | Ergebnis |
| --- | --- |
| `python daily_predictions.py --achievements` | Budgetcheck, Erfolgskatalog der Liga und geschätzte Prämien pro Manager |
| `python daily_predictions.py` | Vollständiger Bericht mit Prognosen, auf Wunsch per Gmail |
| `python -m unittest discover -s tests` | Offline-Tests ohne Kickbase-Anmeldung |

## Tägliche E-Mail einrichten

Der [Workflow](.github/workflows/actions.yml) ist täglich für **22:07 Uhr deutscher Zeit** geplant. Die Umstellung zwischen Sommer- und Winterzeit erfolgt automatisch. Dein Rechner kann ausbleiben. GitHub Actions kann den Start verzögern. Die Mail kommt nach Abschluss der Berechnung. Für Prognosen und Kaderveränderungen zählt der letzte gemeinsame Marktwertstand.

> [!IMPORTANT]
> In öffentlichen Repositories sind die Actions-Logs öffentlich. Bei einem vollständigen Lauf **ohne** `EMAIL_USER` landen die Tabellen im Log. Richte Gmail vor dem Aktivieren des Zeitplans ein oder nutze den lokalen Modus. Der manuelle Budgetcheck unterdrückt die Tabellenausgabe auf GitHub.

1. [Erstelle deinen Fork](https://github.com/LeonLicher/KickAdvisor-Plus/fork) und passe `league_name` wie oben an. Bei genau einer Liga kannst du den Namen leer lassen, damit er nicht im öffentlichen Code steht.
2. Öffne in **deinem Fork** unter **Settings → Secrets and variables → Actions** die Option **New repository secret**. Hinterlege die folgenden Werte einzeln.

   | Secret | Inhalt |
   | --- | --- |
   | `KICK_USER` und `KICK_PASS` | Kickbase-Zugangsdaten als zwei getrennte Secrets |
   | `EMAIL_USER` | Gmail-Adresse für Versand und Empfang |
   | `EMAIL_PASS` | [Google-App-Passwort](https://support.google.com/accounts/answer/185833?hl=de) |
   | `BUDGET_HISTORY_KEY` | Schlüssel für die verschlüsselte Historie zwischen den Läufen |

   Den Schlüssel erzeugst du einmal lokal nach der Installation. Bewahre ihn sicher auf. Ohne Schlüssel verwendet GitHub Actions nur die aktuell abrufbaren Ereignisse.

   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

3. Aktiviere unter **Actions → Run Daily Predictions** den Workflow. Wähle **Run workflow** und für den ersten Test die Option **Check budgets and update history without predictions or email**. Für eine vollständige Testmail lässt du das Kästchen anschließend leer.

### Neuen Bericht aus der E-Mail anfordern

Mit **Email me a fresh report** startest du direkt einen vollständigen Lauf. Der Browser zeigt an, ob GitHub die Anfrage angenommen hat. Der Bericht geht an die hinterlegte Adresse. Der Zeitplan bleibt unverändert.

Der private Link gilt einmalig für 48 Stunden. Wer die Mail erhält, kann ihn verwenden. Auch ein Linkscanner mit JavaScript kann einen Lauf starten. Deshalb sind maximal drei Anfragen pro Stunde möglich. Bei einer unklaren Fehlermeldung prüfe zuerst den Lauf unter **Actions**. Ein bereits eingelöster Link bleibt auch bei einem Verbindungsabbruch gesperrt.

**Einrichtung für deinen Fork**

1. Erstelle ein eigenes Netlify-Projekt für [trigger](trigger) und einen [feingranularen GitHub-Token](https://github.com/settings/personal-access-tokens/new?name=KickAdvisor+report+trigger&actions=write) mit **Actions → Read and write** nur für deinen Fork. Der Workflow läuft auf `main`.
2. Erzeuge für `REPORT_TRIGGER_KEY` einen eigenen zufälligen Schlüssel mit `python -c "import secrets; print(secrets.token_hex(32))"`. Hinterlege ihn als GitHub Actions Secret und als Netlify-Secret mit demselben Namen. Setze in Netlify außerdem `REPORT_REPOSITORY` auf `Benutzername/Repository` und `REPORT_GITHUB_TOKEN` als Secret auf den Token. Die Netlify-Funktion benötigt alle drei Werte in der Produktionsumgebung.
3. Führe im Ordner [trigger](trigger) mit Node.js und der Netlify CLI nacheinander `npm ci`, `npm test`, `netlify link` und `netlify deploy --prod --no-build` aus. Bei Änderungen am Token oder am Funktionscode erneut deployen.
4. Setze die GitHub Actions **Variable** `REPORT_TRIGGER_URL` auf die HTTPS-Adresse deines Netlify-Projekts ohne Pfad. Starte den Workflow einmal manuell, um die erste Mail mit dem Button zu erhalten.

**Optionaler Zeitplan über Netlify**

Wenn GitHub geplante Läufe häufig verspätet startet, kannst du den Bericht über Netlify anfordern. Setze dazu in Netlify für die Produktionsumgebung `REPORT_SCHEDULER=netlify` und deploye erneut. Prüfe, ob die Funktion `daily-report` als geplant angezeigt wird. Setze anschließend in GitHub Actions die Repository-Variable `REPORT_SCHEDULER` ebenfalls auf `netlify`. So überspringt GitHub den eigenen Zeitplan und versendet keinen zweiten Bericht. Manuelle Läufe und der Mail-Button bleiben verfügbar.

Netlify prüft um 20:07 und 21:07 Uhr UTC, welcher Termin in Berlin auf 22:07 Uhr fällt. Die Funktion reserviert jeden Tag vor dem Aufruf einmalig. Prüfe bei einem abgelaufenen Token oder einem Verbindungsfehler die Läufe in GitHub Actions und starte fehlende Berichte manuell. Für die Rückkehr zum GitHub-Zeitplan entferne beide Variablen und deploye Netlify erneut.

Ohne diese Einrichtung öffnet **Open report workflow** in den von GitHub verschickten Berichten den Workflow des Forks. Wähle dort **Run workflow**, lass den Budgetcheck deaktiviert und bestätige mit **Run workflow**.

Bleibt die Mail nach längerer Zeit aus? GitHub [pausiert Zeitpläne in öffentlichen Repositories nach 60 Tagen ohne Repository-Aktivität](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows). Du kannst den Workflow im selben Menü wieder aktivieren.

## Herkunft und Mitarbeit

Dieser inoffizielle Community-Fork baut auf [LennardFes Original](https://github.com/LennardFe/Kickbase-Trading-Advisor) auf. Danke an [kevinskyba](https://github.com/kevinskyba) für die [Dokumentation der Kickbase-API](https://kevinskyba.github.io/kickbase-api-doc/) und an [azarucha](https://github.com/azarucha/Kaderplaner/blob/main/docs/kickbase-api-notes.md) für die Hinweise zu Transfers und Liga-Feed.

Du hast eine Abweichung entdeckt? Für einen reproduzierbaren Test helfen Reset-Art, Zeitpunkt, erwarteter Betrag und anonymisierte Ereignisse. Entferne vor dem Teilen Namen, IDs, Zugangsdaten und private Ligadaten.
