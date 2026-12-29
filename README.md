# PokéScan-Daten

Kartendatenbank für die Android-App PokéScan. Die App lädt sie über den Knopf
„Kartendatenbank aktualisieren“ aus dem [Release „daten“](../../releases/tag/daten).

- Jeden Montag sucht ein automatischer Ablauf bei [TCGdex](https://tcgdex.dev) nach neuen Karten.
  Unter „Actions“ lässt er sich auch von Hand starten.
- Karten ohne TCGdex-Bild, vor allem japanische, werden über die Zuordnung von
  [CardCorpus](https://www.cardcorpus.com) ergänzt (Daten [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/),
  hier mit den TCGdex-Daten zusammengeführt). Ihre Bildadresse beginnt mit `cc:`, danach folgt die Bildkennung.
- Enthalten sind je Karte ein Bild-Fingerabdruck (128 Byte), Name, Nummer, Set und Bildadresse.
  Kartenbilder sind nicht enthalten.
- `stand.json` zeigt, wann zuletzt geprüft wurde.

Dies ist ein privates Fan-Projekt ohne Verbindung zu Nintendo, Creatures Inc. oder GAME FREAK inc.
