# ask

Un LLM dans ton terminal, via l'API [NanoGPT](https://nano-gpt.com). Il connaît ton historique, peut agir
sur ta machine (avec ton accord) et se souvient de ce qui compte.

## Installer

```sh
curl -fsSL https://raw.githubusercontent.com/17h59/ask/main/install.sh | sh
```

L'installeur ajoute Python 3 s'il manque (apt, dnf, yum, zypper, pacman, apk, xbps, eopkg, emerge, brew),
place `ask` dans `~/.local/bin`, branche bash, zsh et fish, puis demande ta clef et ton modèle.

## Utiliser

```sh
ask comment trouver les gros fichiers
ask pourquoi ma dernière commande a échoué
ask renomme toutes les photos de ce dossier par date
ask -c et dans l\'autre sens                  # poursuit la conversation
make 2>&1 | ask explique l\'erreur
ask -w -o notes.md les nouveautés de Python   # recherche web, copie dans un fichier
ask                                           # mode discussion
```

Les options se placent avant la question (`ask --help`). Une apostrophe ouvre une chaîne dans le shell :
écris `\'`, mets la question entre guillemets, ou passe en mode discussion.

## Commandes

Elles marchent dans le shell (`ask /memory`) comme en mode discussion (`/memory`).

| Commande | Effet |
|---|---|
| `/model [filtre]`, `/models [filtre]` | choisir, lister les modèles |
| `/persona [nom]`, `new`, `edit`, `show`, `rm` | changer ou créer une personnalité |
| `/memory`, `add`, `rm`, `edit`, `clear` | gérer les souvenirs |
| `/chats [n°]`, `clear` | reprendre une conversation |
| `/record` | shell dont `ask` voit aussi les sorties |
| `/config [clef valeur]`, `/key`, `/balance` | réglages, clef API, solde |
| `/update`, `/uninstall [--purge]` | mettre à jour, désinstaller |

Un abonnement NanoGPT est détecté à la configuration : `ask` se limite alors aux modèles inclus. Pour payer à
l'usage : `ask /config base_url https://nano-gpt.com/api/v1`. La recherche web (`-w`) est facturée en plus de
l'abonnement ; elle est refusée si la clef n'autorise pas la dépense.

## Actions

Chaque commande et chaque écriture est montrée avant d'être faite : `o` oui, `n` non, `t` tout accepter,
`e` éditer. Tu peux aussi répondre par une phrase, elle est transmise au modèle. `-y` accepte d'avance, sauf
pour les actions repérées comme risquées (`rm -r`, `dd`, `git push --force`…) et les fichiers sensibles.
Ce repérage est un garde-fou, **pas un bac à sable** : une commande validée a tous tes droits.
Les fichiers du dossier courant sont lus sans demander, sauf ceux qui ont l'air sensibles.

## Ce qui part chez NanoGPT

Ta question, les 30 dernières commandes du terminal, tes souvenirs, le dossier courant et, dans tmux ou
`/record`, les dernières sorties. Les secrets reconnaissables de l'historique et de l'écran sont masqués, au
mieux : vérifie avec `ask --show-context`. Une commande précédée d'une espace n'est pas journalisée (dans bash,
il faut `HISTCONTROL=ignorespace` ou `ignoreboth`). Le contenu des fichiers et les sorties de commandes de
l'agent ne sont **pas** masqués.

- Pour une question : `--no-history`, `--no-memory`, `--no-tools`
- Pour toujours : `ask /config history_lines 0`, `ask /config terminal_output off`

## Fichiers

| Emplacement | Contenu |
|---|---|
| `~/.config/ask/` | réglages, clef API, personas |
| `~/.local/share/ask/` | mémoire, conversations |
| `~/.local/state/ask/` | journal des commandes (14 jours), cache |

## Tests

```sh
python3 -m unittest discover tests
```
