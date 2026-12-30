# Changelog

## 0.3.0 — unreleased

- `bilancio.geo` compares the polygons of a file two by two and reports the pairs that have an area in common, with the
  hectares, in the new key `avvisi_sovrapposizione` (`bilancio/sovrapposizioni.py`, standard library only). It is a warning:
  no file changes from `conforme` to anything else. The same key appears in the reports of `bilancio.dds`, `bilancio.sd` and
  `bilancio.gfc`. Up to 0.2.0 only two identical polygons were noticed.
- `bilancio/gs1.py` said that implementing the GS1 EUDR standard is royalty-free. GS1 promises less: its own intellectual
  property royalty-free to the greatest extent possible, or when necessary under a RAND licence, and patents of third
  parties are excluded. The sentence is corrected (`bilancio/GS1.md` already said it right); no code changes.

## 0.2.0 (2026-12-30)

First public release. Earlier versions were never published.

- EUDR: checks of a geolocation file, due diligence statement (`dds`) and simplified declaration (`sd`) valid on the
  official V4 schemas, Annex I and country risk, forest cover in 2020 from the JRC map, retention record, GS1
  RegulatoryNotification.
- Italy: anti-mafia white lists of the prefectures kept with a receipt and time stamps (a person reads them and
  records what they saw: this version does not read them), equivalence of a registration, legality protocols, ANAC public
  procurement data (OCDS).
- A hash-chained supplier register, and one dossier for each supplier that says, for every statement,
  what has a retention record, what a person declared, and what has no document.
- W3C Verifiable Credentials 2.0 with Ed25519 and, beside it, a post-quantum proof (ML-DSA-44, ML-DSA-65 or
  SLH-DSA-128s). RFC 3161 and OpenTimestamps time-stamps.
- The legal and technical sources behind the rules are read again every week, and a change turns a job red.

The limits are in the README.
