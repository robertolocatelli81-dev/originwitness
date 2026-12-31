# OriginWitness

**OriginWitness does not certify origin.** It records what was read, checked and signed about a supply chain, so
that someone else can check it again. It is not a certificate of origin in the customs sense, not a certification body,
and no result is a statement of compliance with Regulation (EU) 2023/1115 or any other law. `conforme` (geolocation
file) means the file has the form the published rules ask for; `pronta` (due diligence statement) means the XML body
passes this program's checks. Neither says that the EU information system will accept it, that the product is
deforestation-free, or that the operator has exercised due diligence: that remains with the operator.
Each of those two results carries this warning in its `avvertenza` field.

The package is evolving: formats, field names and results may change from one version to the next (`CHANGELOG.md`),
and the rules it reads change too (`norme/`).

**Supply-chain evidence that a third party can verify offline, years later.** One package for the checks a European
buyer has to document about a supplier: EU Deforestation Regulation (EUDR) due diligence, Italian anti-mafia white
lists and legality protocols, links to public procurement data. The records are JSON objects with a closed set of keys
(an unknown key is an error); they carry the hash of the source they were read from, and six kinds of them can be issued
as **W3C Verifiable Credentials 2.0**.

## 30 seconds

```console
$ pip install ".[vc]"                                              # from a clone of this repository

$ python -m originwitness.bilancio.gfc --file plot.geojson         # a 0.002° square (about 4.9 ha) in Jaú National Park, Brazil
{"appezzamenti": [{"pixel": 576, "pixel_bordo": 49, "pixel_bordo_foresta": 49, "pixel_foresta": 576, "tipo": "poligono"}], "pixel": 576, "pixel_bordo": 49, "pixel_bordo_foresta": 49, "pixel_foresta": 576}

$ python -m originwitness.vc chiave --uscita seed.bin                          # Ed25519
$ python -m originwitness.vc chiave --uscita pq.bin --algoritmo mldsa65       # and a post-quantum key beside it
$ python -m originwitness.vc emetti --tipo protocollo --file protocollo.json --seme seed.bin --seme pq.bin \
      --id urn:uuid:p1 --dal 2026-12-01T00:00:00Z --suite rdfc > vc.json
$ python -m originwitness.vc verifica --file vc.json --emittente did:key:z6Mk… --firmatario did:key:uk… # the keys you trust (printed by `chiave`)
{"emittente": "did:key:z6Mk…", "errors": [], "firmatari": ["did:key:uk…", "did:key:z6Mk…"], "non_valutati": [], "post_quantistica": "valida_di_un_firmatario_atteso", "status": [], "tipo": "protocollo", "verified": true}

$ python -m originwitness.vc verifica --file vc_ritoccata.json     # one threshold changed after signing
{"emittente": null, "errors": ["PROOF_VERIFICATION_ERROR: firma non valida"], "firmatari": [], "post_quantistica": "non_valida", "status": [], "tipo": "protocollo", "verified": false}
```

Anyone can make a `did:key` and sign their own credential: `verified` says the key in `emittente` signed it, and
`--emittente` makes any other signer a failure. A second proof can be added by anyone too: `post_quantistica` says
whether it is by a key named with `--firmatario`. The `did:key` above is shortened.

The input files are yours: `plot.geojson` is an EUDR geolocation file (the square above is longitude −61.800 to
−61.798, latitude −2.000 to −1.998; the same square at 10° E, 25° N in the Sahara gives `pixel_foresta` 0),
`protocollo.json` one entry of `originwitness/legalita/protocolli.json`, `vc_ritoccata.json` a copy of `vc.json` with
one threshold edited.
On 29 December 2026 the JRC server answered every request for the map with a redirect to a "temporary
unavailability of services" page: the command above then exits 2 and says the map cannot be reached, with no result.
The output shown was written here on 2 December 2026 and could not be produced again on 29 December.
The forest count reads four ranges of bytes from the 40 GB JRC map, not the file; the output (shortened above) also
carries what `bilancio.geo` found in the file, the map's ETag, the citation and the SHA-256 of every tile read. `pixel` counts the pixels whose centre is
inside the plot, `pixel_bordo` those the perimeter crosses with their centre outside.

## What is inside

| module | answers | spec |
|---|---|---|
| `bilancio.geo`, `bilancio.confini` | is this EUDR geolocation file acceptable, and inside the declared country? | module docstrings |
| `bilancio.gfc` | how many 10 m pixels of each plot were forest in 2020 (JRC GFC2020 V4) | `bilancio/GFC.md` |
| `bilancio.whisp` | what each of several 2020 forest maps says about each plot, read offline from a result of Whisp (Open Foris, FAO), and whether they disagree; never merged into one answer | `bilancio/WHISP.md` |
| `bilancio.rischio` | EUDR country risk (Implementing Regulation (EU) 2025/1093) | module docstring |
| `bilancio.dds` | build an EUDR due diligence statement valid on the official V4 XSD; each HS code checked against Annex I of the consolidated text of 18 September 2026 (Delegated Regulation (EU) 2026/2102, entries applying from 30 December 2027 included) | module docstring |
| `bilancio.sd` | build the one-time EUDR simplified declaration of a micro or small primary operator (Art. 4a, Annex III) valid on the official SD V4 XSD: geolocation, postal addresses or cadastral identifiers; low-risk country of production; HS code checked against Annex I | module docstring |
| `bilancio.conserva` | five-year retention record of a DDS and its TRACES numbers | module docstring |
| `bilancio.risposta_traces` | does the EU system know this declaration number? Reads, offline, the answer the operator saved, compares it with the retention record and makes a receipt | `bilancio/RISPOSTA_TRACES.md` |
| `bilancio.gs1` | GS1 EUDR RegulatoryNotification (Release P-2; P-3 has the same schema), build and read | `bilancio/GS1.md` |
| `legalita.white_list`, `legalita.controlla_elenco`, `legalita.dichiara_lettura` | download and keep a prefecture's white list with a receipt (URL, time, hash) and, on request, two timestamps; the program does not read the list: a person does, and the third command records what they saw, as "declared" | `legalita/WHITE_LIST.md` |
| `legalita.equivalenza`, `legalita.protocolli` | anti-mafia equivalence of a registration (art. 83-bis c.2); legality protocol facts and thresholds | `legalita/PROTOCOLLI.md` |
| `legalita.ocds` | which tender a CIG belongs to in ANAC's OCDS data, and whether a supplier won it | `legalita/OCDS.md` |
| `base.registro` | hash-chained, append-only supplier register, readable "as known at" any instant | module docstring |
| `fascicolo` | one file with everything known about a supplier on a given day, with the evidence; for each kind of statement it says "with an answer of the EU system", "number declared, not confirmed", "with a retention record" (a valid one of ours is attached), "declared by a person" (a document or a white-list receipt is kept) or "not documented" | `fascicolo/FASCICOLO.md` |
| `vc` | white-list receipt, dossier, retention record, equivalence, protocol and tender record as W3C VC 2.0, `eddsa-jcs-2022` / `eddsa-rdfc-2022`, Bitstring Status List; the command line wants a post-quantum key too (`slhdsa128-*-2024`, `mldsa44-*-2024`, `mldsa65-*-2024`, W3C draft) unless told `--solo-classica` | `vc/USCITE.md` |
| `ai` | an AI model **proposes** test cases, translations and reviews; it never touches evidence | `ai/AI.md` |

Paths are under `originwitness/`. The core needs only the Python standard library (3.10 to 3.15); optional groups:
`vc` (cryptography ≥ 50.0.0, PyLD ≥ 3.3.0), `xsd` (lxml ≥ 6.1.1),
`pq` (`vc` plus SLH-DSA ≥ 0.2.5), `ai` (anthropic). ML-DSA needs only `vc`.

## Proofs

- **W3C test suites**, run on 29 December 2026 on the code of version 0.2.0 (`conformita/RISULTATI.md`): vc-di-eddsa
  57/57; Bitstring Status List 19/19 run; VC Data Model 2.0 58/59. The one failure is a suite fixture whose
  `digestMultibase` lacks the multihash header that Data Integrity §2.3 requires.
- **Published test vectors** reproduced byte for byte: the `eddsa-jcs-2022` and `eddsa-rdfc-2022` examples of the
  EdDSA Cryptosuites Recommendation, and the SHA-384 digests of the VC 2.0 contexts. The ML-DSA-44, ML-DSA-65 and
  SLH-DSA-128s examples of the W3C Quantum-Resistant Cryptosuites editors' draft (commit 464de00, 8 December
  2026) verify, and their published hash data is reproduced (SHA-384 for ML-DSA-65); with the draft's ML-DSA seeds our proofs equal
  theirs except the randomized signature; the draft's SLH-DSA signatures are randomized, so ours are checked by
  verification, not byte equality.
- **Real data**: 105 Italian prefecture pages read; 34 200 ANAC OCDS releases (2020 and 2025), where 1 582 have a
  `date` that is not RFC 3339; known places as positive and negative controls for the forest map.
- **Ed25519 keys and signatures off the subgroup** are refused before the library's equation: a key that RFC 8032
  does not decode, of small or of mixed order, and an R of small order (rule of the common core,
  `tests/test_ed25519_ordine_20261225.py`). The library alone takes some of them.
- **Tests**: 36 test files, 567 tests, green on 31 December 2026 on our own arm64 Mac with the steps of the CI: on
  Python 3.10 to 3.15, both with the standard library alone (tests of the optional groups skipped) and with the
  optional groups and the outside files (nothing skipped); with generative inputs on the closed formats and mutation
  testing of the verification code; CI for Linux, macOS and Windows, x86_64 and arm64, with and without the
  optional groups: its results are in the Actions tab. On GitHub's macOS runners CI runs Python 3.10 and 3.15: on arm64 with
  the optional groups, on Intel with the standard library alone; every version is run on our own arm64 Mac before a release.
- **Sources watched**: `norme/sorveglia.py` follows 44 legal and technical sources (EUR-Lex Cellar, Normattiva,
  TRACES XSD, Federal Register, legislation.gov.uk, legislation.gov.au, GS1, JRC, W3C)
  and reports any change; accepted states are kept in a hash-chained register.
- **Self-updating**: every week the CI runs again, Dependabot proposes new versions of the pinned GitHub Actions
  (it also reads the optional dependencies of `pyproject.toml`, whose `>=` ranges already admit new releases),
  and `sources-drift.yml` compares the versions pinned in `SOURCES.json` (gitleaks and the newest versions the
  CI installs) with the live ones. Nothing changes by itself: an update is a reviewed commit.

## Data and licences

Code: Apache-2.0. Our specifications and data: CC BY 4.0. Data from others keeps its own licence. `REUSE.toml` says which
licence covers each file, and `NOTICE` where each piece of data comes from; large third-party datasets (JRC map, Whisp results, ANAC
OCDS, GS1 schema) are read at run time and never copied into the repository. Results carry company
identifiers, never names; VAT numbers in white-list receipts, procurement winners (some are natural persons) and
TRACES verification numbers are stored only as a two-level HMAC with the operator's key. To let someone check one
identifier the operator discloses that identifier's control value, never the key: VAT numbers are few enough to try
them all with the key. The supplier register and the dossier carry the company identifier in clear: a sole trader's
VAT number there is personal data, and an append-only register cannot erase it.

This project is not affiliated with, endorsed or certified by W3C, GS1, the European Commission, ANAC or any
prefecture: their names say what the software reads. The test-suite figures above are our own run of the public
suites, not a W3C certification. Nor is it related to Witness, the in-toto project for software supply chains
(`github.com/in-toto/witness`): the supply chains here are those of goods and of the companies that supply them.

## Limits

- White lists: this version does not read them. `controlla_elenco` downloads the document, keeps it and prints a
  receipt whose result is always `non_stabilito` ("not established"): a person opens the document, reads it, and records
  what they saw with `dichiara_lettura --trovata si|no --ruolo ROLE`. The result is "declared by a person": the
  command checks that the document is the one that was kept, not that the person read it well.
  Automatic reading was removed on 29 December 2026 and is not in the package (`legalita/WHITE_LIST.md`, 2.6).
- No outcome of a dossier is called "proved". What a person read in a white list is `positivo_dichiarato`, with the role of
  who declared it and when; the same for an outside document such as a protocol PDF. `positivo_con_scheda` needs a retention
  record of ours, and says that the record exists and is whole, not that it is about that supplier. A statement with no file
  is `non_documentato`.
- The reference number of a due diligence statement is written by the operator. In a dossier it is
  `numero_dichiarato_non_confermato` ("declared, not confirmed"), which is not a positive outcome, until the receipt of an answer
  of the EU information system is attached. This program does not connect to that system: the operator asks it, saves the
  answer, and `bilancio.risposta_traces` compares it with the retention record. The answer is not signed: **a saved answer is worth
  as much as whoever saved it**, and `positivo_con_risposta` says no more than that. The format comes from the published V4
  schemas and samples, read on 30 December 2026; no real answer has been read.
- `bilancio.whisp` reads the file the operator downloaded; it does not run Whisp and does not check the values against the maps. The
  file is not signed. Only maps whose licence was clear on 30 December 2026 are read: seven, listed in `bilancio/WHISP.md`; the
  others are named without their value, and so are the other forest maps Whisp carries that we have not examined. "In agreement"
  can mean that all of them say forest; it is not given when one of the five world maps is missing from the file. The format comes from Whisp's published
  code: no real result has been read, and the Whisp files used in the tests have invented values.
- An outside document that contains or names one of our receipts is refused (`fascicolo/FASCICOLO.md`, 2.5). Example: a text
  report that prints the receipt's `originwitness-white-list-ricevuta/0.2` line cannot be attached; attach the receipt. The outputs of
  `ocds`, `equivalenza`, `gfc` and `whisp` and the protocol records cannot be attached in this version: attach the document they come from.
- A cut or damaged JSON file of someone else whose first key is also a key of our receipts is refused as "cut receipt". Example:
  `{"url":"https://example.org/a` (cut there) is refused, while the whole `{"url":"https://example.org/a"}` is kept.
- A valid Italian VAT number here has the form and the check digit of the Ministerial Decree of 23 December 1976, and is not
  eleven zeros. This program has no list of office codes: a number with an office that does not exist is not noticed, and no number is
  checked against the tax register.
- One geolocation file holds at most 100 million compared pairs of sides. Close to the limit (96 131 040 pairs, 20
  polygons, 1.4 MB) the check took 37 seconds on one core (29 December 2026, x86_64, Python 3.11); above it the file is
  refused, after 38 seconds, and has to be split.
- ANAC's portal rejects automated requests; OCDS data is read from the Open Contracting Partnership mirror.
- GS1 EUDR Releases P-2 and P-3 are provisional drafts; the JRC map is not legally binding under the EUDR.
- The EUDR geolocation and statement checks follow the published documentation of the EU information system, read on
  30 December 2026 (release 8.2.4.1, the same pages on the production and the acceptance service): coordinates are truncated
  to 6 decimals. A file is refused here when it is wrong as written or once truncated; more than 30 decimals are refused
  too, a limit of this program. What the system does with a file is read from its documentation, not measured by
  submitting one.
- Only a FeatureCollection is accepted as the root of a geolocation file: this is what the EU documentation says ("must
  be a FeatureCollection"), not something we measured on the system.
- Longitude and latitude written in the wrong order are noticed only when the position, as written, is far from every
  country, or outside the declared one. With no country declared the result says that the place was not checked.
- Polygons of the same file that overlap get a warning in `avvisi_sovrapposizione`, with the pair and the hectares in common;
  the verdict does not change. A shared border is not an overlap, and neither is a strip as thin as the truncation to 6
  decimals (about 11 cm; twice that for two plots whose common box touches the equator, the prime meridian or the
  antimeridian): such a strip is not reported, however long it is, and many of them can add up to a measurable area. The
  common area is compared with the truncation times the length of border beside it, in the box the two plots share or in
  a band of it between two meridians, two parallels or two diagonals: a small overlap with that much border in every band
  is not reported either. Points are not compared, and neither are polygons in different files
  of one statement. The search stops after 3 million comparisons, 3 million more for the pairs that at first
  look like a shared border, or 1000 pairs, and the warning then says so.
- A polygon across the antimeridian is not split: it gets a warning in `avvisi_area`, and the area computed for it is
  wrong.
- EU VAT numbers other than Italian are checked for form only; EUID syntax is not fixed by law, the form in use is.
- RFC 3161 time-stamps are verified with the `openssl` command found on PATH, and it must be OpenSSL 3 or later:
  OpenSSL 1.1.1 and LibreSSL (the `openssl` of macOS) are not enough. With one of those, or none, no time-stamp is called
  verified: the check says that OpenSSL 3 is needed, unless it has already refused the stamp for a reason found before
  that step (another imprint, for example). Obtaining a time-stamp does not build the path to a trusted certificate, and
  works with OpenSSL 1.1.1 and LibreSSL too.
- VC 2.0 needs the `vc` group (Python ≥ 3.10); SLH-DSA proofs also need the `pq` group (SLH-DSA package, LGPL-3.0).
- The post-quantum suites follow a W3C First Public Working Draft: suite names may change before it becomes a standard.
- The default RFC 3161 time-stamp authority (freetsa.org) signs with ECDSA P-384 and SHA-512, under an RSA 4096
  certificate authority (measured 4 December 2026): not post-quantum. The OpenTimestamps proof, once completed with
  `ots upgrade`, is a chain of hash operations up to a Bitcoin block header, with no signature; until then it is a
  pending commitment of a public calendar.
- The JSON-LD context and the vocabulary have web addresses under `robertolocatelli81-dev.github.io`, served from `docs/`.
  This package never opens them; another verifier may need them.
- Verification is offline: a revoked credential still verifies against a status list older than the revocation.
  The result shows the list's `validFrom`; `--lista-non-prima` sets the oldest list you accept.
- The registers are hash chains without a signature: they show an edit in the middle, not a rewritten or shortened
  file. The anchor is outside: timestamps on a dossier, signed git history for `norme/`.
