#!/usr/bin/env bash
# katedra-pkg — dohvat ili osvježavanje paketa. Idempotentno; tiho kad je sve u redu.
#
#   bin/sync.sh                 # pull ako je repo tu; inače clone iz KATEDRA_PKG_URL
#   KATEDRA_PKG_URL=https://…   # remote (privatni repo: upravitelj vjerodajnica ili SSH ključ)
#   KATEDRA_PKG=~/.katedra-pkg  # odredište (zadano)
#
# Izlazni kod: 0 = paket spreman (svjež ili lokalan), 1 = adresa je neispravna ili paket nije dostupan.
# Nikad ne ruši lokalne izmjene: pull je --ff-only; ako ne prođe, ostaje lokalna kopija uz ⚠️.

set -u
DEST="${KATEDRA_PKG:-$HOME/.katedra-pkg}"
URL="${KATEDRA_PKG_URL:-}"

# Ne upisuj vjerodajnice u .git/config niti ispisuj URL ili Gitove poruke.
# SSH git@host je korisničko ime transporta. HTTPS prijavu vodi Git.
provjeri_adresu() {
  case "$1" in
    *'?'*|*'#'*|[hH][tT][tT][pP]*://*@*|*://*:*@*|-*)
      echo "⛔ katedra-pkg: ukloni vjerodajnice i parametre iz Git adrese" >&2
      return 1 ;;
  esac
}

provjeri_adresu "$URL" || exit 1

if [ -d "$DEST/.git" ]; then
  if [ -n "$URL" ] && [ "$(git -C "$DEST" remote get-url origin 2>/dev/null)" != "$URL" ]; then
    git -C "$DEST" remote set-url origin "$URL" 2>/dev/null ||
      git -C "$DEST" remote add origin "$URL" 2>/dev/null || exit 1
  fi
  provjeri_adresu "$(git -C "$DEST" remote get-url origin 2>/dev/null)" || exit 1
  # __pycache__ koje skripte ostave nisu u repou, ali blokiraju --ff-only pull kad
  # se u novoj verziji pojavi datoteka istog imena; čiste se prije pulla.
  find "$DEST" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null
  if git -C "$DEST" remote get-url origin >/dev/null 2>&1; then
    if ! git -C "$DEST" pull -q --ff-only >/dev/null 2>&1; then
      echo "⚠️ katedra-pkg: pull nije prošao — radim s lokalnom kopijom $(cat "$DEST/VERSION" 2>/dev/null)"
    fi
  fi
  exit 0
fi

if [ -n "$URL" ]; then
  if git clone -q --depth 1 "$URL" "$DEST" 2>/dev/null; then
    echo "katedra-pkg $(cat "$DEST/VERSION" 2>/dev/null) kloniran u $DEST"
    exit 0
  fi
  echo "❌ katedra-pkg: clone nije uspio (mreža/token?)"
  exit 1
fi

echo "❌ katedra-pkg: nema $DEST i KATEDRA_PKG_URL nije zadan"
exit 1
