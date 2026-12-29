"""Erneuert die Kartendatenbank von Schlummiscanner.

Aufruf: python update.py ALT NEU [FORMAT]
FORMAT 1 enthält nur Karten, die TCGdex kennt (App bis 1.7). FORMAT 2 (App ab 1.8) enthält
zusätzlich Karten, die es nur bei CardCorpus gibt, und eine Spalte mit der gedruckten Gesamtzahl.
ALT enthält die letzte card_index.bin/.tsv. Bekannte Karten behalten ihren Fingerabdruck,
nur für neue Karten wird ein kleines Bild geladen und danach verworfen. NEU enthält am Ende
version.json und das Paket für die App, aber nur, wenn sich etwas geändert hat.
"""
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from fingerprint import feats, load

API = "https://api.tcgdex.net/v2"
AGENT = {"User-Agent": "PokeScan-Daten/1 (woechentliche Erneuerung)"}
FEATURES = 968
PAUSE = 0.1          # Sekunden zwischen zwei Bildern je Verbindung
THREADS = 4
CORPUS = "https://pokemon.cardcorpus.com/v1"
CORPUS_IMAGE = "https://img.cardcorpus.com/s1/240/{}.avif"
MIN_KEEP = 0.98      # Liefert TCGdex plötzlich viel weniger Karten, wird abgebrochen
FORMATS = (1, 2)
VARIANT = re.compile(r"[a-z]*\d+[a-z]")     # sm104a, 157a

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


def fingerprint(image_url, mean, proj, folder):
    small = CORPUS_IMAGE.format(image_url[3:]) if image_url.startswith("cc:") else image_url + "/low.webp"
    tmp = folder / (hashlib.sha1(image_url.encode()).hexdigest() + ".tmp")
    time.sleep(PAUSE)
    try:
        tmp.write_bytes(fetch(small))
        image = load(str(tmp))
    finally:
        tmp.unlink(missing_ok=True)
    if image is None:
        return None
    a = (feats(image).astype(np.float32) - mean) @ proj.T
    a /= np.linalg.norm(a)
    code = np.round(a / np.abs(a).max() * 127).astype(np.int8)
    return np.float32(1 / np.linalg.norm(code.astype(np.float32))), code


def corpus():
    """Karten von CardCorpus (CC BY 4.0).

    Erstes Ergebnis, je Sprache und TCGdex-ID: Bildkennung und aufgedruckter Name. TCGdex führt bei
    alten japanischen Sets teils falsch übersetzte Namen, der aufgedruckte ist besser.
    Zweites Ergebnis: Karten, die TCGdex nicht kennt.
    """
    ids = json.loads(fetch(CORPUS + "/ids/tcgdex.json"))["cards"]
    result, unknown = {}, []
    for lang, catalog in (("en", "english"), ("de", "german"), ("ja", "japanese")):
        listing = json.loads(fetch(f"{CORPUS}/cards/{catalog}.json"))["cards"]
        cards = {(c["set"], c["id"]): c for c in listing}
        for tcgdex_id, pointer in ids[lang].items():
            card = cards.get((pointer["set"], pointer["id"]))
            if card and picture(card):
                result[lang, tcgdex_id] = (picture(card), card.get("name"))
        paired = {(p["set"], p["id"]) for p in ids[lang].values()}
        for key, card in cards.items():
            # Westliche Lücken sind nur Varianten wie SM104a, alles andere führt TCGdex unter eigener ID.
            wanted = lang == "ja" or (lang == "en" and VARIANT.fullmatch(card["id"]))
            if wanted and key not in paired and picture(card) and card.get("name"):
                unknown.append((lang, card))
    return result, unknown


def picture(card):
    return ((card.get("picture") or {}).get("front") or {}).get("image")


def printed_number(card):
    """Gedruckte Nummer und Gesamtzahl: 157a/145, 067/SM-P, SM104a. "No. 25" ist die Pokédex-Nummer."""
    text = (card.get("number") or {}).get("printed") or ""
    number, _, total = text.partition("/")
    return (number, total) if re.search(r"\d", number) and not number.startswith("No.") else ("", "")


def corpus_rows(unknown, used):
    """Zeilen für Karten ohne TCGdex-ID. Ihre ID beginnt mit "cc:"."""
    names = {l: {s["id"]: s["name"] for s in json.loads(fetch(f"{CORPUS}/sets/{c}.json"))["sets"]}
             for l, c in (("en", "english"), ("ja", "japanese"))}
    for lang, card in unknown:
        image = "cc:" + picture(card)
        if (lang, image) in used:
            continue
        used.add((lang, image))
        number, total = printed_number(card)
        yield [lang, f"cc:{card['set']}/{card['id']}", number, card["name"], image, names[lang].get(card["set"], ""), "", total]


def main(old, new, version_format=1):
    assert version_format in FORMATS
    new.mkdir(parents=True, exist_ok=True)
    mean, proj, known = read_index(old)
    before = len(known)
    cards = {l: json.loads(fetch(f"{API}/{l}/cards")) for l in ("en", "de", "ja")}
    sets = {l: {s["id"]: s["name"] for s in json.loads(fetch(f"{API}/{l}/sets"))} for l in cards}
    extra, unknown = corpus()
    # Hat eine Karte in einer der beiden Sprachen ein TCGdex-Bild, braucht sie keinen Ersatz.
    pictured = {c["id"] for l in ("en", "de") for c in cards[l] if c.get("image")}

    wanted, seen, spare = [], set(), {}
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
            set_id = c["id"].rsplit("-", 1)[0]
            row = [lang, c["id"], str(c["localId"]), name, url, sets[lang].get(set_id, ""), sets["de"].get(set_id, "")]
            if key in seen:
                spare[key] = row        # Deutsche Fassung, falls das englische Bild nicht ladbar ist
                continue
            seen.add(key)
            wanted.append(row)
    if version_format == 2:
        wanted = [row + [""] for row in wanted]
        spare = {key: row + [""] for key, row in spare.items()}
        wanted += corpus_rows(unknown, {(r[0], r[4]) for r in wanted})

    missing = [r for r in wanted if (r[0], r[1]) not in known]
    failed = 0

    def add(row):
        try:
            return row, fingerprint(row[4], mean, proj, new)
        except OSError as e:
            other = spare.get(row[1]) if row[0] == "en" else None
            if other:
                try:
                    entry = known.get((other[0], other[1])) or fingerprint(other[4], mean, proj, new)
                    row[:] = other
                    return row, entry
                except OSError:
                    pass
            print("Kein Bild:", row[0], row[1], e)
            return row, None

    with ThreadPoolExecutor(THREADS) as pool:
        for row, entry in pool.map(add, missing):
            if entry is None:
                failed += 1
                if failed > 300:
                    pool.shutdown(cancel_futures=True)
                    sys.exit("Zu viele Bilder nicht ladbar, Abbruch.")
            else:
                known[row[0], row[1]] = entry
    added = len(missing) - failed

    rows, scales, codes = [], [], []
    for row in wanted:
        entry = known.get((row[0], row[1]))
        if entry is None:
            continue
        rows.append("\t".join(" ".join(v.split()) for v in row))
        scales.append(entry[0]); codes.append(entry[1])

    if len(rows) < MIN_KEEP * before:
        sys.exit(f"Nur {len(rows)} statt {before} Karten, Abbruch.")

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
        "format": version_format, "version": version, "cards": len(rows),
        "file": package.name, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
    }, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 1)
