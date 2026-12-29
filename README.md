# Daten für Schlummiscanner

Kartendatenbank und Preise für die Android-App [Schlummiscanner](https://github.com/Ape-on-a-train/schlummiscanner).

| Release | Für | Inhalt |
|---|---|---|
| [daten2](../../releases/tag/daten2) | App ab 1.8 | Datenbank mit zusätzlichen Karten, tägliche Preisdatei |
| [daten](../../releases/tag/daten) | App bis 1.7 | Datenbank |

- Jeden Montag sucht ein automatischer Ablauf bei [TCGdex](https://tcgdex.dev) und
  [CardCorpus](https://www.cardcorpus.com) nach neuen Karten. Unter „Actions“ lässt er sich auch von Hand starten.
- Enthalten sind je Karte ein Bild-Fingerabdruck (128 Byte), Name, Nummer, Set und Bildadresse.
  Kartenbilder sind nicht enthalten.
- Karten und Bilder, die TCGdex fehlen, stammen von CardCorpus (Daten
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), hier mit den TCGdex-Daten zusammengeführt).
  Ihre Kennung oder Bildadresse beginnt mit `cc:`.
- `preise.tsv` enthält Marktpreise von [TCGplayer](https://www.tcgplayer.com/) in US-Dollar, bezogen über [TCGCSV](https://tcgcsv.com), nur für
  Karten ohne TCGdex-Eintrag. Ein Ablauf erneuert sie einmal täglich. `zuordnung.tsv` verbindet Karten und
  Produkte; aufgenommen wird nur, was eindeutig ist.
- `stand.json` zeigt, wann zuletzt geprüft wurde.

Dies ist ein privates Fan-Projekt ohne Verbindung zu Nintendo, Creatures Inc., GAME FREAK inc. oder TCGplayer.
