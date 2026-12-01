# Steam Deal Dashboard

[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Pyright](https://img.shields.io/badge/type%20checking-Pyright%20strict-4B32C3.svg)](https://microsoft.github.io/pyright/)

Ein Windows-Tool, das eine öffentliche Steam-Wishlist einliest, passende
**Steam-Key-Angebote** bei Instant Gaming sucht und Preisvergleiche in einem
Desktop-Dashboard darstellt.

## Funktionen

- Steam-Wishlists über Vanity-Namen oder Steam-ID64 laden
- Steam-Preise und unverbindliche Originalpreise übernehmen
- Instant-Gaming-Suchergebnisse mit dem Steam-Filter `type[]=Steam` abrufen
- Titel abgleichen und andere Plattformen wie GOG, Xbox oder PlayStation ausschließen
- Vergleich und Ersparnisse als CSV exportieren
- CSV-Dateien im Tkinter-Dashboard durchsuchen, filtern und sortieren
- Optional eine einzelne Windows-EXE ohne separate Python-Installation erstellen

## Voraussetzungen

- Python 3.10 oder neuer für den Start aus dem Quellcode
- Eine öffentliche Steam-Wishlist
- Internetverbindung für Wishlist- und Preisabfragen

Die fertige EXE läuft unter Windows ohne Python-Installation. Eine
Internetverbindung benötigt sie weiterhin.

## Schnellstart unter Windows

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python main.py --profile-url "https://steamcommunity.com/id/NAME/"
```

Statt einer URL kann eine Profilkennung übergeben werden:

```powershell
python main.py --profile-url "NAME"
```

Ohne `--profile-url` fragt das Programm interaktiv nach dem Profil. Alternativ
kann die Variable `STEAM_PROFILE_URL` verwendet werden:

```powershell
$env:STEAM_PROFILE_URL = "https://steamcommunity.com/profiles/76561198012345678/"
python main.py
```

Unterstützt werden Steam-Profile mit Vanity-URL (`/id/NAME/`), numerischer
Steam-ID (`/profiles/STEAMID64/`) und reine Profilkennungen.

Land und Währung können mit zweistelligem Ländercode und Währungscode gewählt
werden. Standard ist `DE` und `EUR`:

```powershell
python main.py --profile-url "NAME" --country US --currency USD
```

Der Wishlist-Dienst überprüft den Ländercode. Die verfügbaren Währungen für
Instant Gaming stehen unter `--help`. Die gewählte Währung muss zu den
Steam-Preisen des gewählten Landes passen; es erfolgt keine Umrechnung.

## Preisabgleich und Datenquellen

Die Wishlist wird über den JSON-Endpunkt von
[SteamWishlistCalculator.com](https://www.steamwishlistcalculator.com/)
geladen, wobei `countryCode` die Steam-Preisregion vorgibt. Vielen Dank an
[The-HopelessGamer](https://github.com/The-HopelessGamer/steamwishlistcalculator)
für Steam Wishlist Calculator, auf dessen Dienst dieses Projekt aufbaut. Die
Instant-Gaming-Suche verwendet die gewählte Währung und den Steam-Filter; zusätzlich
prüft das Programm Plattform und Titel lokal. Exakte Titel werden bevorzugt,
bekannte Editionszusätze und Ziffernvarianten werden toleriert. Ein GOG-Angebot
wird nicht als Steam-Key-Preis gezählt, auch wenn dasselbe Spiel auf Steam
existiert.

Ein gezielter Vergleich von Bundles und ihren enthaltenen Spielen findet nicht
statt. Steam liefert die jeweilige Kaufoption; bei Instant Gaming können
Angebote mit einem passenden Bundle- oder Editionszusatz als Titelvariante
erscheinen. Deren Inhalte und gegebenenfalls besitzabhängige Bundle-Rabatte
werden nicht geprüft. Vergleiche solche Angebote vor dem Kauf daher selbst.

Beide Websites stellen diese Schnittstellen nicht als stabile, versionierte
öffentliche APIs bereit. Änderungen an ihren Endpunkten oder Suchergebnissen
können Anpassungen am Programm erforderlich machen. Wenn kein passendes
Steam-Angebot mit Preis gefunden wird, steht in der CSV `Not found`.
Bei HTTP-Fehlern oder unerwarteten Währungen wird der Durchlauf abgebrochen,
statt einen fehlenden Treffer oder einen falschen Vergleich vorzutäuschen.
Der Vergleich verwendet die gewählte Steam-Region; abweichende Kaufregionen,
Aktivierungsbeschränkungen und Zusatzgebühren bei Instant Gaming werden nicht
berücksichtigt.

## CSV und Dashboard

Die Datei `steam_prices.csv` wird beim Start aus Python im Projektordner und
bei der EXE neben der ausführbaren Datei gespeichert. Ein erfolgreicher Export
ersetzt eine vorhandene Ergebnisdatei; bei Fehlern während der Abfrage oder des
Exports bleibt diese erhalten. Anschließend öffnet sich das Dashboard. Es zeigt
unter anderem Steam-Preise, Instant-Gaming-Preise, günstigere Angebote und
Ersparnisse. Fehlt einer der Vergleichspreise, bleibt das Feld `IG better` leer
und das Dashboard zeigt `—`. Externe Text- und Preisfelder werden vor dem
CSV-Export gegen Tabellenkalkulations-Formeln abgesichert.
Ein leeres Suchfeld verliert den Fokus beim Klick an eine andere Stelle im
Dashboard.

Eine vorhandene CSV kann auch direkt im Dashboard geöffnet werden:

```powershell
python show_csv.py
python show_csv.py "C:\Pfad\zu\steam_prices.csv"
```

## Einzelne EXE erstellen

Aktiviere zuerst die Projektumgebung und installiere PyInstaller:

```powershell
python -m pip install -e ".[build]"
.\build.ps1
```

Das Ergebnis ist `dist\SteamDealDashboard.exe`. Der Build wird zunächst
temporär erstellt und geprüft, bevor eine vorhandene EXE ersetzt wird. Für
einen Lauf aus der EXE sind keine zusätzlichen Projektdateien erforderlich.
PyInstaller entpackt Bestandteile zur Laufzeit in ein temporäres Verzeichnis.

## Entwicklung und Qualitätssicherung

Installiere die Entwicklungswerkzeuge und den Builder:

```powershell
python -m pip install -e ".[dev,build]"
```

Führe vor Änderungen oder Pull Requests die gleichen Prüfungen wie CI aus:

```powershell
python -m compileall -q main.py show_csv.py src tests
python -m ruff format --check main.py show_csv.py src tests
python -m ruff check main.py show_csv.py src tests
python -m pyright
python -m pytest
```

Die Tests verwenden Mocks und benötigen weder ein Steam-Profil noch Zugriff auf
SteamWishlistCalculator.com oder Instant Gaming. CI prüft Python 3.10 und 3.13.

## Lizenz

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE).
