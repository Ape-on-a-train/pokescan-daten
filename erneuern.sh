#!/usr/bin/env bash
# Aufruf: erneuern.sh RELEASE FORMAT VERSIONSDATEI
# Lädt die letzte Datenbank des Releases, ergänzt neue Karten und veröffentlicht das Ergebnis.
set -euo pipefail
release=$1 format=$2 stand=$3
alt="alt-$release" neu="neu-$release"

mkdir "$alt" "$neu"
gh release download "$release" --pattern version.json --dir "$alt"
file=$(jq -r .file "$alt/version.json")
gh release download "$release" --pattern "$file" --dir "$alt"
echo "$(jq -r .sha256 "$alt/version.json")  $alt/$file" | sha256sum --check
unzip -q "$alt/$file" -d "$alt"

python update.py "$alt" "$neu" "$format"
[ -f "$neu/version.json" ] || exit 0

# Erst das Paket, dann version.json: Die App sieht nie ein Paket, das noch fehlt.
gh release upload "$release" "$neu"/kartendatenbank-*.zip
gh release upload "$release" "$neu/version.json" --clobber
# Nur die zwei neuesten Pakete behalten.
gh release view "$release" --json assets --jq '.assets[].name | select(startswith("kartendatenbank-"))' \
  | sort -r | tail -n +3 | xargs -r -n1 gh release delete-asset "$release" --yes
cp "$neu/version.json" "$stand"
unzip -q "$neu"/kartendatenbank-*.zip -d "$neu"
