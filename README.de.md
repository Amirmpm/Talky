# Talky — private Spracherkennung

**Talky** wandelt Sprache vollständig auf Ihrem Gerät in Text um. Es basiert auf der Open-Source-Engine [TinyASR](https://github.com/dkaraush/tinyasr) (Apache-2.0) und führt deren WebAssembly-Build im Browser aus: Kein Audio, kein Text und keine persönlichen Daten verlassen jemals Ihren Computer.

**Live:** **https://talky.kanar.ir/** · Cloudflare-Pages-Spiegel: https://talky-ddm.pages.dev/

| | |
|---|---|
| Sprachen | 75 Sprachen und Schriften in 37 offiziellen TinyASR-Paketen (Persisch, Englisch und Russisch zuerst; die vollständige Liste steht in der App) |
| Verarbeitung | 100 % lokal — WebAssembly im Browser, nichts wird hochgeladen |
| Modelle | ~30–38 MB pro Paket, einmal heruntergeladen, geprüft und für die Offline-Nutzung gespeichert |
| Wortwiedergabe | Klicken Sie auf ein Wort, um genau diese Stelle der Aufnahme zu hören |
| Datenschutz | Kein Konto, keine Telemetrie, keine Skripte von Drittanbietern |

![Talky in Verwendung: aufnehmen, Live-Text lesen, ein Wort anklicken um es zu hören](docs/assets/talky-usage.gif)

## Sprachen dieser README

[English](README.md) · [فارسی](README.fa.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [Español](README.es.md) · [Français](README.fr.md) · **Deutsch** · [हिन्दी](README.hi.md) · [Türkçe](README.tr.md) · [中文](README.zh.md)

## Funktionen

- **Live-Transkription** mit der offiziellen Streaming-Engine von TinyASR: Wörter erscheinen beim Sprechen, jeder Satz wird mit vollständigem Kontext neu dekodiert, und der Endtext enthält Interpunktion, Groß-/Kleinschreibung und Zeitstempel pro Wort.
- **Automatische Spracherkennung** (tinylid) oder eine fest gewählte Sprache; Persisch, Englisch und Russisch mit einem Klick.
- **Wiedergabe auf Wortebene** — klicken Sie auf ein Wort, um die Aufnahme ab seinem genauen Zeitstempel zu hören; das aktuelle Wort wird hervorgehoben.
- **Audio- und Videodateien** — Datei auf die Seite ziehen, um sie zu transkribieren (begrenzter Speicher; einstündige Dateien sind kein Problem).
- **Optioneller finaler Durchgang mit höherer Genauigkeit** (Beam 4) nach dem Stoppen der Aufnahme.
- **Bibliothek** — Aufnahmen und Texte bleiben auf Ihrem Gerät; bearbeiten, suchen, kopieren, teilen, exportieren als TXT / SRT / VTT / JSON.
- **Modellverwaltung** — belegter Speicher, Pakete entfernen, `.tzf`-Modelldatei importieren, Downloadquelle wählen.
- **Offline** — einmal gespeichert, funktioniert Talky ohne Internet; als PWA installierbar.
- **Designs** (hell/dunkel), Oberfläche auf Persisch und Englisch, konfigurierbare Tastenkürzel.
- **Desktop- und Android-App** — siehe [Desktop und mobil](#desktop-und-mobil).

## Warum Talky so schnell ist wie die offizielle Demo

Talky verwendet exakt dieselben WebAssembly-Binärdateien und Worker-Skripte wie die offizielle TinyASR-Webdemo (byteidentisch, per sha256 geprüft), dieselben Modelldateien und dieselbe Audio-Pipeline — daher sind die Transkripte identisch und die Erkennungsgeschwindigkeit gleich. In einem kontrollierten Vergleich auf demselben Rechner (gleiche Datei, gleiches Modell, gleicher Browser) erreichte die Engine in Talky den Faktor 16,9× Echtzeit gegenüber 16,1× in der Demo. Frühere Talky-Versionen wirkten langsamer, weil dekorative CSS-Animationen den Kompositor des Browsers beschäftigten und den Engine-Threads CPU entzogen; heute tut Talky im Leerlauf gar nichts (gemessen: 0 ms CPU in 3 Sekunden). Details: [EXECUTION_LOG.md](docs/engineering/EXECUTION_LOG.md), [TEST_RESULTS.md](docs/engineering/TEST_RESULTS.md).

## Verwendung

1. https://talky.kanar.ir/ öffnen und die gesprochene Sprache wählen (oder *Automatisch erkennen* lassen). Das Sprachpaket (~35 MB) wird einmal heruntergeladen und vor dem Speichern geprüft.
2. **Aufnahme starten** (oder `R`) drücken und sprechen. Erneut drücken zum Stoppen. `P` pausiert.
3. Auf ein beliebiges Wort klicken, um diese Stelle der Aufnahme zu hören.
4. Text in der Symbolleiste bearbeiten, kopieren, teilen oder exportieren.

**Browser-Anforderungen:** ein aktuelles Chrome, Edge, Firefox oder Safari mit WebAssembly und AudioWorklet. Multithreaded-Inferenz benötigt `SharedArrayBuffer`, das die Seite über Cross-Origin-Isolation-Header aktiviert; ohne dies läuft Talky einthreadig (auf einem modernen Rechner weiterhin mehrfach schneller als Echtzeit).

**Tastenkürzel:** `R` Start/Stopp · `P` Pause/Fortsetzen · `/` Suche · `T` Design · `L` Oberflächensprache · `Esc` Dialoge schließen. In den Einstellungen änderbar.

## Datenschutz

- Audio wird mit der Web Audio API aufgenommen und in WebAssembly-Workern Ihrer Seite erkannt; es wird nie hochgeladen.
- Texte und (optional) Aufnahmen werden nur in Ihrem Browser gespeichert (localStorage / IndexedDB). Schalten Sie *Aufgenommenes Audio behalten* in den Einstellungen aus, wenn Sie keine Aufnahmen speichern möchten; das Löschen einer Notiz löscht auch ihr Audio.
- Die einzigen Netzwerkanfragen sind die Dateien der App selbst und die Sprachmodelle aus den offiziellen TinyASR-Quellen (Hugging Face, dann der GitHub-Pages-Spiegel). Keine Analyse, keine Cookies, keine Drittanbieter-Skripte.
- Vollständiges Audit: [SECURITY_AUDIT.md](docs/engineering/SECURITY_AUDIT.md).

## Desktop und mobil

- **Desktop (Linux, Windows, macOS):** eine native Tauri-App auf derselben Engine — System Tray, globale Tastenkürzel **Halten zum Aufnehmen** und **Start/Stopp** (änderbar), Live-Text mit Wortwiedergabe, verifizierte Modell-Downloads und **Text in jede Anwendung einfügen** (die Zwischenablage wird wiederhergestellt). Der Linux-Build ist erstellt und getestet; Windows- und macOS-Installer erzeugt die CI ([desktop/README.md](desktop/README.md), [Architektur](docs/engineering/DESKTOP_ARCHITECTURE.md)) und veröffentlicht sie auf [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0), sobald ihre Tests bestanden sind(Installationsdateien von 3.0.0 sind veröffentlicht, nicht signiert).
- **Android:** native App mit lokaler Aufnahme und Erkennung, Modellverwaltung, Bearbeitung und Wortwiedergabe. Das unsignierte APK der Version 3.0.0 liegt auf der [Releases]-Seite (https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) (in CI gebaut, noch nicht auf einem Gerät getestet).

## Bekannte Einschränkungen

- Pro Aufnahme wird eine Sprache erkannt; das Modell wird automatisch oder von Ihnen gewählt. Englische Wörter in persischer Sprache werden vom persischen Paket erkannt (und umgekehrt, wo das Paket es unterstützt), aber der Wechsel zu einer nicht verwandten Sprache mitten in der Aufnahme beginnt einen neuen Absatz.
- Live-Teilwörter stammen aus gieriger Dekodierung und können sich bis zum Abschluss des Satzes ändern; der festgeschriebene Text ist das Ergebnis mit vollständigem Kontext.
- Live-Text und Datei-Transkription verwenden gierige Dekodierung (Standard der Demo). Der optionale finale Durchgang (Beam 4) kann schwierige Aufnahmen auf Kosten der Geschwindigkeit verbessern.
- Der Browser kann zwischengespeicherte Modelle unter Speicherdruck entfernen; der Dialog „Modelle“ zeigt, ob der Speicher dauerhaft ist.
- Gesang und Songtexte sind für ein Modell dieser Größe deutlich schwieriger als Sprache.
- Desktop: Die Builds sind nicht codesigniert; das Einfügen von Text verwendet synthetische Tastenanschläge (X11 unter Linux, nicht Wayland) und kann *kopierte Dateien* in der Zwischenablage nicht erhalten; die Datei-Transkription liest nur WAV.

## Entwicklung

```
index.html            die Seite + die TinyASR-Engine-Skripte (byteidentisch zum Original) als Textblöcke
css/app.css           Stile (hell/dunkel), keine Animationen im Leerlauf
js/                   ES-Module: engine, recorder, transcript (Modell + Renderer + Wiedergabe), models (Speicher), store, i18n, app
wasm/                 WebAssembly-Builds der Engine (einthreadig / Threads × SIMD / relaxed SIMD)
tests/harness/        differenzierende Testumgebung gegen die offizielle Demo
tests/web/            Playwright-Tests: Mikrofon-Lebenszyklus, Renderleistung, Modellspeicher, CPU im Leerlauf
desktop/              die Desktop-App (Tauri 2) auf dem gemeinsamen Rust-Kern core/talky-core
docs/engineering/     Architektur, Testergebnisse, Benchmarks, Sicherheitsaudit, Einschränkungen, Aufgabenliste und Ausführungsprotokoll
```

Lokaler Start: `python3 serve.py 8766` (serviert den Ordner mit den Cross-Origin-Isolation-Headern, die die multithreaded Engine braucht). Tests: `tests/web/*.py` (Python 3 + Playwright).

## Danksagung und Lizenz

Talky ist eine personalisierte Ausgabe der Webdemo von [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (Apache License 2.0). Die WebAssembly-Engine, die in `index.html` eingebetteten Worker-Skripte und das Modellmanifest stammen aus dem Upstream-Projekt; Oberfläche, Rekorder, Transkriptmodell, Modellspeicher und Tests stammen von Talky. Die Sprachmodelle (`tinyasr`, `tinylid`, `tinypar`, Silero VAD) gehören zum TinyASR-Projekt und werden aus dessen offiziellen Quellen geladen; die Trainingsdaten sind überwiegend [YODAS](https://huggingface.co/datasets/espnet/yodas3) (CC BY 3.0). Talky selbst wird unter der Apache License 2.0 veröffentlicht (siehe [LICENSE](LICENSE)).

## Screenshots

| Hauptoberfläche | Aufnahme mit Live-Transkription |
|---|---|
| ![Hauptoberfläche](docs/assets/02-main-interface.png) | ![Aufnahme](docs/assets/03-recording-live-transcription.png) |

| Endtext und Wortwiedergabe | Dunkles Design |
|---|---|
| ![Wortwiedergabe](docs/assets/05-word-playback.png) | ![Dunkel](docs/assets/08-dark-theme.png) |
