# Talky — reconnaissance vocale privée

**Talky** transforme la parole en texte entièrement sur votre appareil. Il repose sur le moteur open source [TinyASR](https://github.com/dkaraush/tinyasr) (Apache-2.0) dont il exécute la version WebAssembly dans votre navigateur : aucun son, aucun texte ni aucune donnée personnelle ne quitte jamais votre ordinateur.

**Démo en ligne :** **https://talky.kanar.ir/** · miroir Cloudflare Pages : https://talky-ddm.pages.dev/

| | |
|---|---|
| Langues | 75 langues et écritures en 37 paquets officiels TinyASR (persan, anglais et russe en priorité ; liste complète dans l'application) |
| Traitement | 100 % local — WebAssembly dans le navigateur, rien n'est envoyé |
| Modèles | ~30–38 Mo par paquet, téléchargés une fois, vérifiés et conservés pour un usage hors ligne |
| Lecture par mot | Cliquez sur un mot pour écouter cet instant de l'enregistrement |
| Confidentialité | Pas de compte, pas de télémétrie, pas de script tiers |

![Utilisation de Talky : enregistrer, lire la transcription en direct, cliquer un mot pour l'écouter](docs/assets/talky-usage.gif)

## Langues de ce README

[English](README.md) · [فارسی](README.fa.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [हिन्दी](README.hi.md) · [Türkçe](README.tr.md) · [中文](README.zh.md)

## Fonctionnalités

- **Transcription en direct** avec le moteur de flux officiel TinyASR : les mots apparaissent pendant que vous parlez, chaque phrase est redécodée avec le contexte complet et le texte final comporte ponctuation, majuscules et horodatage par mot.
- **Détection automatique de la langue** (tinylid) ou une langue fixe au choix ; persan, anglais et russe en un clic.
- **Lecture au niveau du mot** — cliquez un mot pour lire l'enregistrement depuis son horodatage exact, le mot en cours étant surligné.
- **Fichiers audio et vidéo** — déposez un fichier sur la page pour le transcrire (mémoire bornée ; les fichiers d'une heure passent sans problème).
- **Passe finale optionnelle de plus grande précision** (beam 4) après l'arrêt de l'enregistrement.
- **Bibliothèque** — enregistrements et transcriptions restent sur votre appareil ; modification, recherche, copie, partage, export TXT / SRT / VTT / JSON.
- **Gestionnaire de modèles** — espace utilisé, suppression de paquets, import d'un fichier de modèle `.tzf`, choix de la source de téléchargement.
- **Hors ligne** — une fois le modèle enregistré, Talky fonctionne sans internet ; installable comme PWA.
- **Thèmes** (clair/sombre), interface en persan et en anglais, raccourcis clavier configurables.
- **Applications bureau et Android** — voir [Bureau et mobile](#bureau-et-mobile).

## Pourquoi Talky est aussi rapide que la démo officielle

Talky utilise exactement les mêmes binaires WebAssembly et les mêmes scripts de worker que la démo web officielle de TinyASR (identiques octet pour octet, vérifié par sha256), les mêmes fichiers de modèles et la même chaîne audio : les transcriptions sont donc identiques et la vitesse de reconnaissance est la même. Dans une comparaison contrôlée sur la même machine (même fichier, même modèle, même navigateur), le moteur a atteint un facteur 16,9× le temps réel dans Talky contre 16,1× dans la démo. Les versions antérieures de Talky paraissaient plus lentes parce que des animations CSS décoratives occupaient le compositeur du navigateur et privaient de CPU les fils du moteur ; désormais Talky ne fait rien au repos (mesuré : 0 ms de CPU sur 3 secondes). Détails : [EXECUTION_LOG.md](docs/engineering/EXECUTION_LOG.md), [TEST_RESULTS.md](docs/engineering/TEST_RESULTS.md).

## Utilisation

1. Ouvrez https://talky.kanar.ir/ et choisissez la langue parlée (ou gardez *Détection automatique*). Le paquet de langue (~35 Mo) se télécharge une fois et est vérifié avant d'être enregistré.
2. Appuyez sur **Démarrer l'enregistrement** (ou `R`) et parlez. Appuyez à nouveau pour arrêter. `P` met en pause.
3. Cliquez sur un mot de la transcription pour écouter ce passage de l'enregistrement.
4. Modifiez, copiez, partagez ou exportez le texte depuis la barre d'outils.

**Configuration requise :** un Chrome, Edge, Firefox ou Safari récent avec WebAssembly et AudioWorklet. L'inférence multithread nécessite `SharedArrayBuffer`, que le site active par des en-têtes d'isolation multi-origines ; sans elle, Talky fonctionne en un seul thread (toujours plusieurs fois plus rapide que le temps réel sur un ordinateur récent).

**Raccourcis clavier :** `R` démarrer/arrêter · `P` pause/reprendre · `/` rechercher · `T` thème · `L` langue de l'interface · `Esc` fermer les boîtes de dialogue. Modifiables dans les paramètres.

## Confidentialité

- Le son est capturé par la Web Audio API et reconnu dans des workers WebAssembly de votre page ; il n'est jamais téléversé.
- Les textes et (à votre demande) les enregistrements ne sont stockés que dans votre navigateur (localStorage / IndexedDB). Désactivez *Conserver l'audio enregistré* dans les paramètres si vous ne voulez pas garder d'enregistrements ; supprimer une note supprime aussi son audio.
- Les seules requêtes réseau concernent les fichiers de l'application elle-même et les modèles de langue depuis les sources officielles de TinyASR (Hugging Face, puis le miroir GitHub Pages). Aucune analytique, aucun cookie, aucun script tiers.
- Audit complet : [SECURITY_AUDIT.md](docs/engineering/SECURITY_AUDIT.md).

## Bureau et mobile

- **Bureau (Linux, Windows, macOS) :** une application native Tauri sur le même moteur — zone de notification, raccourcis globaux **maintenir pour enregistrer** et **démarrer/arrêter** (configurables), transcription en direct avec lecture par mot, téléchargements de modèles vérifiés et **insertion du texte dans n'importe quelle application** (le presse-papiers est restauré). La build Linux est compilée et testée ; les installeurs Windows et macOS sont produits par la CI ([desktop/README.md](desktop/README.md), [architecture](docs/engineering/DESKTOP_ARCHITECTURE.md)) et publiés sur [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) une fois leurs tests passés(les installateurs de 3.0.0 sont publiés, non signés).
- **Android :** application native avec enregistrement et reconnaissance locaux, gestion des modèles, édition et lecture par mot. L'APK non signé de la version 3.0.0 est sur la page [Releases](https://github.com/Amirmpm/Talky/releases/tag/v3.0.0) (compilé par CI, pas encore testé sur appareil).

## Limitations connues

- Une seule langue est reconnue par enregistrement ; le modèle est choisi automatiquement ou par vous. Les mots anglais dans un discours en persan sont reconnus par le paquet persan (et inversement là où le paquet le permet), mais passer à une autre langue non liée en cours d'enregistrement commence un nouveau paragraphe.
- Les mots partiels en direct proviennent d'un décodage glouton et peuvent changer jusqu'à la fin de la phrase ; le texte validé est le résultat avec contexte complet.
- Le texte en direct et la transcription de fichiers utilisent le décodage glouton (réglage par défaut de la démo). La passe finale optionnelle (beam 4) peut améliorer les enregistrements difficiles au prix de la vitesse.
- Le navigateur peut expulser les modèles en cache sous pression de stockage ; la boîte de dialogue Modèles indique si le stockage est persistant.
- Le chant et les paroles de chansons sont bien plus difficiles que la parole pour un modèle de cette taille.
- Bureau : les builds ne sont pas signées ; l'insertion de texte utilise des touches synthétiques (X11 sous Linux, pas Wayland) et ne peut pas préserver les *fichiers* copiés dans le presse-papiers ; la transcription de fichiers n'accepte que le WAV.

## Développement

```
index.html            la page + les scripts du moteur TinyASR (identiques octet pour octet à l'original) en blocs de texte
css/app.css           styles (clair/sombre), aucune animation au repos
js/                   modules ES : engine, recorder, transcript (modèle + rendu + lecture), models (stockage), store, i18n, app
wasm/                 builds WebAssembly du moteur (un thread / threads × SIMD / relaxed SIMD)
tests/harness/        banc de test différentiel contre la démo officielle
tests/web/            tests Playwright : cycle du microphone, performances de rendu, stockage des modèles, CPU au repos
desktop/              l'application bureau (Tauri 2) sur le cœur Rust commun core/talky-core
docs/engineering/     architecture, résultats de tests, benchmarks, audit de sécurité, limitations, liste des tâches et journal d'exécution
```

Exécution locale : `python3 serve.py 8766` (sert le dossier avec les en-têtes d'isolation multi-origines requis par le moteur multithread). Tests : `tests/web/*.py` (Python 3 + Playwright).

## Crédits et licence

Talky est une édition personnalisée de la démo web de [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (Apache License 2.0). Le moteur WebAssembly, les scripts de worker intégrés à `index.html` et le manifeste des modèles sont copiés du projet amont ; l'interface, l'enregistreur, le modèle de transcription, le stockage des modèles et les tests sont ceux de Talky. Les modèles de reconnaissance (`tinyasr`, `tinylid`, `tinypar`, Silero VAD) appartiennent au projet TinyASR et sont téléchargés depuis ses sources officielles ; les données d'entraînement proviennent principalement de [YODAS](https://huggingface.co/datasets/espnet/yodas3) (CC BY 3.0). Talky lui-même est publié sous Apache License 2.0 (voir [LICENSE](LICENSE)).

## Captures d'écran

| Interface principale | Enregistrement avec transcription en direct |
|---|---|
| ![Interface principale](docs/assets/02-main-interface.png) | ![Enregistrement](docs/assets/03-recording-live-transcription.png) |

| Texte final et lecture par mot | Thème sombre |
|---|---|
| ![Lecture par mot](docs/assets/05-word-playback.png) | ![Sombre](docs/assets/08-dark-theme.png) |
