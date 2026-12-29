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
ask et dans l\'autre sens                     # se souvient de la question précédente
make 2>&1 | ask explique l\'erreur
ask -w -o notes.md les nouveautés de Python   # recherche web, copie dans un fichier
ask -i capture.png que dit cette erreur       # joint une image
ask passe sur un modèle qwen avec vision      # ask règle ask
ask                                           # mode discussion
```

Les options se placent avant la question (`ask --help`). Une apostrophe ouvre une chaîne dans le shell :
écris `\'`, mets la question entre guillemets, ou passe en mode discussion.

Les questions posées dans un même terminal forment une conversation, jusqu'à `clear`, `ask /new` ou la fermeture
du terminal. Ctrl-L n'est pas détecté. `ask --new` pose une question à part, `ask -c` reprend la dernière
conversation même après un `clear`, et `ask /config auto_continue off` rend les questions indépendantes. `--json`
part toujours de zéro. Ce suivi demande l'intégration shell posée par l'installeur.

**Échap** ou Ctrl-C annule une réponse en cours ; le texte déjà reçu reste dans la conversation. Pendant une
commande lancée par `ask`, c'est Ctrl-C.

## Commandes

Elles marchent dans le shell (`ask /memory`) comme en mode discussion (`/memory`).

| Commande | Effet |
|---|---|
| `/model [filtre]`, `/models [filtre]` | choisir, lister les modèles |
| `/use id` | changer de modèle pour la conversation en cours |
| `/agents [n°]`, `clear` | lire les échanges avec d'autres modèles |
| `/persona [nom]`, `new`, `edit`, `show`, `rm` | changer ou créer une personnalité |
| `/memory`, `add`, `rm`, `edit`, `clear` | gérer les souvenirs |
| `/new` | repartir sur une nouvelle conversation |
| `/chats [n°]`, `clear` | reprendre une conversation |
| `/record` | shell dont `ask` voit aussi les sorties |
| `/config [clef valeur]`, `/key`, `/balance` | réglages, clef API, solde |
| `/update`, `/uninstall [--purge]` | mettre à jour, désinstaller |

Un abonnement NanoGPT est détecté à la configuration : `ask` se limite alors aux modèles inclus. Pour payer à
l'usage : `ask /config base_url https://nano-gpt.com/api/v1`. La recherche web (`-w`) est facturée en plus de
l'abonnement ; elle est refusée si la clef n'autorise pas la dépense.

## Réponses et actions

`ask` répond par défaut en texte. S'il faut agir ou vérifier quelque chose, il enchaîne lui-même les commandes,
les fichiers et les images. Chaque action est triée :

| Niveau | Exemples | Ce qui se passe |
|---|---|---|
| Lecture | `ls`, `git status`, fichier du dossier courant | exécutée directement |
| Modification | `mkdir`, écrire un fichier, commande inconnue | montrée, tu confirmes |
| Risquée | `rm -r`, `sudo`, `git push --force`, fichier système ou sensible | l'IA doit d'abord la justifier, puis tu confirmes en voyant ses effets et sa raison |

Réponses possibles : `o` oui, `n` non, `t` tout accepter, `e` éditer, ou une phrase transmise au modèle.
`-y` et `t` ne valent jamais pour les actions risquées. `ask /config confirm toujours` demande aussi pour les
lectures, `risque` ne demande que pour le risqué.

Ce tri repose sur des listes de motifs et sur l'avis du modèle. C'est un garde-fou, **pas un bac à sable** :
une commande dangereuse peut passer pour une simple modification, et une commande validée a tous tes droits.

## Autres modèles

`ask` peut poser une question ou déléguer une tâche à un modèle plus puissant, et passer par un modèle doté de
vision pour lire une image. Relis ces échanges avec `ask /agents`, ou suis-les en direct avec
`ask /config show_agents on`. Les sous-agents suivent les mêmes confirmations. Ils sont choisis dans le catalogue
NanoGPT ; pour les fixer : `ask /config expert_model ID` et `ask /config vision_model ID` (`auto` pour revenir au
choix automatique). Sans abonnement, `ask` demande avant d'appeler un modèle nettement plus cher.

## Personas

La persona par défaut est prudente avec tes fichiers. Quelle que soit la persona, un socle commun donne au modèle
la distribution, la date, la langue, son propre nom et le mode d'emploi d'`ask` : `ask /persona show base`.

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
| `~/.local/share/ask/` | mémoire, conversations, échanges entre modèles |
| `~/.local/state/ask/` | journal des commandes (14 jours), cache |

## Tests

```sh
python3 -m unittest discover tests
```
