#!/usr/bin/env bash
# Bez mreže. Gitov izlaz može sadržavati adresu i zato ne smije završiti u dnevniku.
set -eu
sync_file="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/sync.sh"
temp="$(mktemp -d)"
trap 'rm -rf "$temp"' EXIT
export KATEDRA_PKG="$temp/paket"
export GIT_ALLOW_PROTOCOL=file
for url in 'https://tajna@example.org/paket.git' 'https://example.org/paket.git?token=tajna' 'ssh://git:tajna@example.org/paket.git'; do
  if out="$(KATEDRA_PKG_URL="$url" bash "$sync_file" 2>&1)"; then exit 1; fi
  [[ "$out" == *ukloni* && "$out" != *tajna* ]]
done
git init -q "$temp/izvor"
git -C "$temp/izvor" -c user.email=test@example.org -c user.name=test commit -q --allow-empty -m lokalno
KATEDRA_PKG_URL="$temp/izvor" bash "$sync_file"
git -C "$KATEDRA_PKG" remote set-url origin 'https://tajna@example.org/paket.git'
if out="$(KATEDRA_PKG_URL='' bash "$sync_file" 2>&1)"; then exit 1; fi
[[ "$out" == *ukloni* && "$out" != *tajna* ]]
KATEDRA_PKG_URL="$temp/izvor" bash "$sync_file"
[[ "$(git -C "$KATEDRA_PKG" remote get-url origin)" -ef "$temp/izvor" ]]
echo "Git adrese i lokalna sinkronizacija OK"
