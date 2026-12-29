#!/bin/sh
# Installe « ask ».  curl -fsSL <url>/install.sh | sh
# Variables : ASK_SOURCE_URL (source), ASK_BIN_DIR (destination), ASK_NO_SETUP=1 (pas de questions)
set -eu

SOURCE_URL="${ASK_SOURCE_URL:-https://raw.githubusercontent.com/17h59/ask/main}"

say() { printf '%s\n' "$*"; }
die() { printf 'Erreur : %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

as_root() {
  if [ "$(id -u)" -eq 0 ]; then "$@"
  elif have sudo; then sudo "$@"
  elif have doas; then doas "$@"
  else die "il faut les droits root pour : $*"
  fi
}

python_ok() {
  have python3 && python3 -c 'import sys, ssl, json, termios; sys.exit(sys.version_info < (3, 8))' 2>/dev/null
}

install_python() {
  say "Python 3.8+ est absent : installation avec le gestionnaire de paquets…"
  if have apt-get; then as_root apt-get update && as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y python3 ca-certificates
  elif have dnf; then as_root dnf install -y python3 ca-certificates
  elif have yum; then as_root yum install -y python3 ca-certificates
  elif have zypper; then as_root zypper --non-interactive install python3 ca-certificates
  elif have pacman; then as_root pacman -S --needed --noconfirm python ca-certificates || die "essaie d'abord « sudo pacman -Syu », puis relance"
  elif have apk; then as_root apk add python3 ca-certificates
  elif have xbps-install; then as_root xbps-install -Sy python3 ca-certificates
  elif have eopkg; then as_root eopkg install -y python3
  elif have emerge; then as_root emerge --noreplace dev-lang/python
  elif have brew; then brew install python3
  else die "installe Python 3.8 ou plus récent, puis relance (NixOS : ajoute python3 à ta configuration)"
  fi </dev/null
  python_ok || die "Python 3.8+ reste introuvable. Ta distribution fournit peut-être une version trop ancienne."
}

fetch() {
  if have curl; then curl -fsSL "$1" -o "$2"
  elif have wget; then wget -qO "$2" "$1"
  else die "curl ou wget est nécessaire"
  fi
}

main() {
  python_ok || install_python

  if [ -n "${ASK_BIN_DIR:-}" ]; then bin="$ASK_BIN_DIR"
  elif [ "$(id -u)" -eq 0 ]; then bin=/usr/local/bin
  else bin="$HOME/.local/bin"
  fi
  mkdir -p "$bin"
  if [ -e "$bin/ask" ] && ! head -n 2 "$bin/ask" | grep -q ask-cli; then
    die "$bin/ask existe déjà et n'est pas ce programme. Choisis un autre dossier avec ASK_BIN_DIR."
  fi

  tmp=$(mktemp "$bin/.ask.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  fetch "$SOURCE_URL/ask" "$tmp" || die "téléchargement impossible : $SOURCE_URL/ask"
  python3 -c 'import sys; s = open(sys.argv[1], encoding="utf-8").read(); compile(s, "ask", "exec"); sys.exit("ask-cli" not in s[:200])' "$tmp" ||
    die "le fichier téléchargé est incomplet ou invalide"
  chmod 755 "$tmp"
  mv -f "$tmp" "$bin/ask"
  say "Installé : $bin/ask"

  "$bin/ask" --install-shell || say "Intégration shell non installée ; ask fonctionne quand même."

  if [ -z "${ASK_NO_SETUP:-}" ] && (: </dev/tty) 2>/dev/null; then
    "$bin/ask" /setup </dev/tty || say "Tu pourras terminer plus tard avec : ask /setup"
  else
    say "Configure ta clef avec : ask /setup"
  fi
  say "Ouvre un nouveau terminal pour que « ask » voie tes commandes."
}

main "$@"
