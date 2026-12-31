# Changelog

## 0.3.0 (2026-12-31)

**Verdicts that change.** A dossier no longer calls a due diligence statement positive because its number was written down:

| evidence attached to a positive attestation | 0.2.0 | 0.3.0 |
|---|---|---|
| retention record with a TRACES number | `positivo_con_scheda` | `numero_dichiarato_non_confermato` |
| the same, with the receipt of an answer of the EU system | not possible | `positivo_con_risposta`, `numero_non_utilizzabile` or `numero_inesistente`, as the answer says |
| `dds_eudr` with an outside document (XML, PDF) | `positivo_dichiarato` | `numero_dichiarato_non_confermato` |
| retention record with no TRACES number | `positivo_con_scheda` | the same |

Of the new outcomes only `positivo_con_risposta` is a positive one. Negative attestations do not change.

- The dossier format is `originwitness-fascicolo/0.3`: each attestation has a new key, `risposta`. A 0.2 dossier is refused with the
  reason, and so is a `SupplierDossierCredential` issued from one: verify both with version 0.2.0
  (`pip install originwitness==0.2.0`), or make the dossier again from the register.
- New `bilancio.risposta_traces` (`bilancio/RISPOSTA_TRACES.md`): reads offline the answer of the EU information system on a
  declaration number (`VerifyDeclarationResponse` with its request, or the overview of a DDS or simplified declaration, V4), as
  the operator saved it, and compares it with the retention record. The program does not connect to the system. The answer is
  not signed, and the receipt says that it is worth as much as whoever saved it. The verification number and the names in the
  answer never enter the receipt.
- An outside document that names the format of this new receipt, or of the `bilancio.whisp` report, is refused, like those of the other receipts.
- New `bilancio.whisp` (`bilancio/WHISP.md`): reads offline a result of Whisp (Open Foris, FAO; versions 3.0.0a24 and 3.0.0a25),
  checks that its plots are those of the geolocation file, and keeps what each 2020 forest map says, with its licence and citation.
  Maps that disagree are reported as such; there is no single answer. Layers whose rights are not clear are named, not read.
- `bilancio.geo` compares the polygons of a file two by two and reports the pairs that have an area in common, with the
  hectares, in the new key `avvisi_sovrapposizione` (`bilancio/sovrapposizioni.py`, standard library only). It is a warning:
  no file changes from `conforme` to anything else. The same key appears in the reports of `bilancio.dds`, `bilancio.sd` and
  `bilancio.gfc`. Up to 0.2.0 only two identical polygons were noticed.
- `originwitness/base/_nucleo` is omega-nucleo-comune 0.11.1. On a Python up to 3.11 without the C module of `json`, the readers
  that use the strict JSON of the common core (the register, `bilancio.dds`, `bilancio.risposta_traces`, `fascicolo`, `vc`,
  `legalita.dichiara_lettura`) refuse digits outside 0-9 and an escape `\u` without four hexadecimal digits, which that Python
  takes; with the C module nothing changes. `bilancio.geo` and `legalita.ocds` use the other reader of the core: on that Python
  such an escape is still taken there, and in `legalita.ocds` such a digit too.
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
