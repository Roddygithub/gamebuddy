# GameBuddy

<p align="center"><strong>Ton compagnon IA vocal pour jouer sous Linux</strong><br>
Pose une question, obtiens de l’aide à partir de la fenêtre choisie et garde ton prochain objectif sous les yeux.<br>
Buddy conseille par défaut. Tu choisis quand il agit.<br>
Conçu pour Omarchy, Hyprland et les bureaux Linux.</p>

<p align="center">
  <a href="https://github.com/Roddygithub/gamebuddy/actions/workflows/ci.yml"><img src="https://github.com/Roddygithub/gamebuddy/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/Roddygithub/gamebuddy/releases/latest"><img src="https://img.shields.io/github/v/release/Roddygithub/gamebuddy?label=version" alt="Dernière version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Roddygithub/gamebuddy" alt="Licence MIT"></a>
  <a href="https://omarchyplugins.com/plugin.html?id=io.github.roddygithub.gamebuddy">Plugin Omarchy · vérifié par un mainteneur</a>
  <a href="README.md">🇬🇧 English version</a>
</p>

<p align="center"><img src="preview.png" alt="GameBuddy : voix, choix de l’IA et checklist épinglée (aperçu en anglais)" width="960"></p>

**GameBuddy place Buddy à côté de ton jeu**, prêt à répondre à la voix ou au clavier.
Avec un fournisseur compatible avec la vision, Buddy peut examiner la fenêtre choisie
quand tu poses une question, chercher des informations récentes, épingler un build ou
une checklist et retenir des notes utiles d’une session à l’autre. Par défaut, Buddy
se contente de conseiller. En mode de contrôle expérimental, tu peux lui donner un
objectif : il observe de nouvelles captures et enchaîne de brèves pressions de touche
ou des clics pour tenter de l’atteindre. Tu confirmes chaque activation. GameBuddy ne
lit pas la mémoire du jeu.

L’application et la mémoire des conversations tournent sur ta machine. Choisis des
services locaux ou en ligne pour la transcription et la synthèse vocale ; les requêtes
IA partent uniquement vers le fournisseur configuré. Ollama permet d’utiliser un
modèle local. Les captures sont envoyées avec les questions quand la vision est activée,
pendant le mode Coach facultatif et après chaque entrée de jeu d’une session autonome.
Elles ne sont pas conservées par défaut.

## Ce qu'on voit en jeu

Buddy s’adapte à ton écran : une **petite tête animée** sur laptop, ou un **orbe avec du texte** quand la place le permet. Il
cligne des yeux au repos, pulse quand il écoute, fait tourner des points quand il réfléchit et bouge
la bouche quand il parle. Les clics hors de l'orbe vont au jeu. Un clic sur le visage (ou une
checklist qu'il épingle) ouvre le panneau complet : contenu épinglé, conversation, saisie texte.
`mode = "panel"` dans `[ui]` démarre directement avec le panneau.

<p align="center"><img src="docs/assets/widget-fr.png" width="360" alt="Panneau GameBuddy avec une checklist épinglée"></p>

<p align="center"><img src="docs/assets/compact-orb.png" width="64" alt="Petite tête de Buddy"> &nbsp; <img src="docs/assets/orb-fr.png" width="260" alt="Orbe de Buddy avec texte"></p>

Ces captures montrent l’interface actuelle avec du texte de démonstration. La petite tête et l’orbe sont présentés à leur taille logique.

## Plugin Omarchy Quattro

GameBuddy est [publié et vérifié par un mainteneur sur le marketplace des plugins Omarchy](https://omarchyplugins.com/plugin.html?id=io.github.roddygithub.gamebuddy).
Le dépôt fournit un **widget de barre natif** et un moteur vocal/IA Python séparé.
L’ajout du plugin clone le code ; il **n’installe pas le moteur ni ses paquets Python,
ne lance pas l’installeur et ne démarre pas de second Quickshell**. Installe le moteur
une fois avec les étapes ci-dessous.

```bash
omarchy plugin add https://github.com/Roddygithub/gamebuddy.git --enable
cd ~/.config/omarchy/plugins/io.github.roddygithub.gamebuddy
./install.sh                 # à lire avant : sudo uniquement pour les paquets système manquants
gamebuddy doctor
gamebuddy                    # assistant de configuration au premier lancement
```

Clic gauche sur la tête : démarrer/afficher/masquer Buddy. Clic droit : réglages IA.
Clic du milieu : choisir le jeu. L’icône reprend les couleurs de la barre, s’atténue
quand le moteur est arrêté et change de couleur pendant l’écoute. Le systray de
l’application reste indépendant ; tu peux masquer son icône si elle fait doublon.

L’installeur crée un virtualenv, une commande, une entrée de bureau, des unités
systemd utilisateur et les raccourcis du compositeur. Il sauvegarde les fichiers
du compositeur qu’il modifie. Le timer de vérification quotidienne est activé
(notification seulement par défaut), mais pas le démarrage automatique de Buddy.
Codex, les comptes API, Ollama, voxtype ou Piper restent à configurer séparément
selon le fournisseur choisi. Python ≥3.11, Qt/PySide6, PortAudio et les dépendances
Python du projet sont nécessaires au moteur ; la capture Hyprland utilise grim.

Suppression complète (garde la configuration et la base de conversations) :

```bash
cd ~/.config/omarchy/plugins/io.github.roddygithub.gamebuddy
./install.sh uninstall
omarchy plugin remove io.github.roddygithub.gamebuddy --yes
```

Supprimer uniquement le plugin retire son widget de barre ; l’application et ses
services restent installés. Les paquets système ne sont pas supprimés automatiquement.
Détails : [validation et publication du plugin](docs/OMARCHY-PLUGIN.md).

## Utilisation au quotidien

Choisis le jeu depuis le systray (**Choisir la fenêtre du jeu**) ou le bouton 🎯 du panneau.
Sous Hyprland, la capture utilise l’identifiant de fenêtre `stableId` et `grim -T` pour
ne récupérer que le jeu, même sur un autre espace de travail. Une version récente de
Hyprland et de grim est nécessaire ; en cas d’échec, aucune capture du bureau ne la remplace.

Ce choix est mémorisé : au démarrage suivant, GameBuddy resélectionne la fenêtre si une
fenêtre de la même application et du même titre est ouverte, ou si cette application n’a
qu’une seule fenêtre. Si plusieurs fenêtres partagent l’application sans le titre enregistré,
il laisse la sélection vide au lieu de deviner.

### Contrôle autonome expérimental du jeu

Le contrôle du jeu nécessite **Hyprland**, une fenêtre de jeu sélectionnée, les captures
d’écran activées, un modèle compatible avec la vision, ainsi que `ydotool` et son service
avec accès en écriture à `/dev/uinput`. Installe et configure `ydotool` en suivant les
instructions de ta distribution. Le contrôle est désactivé à chaque démarrage. Active-le
avec le bouton 🎮 du panneau ou `gamebuddy control on` ; GameBuddy demande confirmation
à chaque activation. Désactive le bouton ou lance `gamebuddy control off` pour arrêter.
`gamebuddy status` indique si une session autonome est active.

Quand le contrôle est activé, donne à Buddy un objectif, par exemple « joue cette partie
contre le bot et essaie de gagner ». À chaque décision, Buddy reçoit une nouvelle capture
du jeu, envoie au plus une brève pression de touche (20 à 250 ms) ou un clic, puis attend
la capture suivante avant de choisir à nouveau. Les captures sont déclenchées par les
actions, elles ne forment pas un flux vidéo à fréquence fixe : chaque décision attend la
réponse du fournisseur d’IA. Cela convient mieux aux jeux au tour par tour ou lents qu’aux
combats rapides ou à la visée. La tâche s’arrête quand Buddy estime l’objectif atteint ou
bloqué, quand tu désactives le contrôle, ou après la limite de sécurité de 120 entrées ou
15 minutes. Donne un nouvel objectif pour lancer une autre tâche ; si tu as arrêté le
contrôle, réactive-le d’abord.

GameBuddy agit uniquement dans une fenêtre de jeu déjà ouverte et sélectionnée ; il ne
peut pas démarrer une autre application ni changer de fenêtre. Il peut naviguer dans les
menus du jeu sélectionné. La fenêtre doit rester au premier plan ; les clics sur le widget
GameBuddy sont refusés. Pour la voix, garde le jeu au premier plan
quand tu utilises le push-to-talk ou l’écoute mains libres ; une demande envoyée depuis le
panneau texte peut donner le focus à GameBuddy, auquel cas l’entrée sera refusée. Vérifie
les règles du jeu avant d’utiliser des entrées automatisées, surtout en multijoueur.

### Réutiliser Superwhisper

Si Superwhisper est installé, choisis `superwhisper` dans **Réglages → Voice → Speech to text**
(ou `stt = "superwhisper"` dans `[speech]`). GameBuddy lui transmet son enregistrement
et reprend le texte de la session correspondante, sans le coller dans le jeu.
Le mode de traitement, les modèles, la langue et le vocabulaire suivent les réglages de
Superwhisper ; le champ **STT model** de GameBuddy est ignoré. Le micro et les raccourcis
restent ceux de GameBuddy. Les transcriptions suivent aussi la politique d’historique de
Superwhisper. Le fournisseur IA et la voix de réponse restent configurés dans GameBuddy.

### Une voix hors ligne plus naturelle

Pour une voix française plus naturelle qu’eSpeak, installe Piper dans l’environnement
du moteur, puis télécharge une voix (environ 65 Mo pour Siwis) :

```bash
uv pip install --python ~/.local/share/gamebuddy/venv/bin/python piper-tts
~/.local/share/gamebuddy/venv/bin/python -m piper.download_voices --data-dir ~/.local/share/gamebuddy/voices fr_FR-siwis-medium
```

Dans **Réglages → Voice**, choisis `piper` et renseigne **Piper model path** avec
le chemin complet vers `~/.local/share/gamebuddy/voices/fr_FR-siwis-medium.onnx`.
Cette voix fonctionne hors ligne ; [autres voix et leurs licences](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md).

### Taille adaptative de Buddy

Par défaut, `compact_orb = "auto"` dans `[ui]` affiche une petite tête de 64 × 64
sur les écrans dont la surface utile ne dépasse pas 1280 pixels de large ou
800 pixels de haut. Ces dimensions sont en pixels logiques : la mise à l’échelle
HiDPI du bureau est donc prise en compte. Sur les écrans plus grands, l’orbe
avec texte mesure 260 × 96. Le panneau reste limité à la surface utile et la
présentation se réadapte lors d’un changement d’écran ou de résolution.

`compact_orb = true` force la petite tête ; `false` garde l’orbe avec texte.
L’icône de Buddy dans le systray est fournie comme icône symbolique monochrome :
les bureaux compatibles, dont Omarchy, l’adaptent à la couleur de leur barre.

### Choisir l’IA depuis le systray

Clic droit sur la tête de Buddy → **IA / raisonnement** : le choix actif est
indiqué en haut. Avec Codex, le sous-menu **Modèle** reprend le catalogue local
du CLI (s’il est disponible), et **Raisonnement** propose les niveaux déclarés
pour le modèle sélectionné. Les changements sont sauvegardés pour les prochains
échanges ; le menu est désactivé pendant une réponse. **Autre IA / modèle…** ouvre
l’onglet IA des réglages, avec fournisseur, modèle personnalisé et accès API.
Le raisonnement est proposé pour Codex et Anthropic ; les autres adaptateurs
n’envoient pas ce paramètre.

### Micro, raccourcis et délai de réponse

Dans **Réglages → General**, clique dans le champ du raccourci puis presse la
combinaison souhaitée. **Maintenir pour parler** enregistre jusqu’au relâchement ;
**Appuyer pour démarrer / arrêter** commence au premier appui et envoie au second.
Le raccourci d’affichage est configurable aussi. Les fragments Hyprland générés
et gérés par GameBuddy sont actualisés automatiquement, avec détection des
conflits et retour en arrière si la configuration est invalide. Sur les autres
bureaux, actualise aussi les raccourcis globaux du bureau. `gamebuddy hyprland-config`
et `sway-config` tiennent compte du mode choisi.

Le délai cumule transcription, capture, appels IA/recherche et synthèse vocale.
Les modèles Whisper déjà téléchargés sont préchargés en arrière-plan, sans
écouter le micro ni accéder au réseau. Dans l’onglet Voice, `tiny` réduit le coût
CPU au prix d’une précision potentiellement moindre ; `base` reste un compromis.
Avec le paquet Python Piper, la voix locale est préchargée et réutilisée en mémoire,
sans nouveau processus ni rechargement du modèle à chaque réponse. Le binaire Piper
reste utilisable en secours. `gamebuddy status` expose les dernières durées de
transcription, de réponse IA et de synthèse vocale (`synthesis_s`).

En conversation, Buddy reçoit une capture par question. En mode autonome, une nouvelle
capture est prise après chaque entrée ; aucun des modes n’enregistre une vidéo continue.
Par défaut, `[capture] max_width = 2560` et `jpeg_quality = 90` préservent mieux les petits noms,
portraits et nombres ; les configurations existantes gardent leurs valeurs enregistrées.
Sur Dota Underlords, les consignes distinguent plateau, banc et boutique et privilégient
un prochain coup concret. Survoler une unité pour afficher son nom aide si son portrait
reste ambigu. Les recherches web restent disponibles pour les questions qui en ont besoin.

## Fonctionnalités

- **Voix d'abord** — maintiens `Alt+V` (configurable) pour parler, ou active l'écoute mains libres. Le clavier marche aussi.
- **Il voit ton jeu** — avec un fournisseur compatible avec la vision, Buddy capture la fenêtre choisie (Hyprland, sway, wlroots générique, X11) et masque son propre widget dans l'image.
- **Recherche et connaissances** — recherche web + lecture de pages pour patch notes, méta, builds ; connaissances du modèle pour la stratégie.
- **Conversation continue** — le fil survit aux redémarrages ; la mémoire longue durée est une base SQLite locale.
- **Contenu épinglé** — builds, checklists, tableaux, liens ou vidéos restent visibles jusqu'à remplacement.
- **Réponses parlées** — TTS OpenAI, piper ou espeak-ng ; transcription OpenAI, [voxtype](https://github.com/peteonrails/voxtype) (l'outil de dictée d'Omarchy, builds GPU), faster-whisper (hors ligne) ou whisper.cpp.
- **Contrôle autonome du jeu (facultatif, expérimental)** — sous Hyprland, Buddy peut poursuivre un objectif en alternant captures récentes et entrées courtes au clavier ou à la souris, avec un arrêt accessible et des limites de durée.
- **Mode coach (optionnel, expérimental)** — observation périodique avec une porte de validation prudente : silence tant qu'une fenêtre de décision lente n'est pas clairement visible. Mesure-le sur des captures annotées avec `gamebuddy eval` — voir [docs/COACH-MODE.md](docs/COACH-MODE.md) et [evals/coach](evals/coach/README.md).
- **Multilingue** — interface disponible dans les 50 langues d’Omarchy ; Buddy répond dans la langue que tu utilises.
- **Fournisseurs** — un abonnement ChatGPT Plus/Pro (via le Codex CLI, sans clé API), Anthropic Claude, OpenAI, Ollama, ou tout endpoint compatible OpenAI.
- **Scriptable** — IPC par socket Unix et CLI (`gamebuddy ptt start`, `gamebuddy ask "…"`, `gamebuddy toggle`) : c'est ainsi que les raccourcis Hyprland et le widget de barre Omarchy le pilotent.

## Avec un abonnement ChatGPT Plus / Pro (sans clé API)

GameBuddy fonctionne avec un abonnement ChatGPT via le **Codex CLI officiel d'OpenAI**, qui se
connecte avec ton compte ChatGPT et décompte l'usage sur les limites de l'abonnement :

```bash
npm install -g @openai/codex     # ou le paquet de ta distribution
codex login                      # « Se connecter avec ChatGPT » dans le navigateur, une seule fois
```

Choisis ensuite le fournisseur `codex` dans l'assistant de démarrage, ou mets
`provider = "codex"` dans `config.toml`. Chaque question devient une exécution `codex exec`
(prompt + capture, bac à sable lecture seule, aucune session écrite) ; épinglage, mémoire et
recherche web passent par une enveloppe « actions » que GameBuddy exécute. Contreparties :
quelques secondes de latence en plus, pas de streaming, et pas d'API vocale — la voix bascule
sur des moteurs locaux (voxtype si l'outil de dictée d'Omarchy est installé, sinon faster-whisper, pour la
transcription ; piper ou espeak-ng pour la
synthèse). `./install.sh` installe faster-whisper et espeak-ng ; voxtype et Piper sont optionnels. `gamebuddy doctor` indique si Codex est
installé et connecté.

## Démarrage rapide (Arch Linux / Omarchy)

```bash
git clone https://github.com/Roddygithub/gamebuddy.git
cd gamebuddy
./install.sh
```

L'installeur ajoute les outils système via pacman (`grim`, `python`, `portaudio`, `espeak-ng`…),
crée un virtualenv isolé dans `~/.local/share/gamebuddy/venv`, lie la commande `gamebuddy` dans
`~/.local/bin`, ajoute les règles et raccourcis Hyprland dans `~/.config/hypr/`, et installe
une entrée de bureau plus un service `systemd --user` (non activé par défaut).

Ensuite :

```bash
codex login                           # ChatGPT Plus/Pro — ou export ANTHROPIC_API_KEY / OPENAI_API_KEY
gamebuddy                               # le premier lancement ouvre l'assistant de configuration
```

Widget de barre Omarchy (une icône qui affiche/masque Buddy) :

```bash
omarchy plugin add https://github.com/Roddygithub/gamebuddy.git --enable
omarchy bar put io.github.roddygithub.gamebuddy --after omarchy.clock
```

### Installation manuelle (toute distribution)

```bash
pipx install 'git+https://github.com/Roddygithub/gamebuddy.git'    # ou : uv tool install …
gamebuddy hyprland-config >> ~/.config/hypr/hyprland.conf          # utilisateurs Hyprland
gamebuddy doctor                                                    # vérifie outils, micro, clés
gamebuddy
```

Paquets système : `grim` (captures Wayland), `portaudio` (micro), en option `espeak-ng` ou
`piper` pour la voix hors ligne, `wmctrl` + ImageMagick sous X11.

## Configuration

`~/.config/gamebuddy/config.toml` (créé par `gamebuddy config init`, modifiable dans les Réglages ou
avec `gamebuddy config edit`). Les clés principales :

```toml
[general]
language = "auto"          # auto ou une langue Omarchy disponible
assistant_name = "Buddy"
personality = "coach"      # coach | friendly | concise

[ui]
compact_orb = "auto"      # auto | true | false

[hotkeys]
mode = "hold"             # hold | toggle
push_to_talk = "ALT, V"    # syntaxe des binds Hyprland
toggle_widget = "ALT, B"

[llm]
provider = "codex"         # codex (ChatGPT Plus) | anthropic | openai | ollama | openai_compatible
model = ""                 # défaut du fournisseur ; choix dans le systray ou les réglages IA
effort = "low"             # anthropic / codex : réponses rapides et peu coûteuses en jeu

[speech]
stt = "voxtype"            # openai | voxtype | faster_whisper | whispercpp | none
tts = "espeak"             # openai | piper | espeak | none

[coach]
enabled = false
model = ""                 # vide : modèle par défaut du fournisseur

[game_control]
max_actions_per_task = 120
max_task_duration_s = 900 # 15 minutes
```

`voxtype` réutilise la pile de dictée d'Omarchy (*Install > AI > Dictation*, ou `yay -S voxtype`) :
mêmes modèles Whisper que faster-whisper, mais avec ses builds GPU Vulkan/ROCm et le modèle déjà
téléchargé. Laisser `stt_model` vide pour utiliser la config de voxtype.

Pour utiliser un modèle local, choisis `provider = "ollama"`, `model = "qwen3-vl"` (vision + outils : l’épinglage reste disponible ; un modèle sans outils répond simplement sans eux),
`stt = "faster_whisper"` (`pip install 'gamebuddy[local]'`) et `tts = "piper"`. La recherche web utilise DuckDuckGo et la lecture de pages ; elle nécessite une connexion internet quand tu l’utilises.

## Bureaux et distributions

| Session | Vision du jeu | Règles d'overlay / push-to-talk | Contrôle du jeu |
|---|---|---|---|
| Hyprland | fenêtre choisie (`hyprctl` + `grim`) | `gamebuddy hyprland-config` (écrit par l'installeur) | Expérimental, avec `ydotool` |
| sway | fenêtre choisie (`swaymsg` + `grim`) | `gamebuddy sway-config` (écrit par l'installeur) | — |
| autres wlroots (river, niri, labwc…) | écran entier (`grim`) | lier `gamebuddy ptt start/stop` et `gamebuddy toggle` dans le compositeur | — |
| GNOME / KDE Wayland | écran entier (`spectacle`, `gnome-screenshot` ou le portail xdg) | raccourcis personnalisés vers les mêmes commandes ; `hotkeys.mode = "toggle"` si le bureau ne gère pas le relâchement | — |
| X11 | fenêtre choisie (`wmctrl` + ImageMagick) | écouteur global intégré (`pip install 'gamebuddy[x11]'`, `hotkeys.x11_listener = true`) | — |

`install.sh` installe les paquets système via pacman, apt, dnf ou zypper ; le reste passe par pip.
Omarchy n'apporte rien d'obligatoire : l'overlay suit le thème actif en direct et parle les 50 langues
de `omarchy language list`, et sa pile de dictée voxtype est reprise si présente.

## Mises à jour

```bash
gamebuddy update            # récupère la dernière release et réinstalle (redémarre le widget)
gamebuddy update --check    # juste vérifier
```

L'installeur active un timer utilisateur quotidien (`gamebuddy-update.timer`). Avec
`auto_update = "notify"` (défaut), le widget affiche une bulle et une entrée dans le menu de la
barre quand une nouvelle version existe ; `auto_update = "auto"` dans `[general]` (ou Réglages →
Updates) laisse le timer l'installer tout seul, `"off"` ne vérifie jamais. Les releases sont de
simples tags git publiés par GitHub Actions : pas de binaire, toujours le code source lisible.

## Hyprland

`gamebuddy hyprland-config` imprime règles et raccourcis adaptés à ta version de Hyprland
(`windowrulev2` historique, syntaxe `match:` ≥ 0.53, Lua ≥ 0.55). Le widget est une
fenêtre flottante épinglée : visible sur tous les espaces de travail et au-dessus des jeux
en fenêtré / plein écran sans bordure. La prise en charge du plein écran exclusif dépend du compositeur et du jeu.

## CLI

| Commande | Effet |
|---|---|
| `gamebuddy` | lance le widget (instance unique) |
| `gamebuddy ptt start\|stop\|toggle` | push-to-talk |
| `gamebuddy ask "quel objet ?"` | pose une question depuis un script et affiche la réponse (`--no-wait` pour ne pas attendre) |
| `gamebuddy toggle` / `show` / `hide` | visibilité du widget |
| `gamebuddy listen on\|off` | écoute mains libres |
| `gamebuddy coach on\|off` | mode coach |
| `gamebuddy control on\|off` | active le contrôle ou arrête la session en cours (Hyprland uniquement) |
| `gamebuddy eval evals/coach` | mesurer le coach sur des captures annotées |
| `gamebuddy select-window [id]` | choisit la fenêtre du jeu (`gamebuddy windows` liste les ids) |
| `gamebuddy doctor` | vérifie outils, micro, clés, version Hyprland |
| `gamebuddy memory list\|forget` | consulte ou efface la mémoire longue durée |

## Vie privée

- Les captures sont prises pour les questions quand la vision est activée, après chaque entrée d’une session autonome ou en mode Coach facultatif. Elles sont envoyées uniquement au fournisseur choisi et ne sont pas enregistrées par défaut. L’historique des conversations et les notes mémoire sont stockés dans `~/.local/share/gamebuddy/gamebuddy.db` ; `coach.save_frames` permet d’y conserver les frames candidates (200 maximum par jeu). Le dossier de données est réservé à ton compte (mode `700`), ainsi que la base et les fichiers SQLite associés (mode `600`).
- Le chargement des pages web est limité aux adresses IP publiques et chaque redirection est vérifiée. eSpeak reçoit les réponses via l'entrée standard, pas dans les arguments visibles du processus.
- Avec le fournisseur Codex, Buddy conserve la session ChatGPT mais ignore le reste de la configuration Codex de l'utilisateur et désactive le shell, la lecture d'images locales, la recherche web et les connecteurs. Seule la capture du jeu choisie est jointe.
- La transcription et la synthèse vocale utilisent les services locaux ou en ligne que tu choisis ; leur traitement suit les réglages et politiques de ces fournisseurs.
- Les réglages et clés API restent dans `~/.config/gamebuddy/config.toml` (mode `600`) ou dans ton environnement.
- Pas de télémétrie, pas de compte, pas de serveur à nous.

## État du projet

Version actuelle : **0.7.4**. GameBuddy est [publié et vérifié par un mainteneur sur le marketplace des plugins Omarchy](https://omarchyplugins.com/plugin.html?id=io.github.roddygithub.gamebuddy), au commit [`634b5be`](https://github.com/Roddygithub/gamebuddy/commit/634b5bec389f3506c72a8c476ac3c84bbd81c2ce). La vérification porte sur ce snapshot du marketplace et ne constitue pas un audit de sécurité. Le widget de barre s’installe depuis Omarchy ; le moteur Python nécessite une installation manuelle séparée. Voir la [demande de vérification](https://github.com/omacom/omarchy-plugin-marketplace/issues/16672).

Sur les autres backends utilisant une capture par région, une fenêtre qui recouvre le jeu
peut apparaître dans l’image ; Hyprland utilise la capture directe de fenêtre.
Le mode coach reste expérimental. Le son et les compositeurs réels nécessitent une session de bureau pour être vérifiés.

## Licence

MIT — voir [LICENSE](LICENSE). Projet communautaire indépendant, sans affiliation avec un éditeur de jeux ou un fournisseur d'IA.
