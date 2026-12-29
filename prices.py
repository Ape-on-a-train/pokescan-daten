"""Preise für Karten, die TCGdex nicht kennt. Quelle: TCGCSV (https://tcgcsv.com), Marktpreise von TCGplayer.

python prices.py zuordnung DATENBANK   ordnet die Karten mit "cc:"-ID den TCGplayer-Produkten zu
                                       und schreibt zuordnung.tsv (wöchentlich)
python prices.py preise ZIEL           holt die Preise der zugeordneten Gruppen und schreibt
                                       ZIEL/preise.tsv und ZIEL/preise.json (täglich)

Zugeordnet wird nur, was eindeutig ist. Alles andere bleibt ohne Preis.
"""
import hashlib
import json
import re
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

BASE = "https://tcgcsv.com"
# TCGCSV verlangt eine eigene Kennung und eine Pause zwischen den Abrufen.
AGENT = {"User-Agent": "Schlummiscanner/1.8 (+https://github.com/Ape-on-a-train/pokescan-daten)"}
PAUSE = 0.15
CATEGORY = {"ja": 85, "en": 3}
MAPPING = Path("zuordnung.tsv")
CORPUS = "https://pokemon.cardcorpus.com/v1"


def get(path):
    for attempt in range(3):
        try:
            time.sleep(PAUSE)
            with urllib.request.urlopen(urllib.request.Request(f"{BASE}/{path}", headers=AGENT), timeout=60) as r:
                return r.read().decode("utf-8")
        except OSError:
            if attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))


def results(path):
    return json.loads(get(path))["results"]


def plain(name):
    """Name ohne Zusätze: "Umbreon VMAX - 095/069 (Alternate Art)" wird "umbreonvmax"."""
    text = (name or "").lower().replace("é", "e")
    text = re.sub(r"\s*\(.*?\)|\s+-\s+[\w/-]*\d[\w/-]*.*$", "", text)
    return re.sub(r"[^a-z0-9]", "", text)


def number(text):
    """Vergleichbare Nummer: "007/069" wird "7", "SM104a" bleibt "sm104a"."""
    match = re.fullmatch(r"([a-z]*)0*(\d+[a-z]?)", (text or "").split("/")[0].strip().lower())
    return match[1] + match[2] if match else None


def products(group):
    found = defaultdict(list)
    for p in results(f"tcgplayer/{group['categoryId']}/{group['groupId']}/products"):
        extra = {x["name"]: x["value"] for x in p["extendedData"]}
        key = number(extra.get("Number")), plain(p["name"])
        if all(key):
            found[key].append(p["productId"])
    return found


def match(cards, groups):
    """Karten eines Sets: beste Gruppe suchen, dann nur eindeutige Produkte übernehmen."""
    votes = Counter()
    for _, key in cards:
        for group, listing in groups.items():
            votes[group] += key in listing
    ranked = votes.most_common(2)
    if not ranked or ranked[0][1] < max(3, len(cards) / 2):
        return
    if len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
        return      # Zwei Gruppen passen gleich gut.
    group = ranked[0][0]
    count = Counter(key for _, key in cards)
    for card_id, key in cards:
        if len(groups[group].get(key, [])) == 1 and count[key] == 1:
            yield card_id, group, groups[group][key][0]


def build_mapping(database):
    rows = [l.split("\t") for l in (database / "card_index.tsv").read_text("utf-8").split("\n") if l]
    english = {}
    for catalog in ("japanese", "english"):
        with urllib.request.urlopen(urllib.request.Request(f"{CORPUS}/cards/{catalog}.json", headers=AGENT), timeout=120) as r:
            english.update({f"cc:{c['set']}/{c['id']}": c.get("englishName") for c in json.load(r)["cards"]})
    sets = defaultdict(list)
    for r in rows:
        if r[1].startswith("cc:"):
            key = number(r[2]), plain(english.get(r[1]))
            if all(key):
                sets[r[0], r[1].rsplit("/", 1)[0]].append((r[1], key))

    lines = []
    for lang, category in CATEGORY.items():
        listings = {g["groupId"]: products(g) for g in results(f"tcgplayer/{category}/groups")}
        if lang == "ja":
            for (l, _), cards in sets.items():
                if l == lang:
                    lines += [(c, category, g, p) for c, g, p in match(cards, listings)]
        else:       # Varianten wie SM104a: Die Nummer mit Buchstabe ist zusammen mit dem Namen einmalig.
            for (l, _), cards in sets.items():
                for card, key in cards if l == lang else []:
                    hits = [(g, p) for g, listing in listings.items() for p in listing.get(key, [])]
                    if len(hits) == 1:
                        lines.append((card, category, *hits[0]))
    before = len(MAPPING.read_text("utf-8").splitlines()) if MAPPING.exists() else 0
    if len(lines) < 0.9 * before:
        sys.exit(f"Nur {len(lines)} statt {before} Zuordnungen, Abbruch.")
    MAPPING.write_text("".join("\t".join(map(str, l)) + "\n" for l in sorted(lines)), "utf-8")
    print("Zugeordnet:", len(lines), "von", sum(len(c) for c in sets.values()))


def build_prices(target):
    target.mkdir(parents=True, exist_ok=True)
    day = get("last-updated.txt").strip()[:10]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", day), day
    mapping = [l.split("\t") for l in MAPPING.read_text("utf-8").splitlines()]
    prices = defaultdict(list)
    for category, group in sorted({(m[1], m[2]) for m in mapping}):
        for r in results(f"tcgplayer/{category}/{group}/prices"):
            if r.get("marketPrice"):
                name = re.sub(r"[^a-z0-9]+", "-", r["subTypeName"].lower()).strip("-")
                prices[str(r["productId"])].append(f"{name}={r['marketPrice']}")
    lines = [f"{m[0]}\t{m[3]}\t{';'.join(prices[m[3]])}" for m in mapping if prices.get(m[3])]
    if len(lines) < 0.3 * len(mapping):
        sys.exit(f"Nur {len(lines)} Preise für {len(mapping)} Karten, Abbruch.")
    data = (f"#{day}\n" + "\n".join(lines) + "\n").encode("utf-8")
    (target / "preise.tsv").write_bytes(data)
    (target / "preise.json").write_text(json.dumps(
        {"date": day, "cards": len(lines), "sha256": hashlib.sha256(data).hexdigest()}, indent=2) + "\n")
    print("Preise:", len(lines), "Stand", day)


if __name__ == "__main__":
    if sys.argv[1] == "zuordnung":
        build_mapping(Path(sys.argv[2]))
    else:
        build_prices(Path(sys.argv[2]))
