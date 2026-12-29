"""Erneuert die Kartendatenbank von PokéScan.

Aufruf: python update.py ALT NEU
ALT enthält die letzte card_index.bin/.tsv. Bekannte Karten behalten ihren Fingerabdruck,
nur für neue Karten wird ein kleines Bild geladen und danach verworfen. NEU enthält am Ende
version.json und das Paket für die App, aber nur, wenn sich etwas geändert hat.
"""
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from fingerprint import feats, load

API = "https://api.tcgdex.net/v2"
AGENT = {"User-Agent": "PokeScan-Daten/1 (woechentliche Erneuerung)"}
FEATURES = 968
PAUSE = 0.1          # Sekunden zwischen zwei Bildern, schont TCGdex
CORPUS = "https://pokemon.cardcorpus.com/v1"
CORPUS_IMAGE = "https://img.cardcorpus.com/s1/240/{}.avif"
MIN_KEEP = 0.98      # Liefert TCGdex plötzlich viel weniger Karten, wird abgebrochen
FORMAT = 1


def fetch(url, tries=3):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or attempt == tries - 1:
                raise
        except OSError:
            if attempt == tries - 1:
                raise
        time.sleep(15 * (attempt + 1))


def read_index(folder):
    raw = (folder / "card_index.bin").read_bytes()
    assert raw[:4] == b"PKIX", "Unbekanntes Format"
    n, d = np.frombuffer(raw, "<i4", 2, 4)
    at = 12
    mean = np.frombuffer(raw, "<f4", FEATURES, at); at += FEATURES * 4
    proj = np.frombuffer(raw, "<f4", d * FEATURES, at).reshape(d, FEATURES); at += d * FEATURES * 4
    scales = np.frombuffer(raw, "<f4", n, at); at += n * 4
    codes = np.frombuffer(raw, np.int8, n * d, at).reshape(n, d)
    rows = [l.split("\t") for l in (folder / "card_index.tsv").read_text("utf-8").split("\n") if l]
    assert len(rows) == n, "Index und Namensliste passen nicht zusammen"
    return mean, proj, {(r[0], r[1]): (scales[i], codes[i]) for i, r in enumerate(rows)}


def fingerprint(image_url, mean, proj, tmp):
    small = CORPUS_IMAGE.format(image_url[3:]) if image_url.startswith("cc:") else image_url + "/low.webp"
    tmp.write_bytes(fetch(small))
    image = load(str(tmp))
    if image is None:
        return None
    a = (feats(image).astype(np.float32) - mean) @ proj.T
    a /= np.linalg.norm(a)
    code = np.round(a / np.abs(a).max() * 127).astype(np.int8)
    return np.float32(1 / np.linalg.norm(code.astype(np.float32))), code


def corpus():
    """Bilder von CardCorpus (CC BY 4.0) für Karten, zu denen TCGdex kein Bild hat.

    Ergebnis je Sprache und TCGdex-ID: Bildkennung und aufgedruckter Name. TCGdex führt bei
    alten japanischen Sets teils falsch übersetzte Namen, der aufgedruckte ist besser.
    """
    ids = json.loads(fetch(CORPUS + "/ids/tcgdex.json"))["cards"]
    result = {}
    for lang, catalog in (("en", "english"), ("de", "german"), ("ja", "japanese")):
        cards = {(c["set"], c["id"]): c for c in json.loads(fetch(f"{CORPUS}/cards/{catalog}.json"))["cards"]}
        for tcgdex_id, pointer in ids[lang].items():
            card = cards.get((pointer["set"], pointer["id"]))
            image = card and ((card.get("picture") or {}).get("front") or {}).get("image")
            if image:
                result[lang, tcgdex_id] = (image, card.get("name"))
    return result


def main(old, new):
    new.mkdir(parents=True, exist_ok=True)
    mean, proj, known = read_index(old)
    cards = {l: json.loads(fetch(f"{API}/{l}/cards")) for l in ("en", "de", "ja")}
    sets = {l: {s["id"]: s["name"] for s in json.loads(fetch(f"{API}/{l}/sets"))} for l in cards}
    extra = corpus()
    # Hat eine Karte in einer der beiden Sprachen ein TCGdex-Bild, braucht sie keinen Ersatz.
    pictured = {c["id"] for l in ("en", "de") for c in cards[l] if c.get("image")}

    rows, scales, codes, seen = [], [], [], set()
    added = failed = 0
    for lang, listing in cards.items():
        for c in listing:
            url, name = c.get("image"), c["name"]
            if not url and (lang == "ja" or c["id"] not in pictured) and (lang, c["id"]) in extra:
                image, printed = extra[lang, c["id"]]
                url = "cc:" + image
                if lang == "ja" and printed:
                    name = printed
            if not url or "/tcgp/" in url:      # Pocket-Karten gibt es nur digital
                continue
            key = ("ja:" if lang == "ja" else "") + c["id"]
            if key in seen:
                continue
            entry = known.get((lang, c["id"]))
            if entry is None:
                time.sleep(PAUSE)
                try:
                    entry = fingerprint(url, mean, proj, new / "bild.tmp")
                except OSError as e:
                    print("Kein Bild:", lang, c["id"], e)
                    entry = None
                if entry is None:
                    failed += 1
                    if failed > 300:
                        sys.exit("Zu viele Bilder nicht ladbar, Abbruch.")
                    continue
                added += 1
            seen.add(key)
            set_id = c["id"].rsplit("-", 1)[0]
            row = [lang, c["id"], str(c["localId"]), name, url, sets[lang].get(set_id, ""), sets["de"].get(set_id, "")]
            rows.append("\t".join(" ".join(v.split()) for v in row))
            scales.append(entry[0]); codes.append(entry[1])
    (new / "bild.tmp").unlink(missing_ok=True)

    if len(rows) < MIN_KEEP * len(known):
        sys.exit(f"Nur {len(rows)} statt {len(known)} Karten, Abbruch.")

    head = b"PKIX" + np.array([len(rows), proj.shape[0]], "<i4").tobytes()
    data = head + mean.tobytes() + proj.tobytes() + np.array(scales, "<f4").tobytes() + np.array(codes, np.int8).tobytes()
    names = ("\n".join(rows) + "\n").encode("utf-8")
    changed = data != (old / "card_index.bin").read_bytes() or names != (old / "card_index.tsv").read_bytes()
    print(f"Karten: {len(rows)}, neu: {added}, ohne Bild: {failed}, geändert: {changed}")
    if not changed:
        return
    version = int(datetime.now(timezone.utc).strftime("%Y%m%d%H%M"))
    package = new / f"kartendatenbank-{version}.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("card_index.bin", data)
        z.writestr("card_index.tsv", names)
    raw = package.read_bytes()
    (new / "version.json").write_text(json.dumps({
        "format": FORMAT, "version": version, "cards": len(rows),
        "file": package.name, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
    }, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
