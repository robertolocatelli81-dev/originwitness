#!/usr/bin/env python3
"""Rigenera originwitness/base/paesi_iso3166.json dalla fonte iso3166_1 di norme/fonti.json (Debian iso-codes, LGPL-2.1+), solo se
il file scaricato ha lo sha256 dello stato accettato (norme/stato.json). Uso: aggiorna_paesi.py   uscita 0 = scritto,
2 = fonte illeggibile, sha256 diverso dallo stato accettato o contenuto fuori formato."""
import hashlib, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sorveglia as S

USCITA = os.path.join(os.path.dirname(S.QUI), "originwitness", "base", "paesi_iso3166.json")


def codici(corpo):
    voci = json.loads(corpo)["3166-1"]
    out = sorted({v["alpha_2"] for v in voci})
    if len(out) != len(voci) or not all(re.fullmatch(r"[A-Z]{2}", c) for c in out):
        raise ValueError("iso_3166-1.json: codici alfa-2 doppi o fuori formato")
    return out


def main(argv):
    if len(argv) != 1:                                # nessun argomento: un argomento ignorato sarebbe un errore muto
        print(__doc__, file=sys.stderr)
        return 2
    fonte = {f["id"]: f for f in S.carica_fonti(open(S.FONTI, encoding="utf-8").read())}["iso3166_1"]
    atteso = json.load(open(S.STATO, encoding="utf-8")).get("iso3166_1")
    if not atteso:
        print("fermo: iso3166_1 non è nello stato accettato (sorveglia.py check, poi accetta)", file=sys.stderr)
        return 2
    try:
        corpo = S.scarica(fonte["url"])
        if hashlib.sha256(corpo).hexdigest() != atteso["sha256"]:
            print("fermo: la fonte ha uno sha256 diverso dallo stato accettato", file=sys.stderr)
            return 2
        cc = codici(corpo)
    except (S.Illeggibile, ValueError, KeyError) as e:
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    d = {"fonte": "iso3166_1", "sha256_fonte": atteso["sha256"], "licenza": "LGPL-2.1-or-later (Debian iso-codes)",
         "origine": "data/iso_3166-1.json di Debian iso-codes, SPDX-FileCopyrightText: 2016 Dr. Tobias Quathamer",
         "modifiche": "file derivato: solo i codici alfa-2 del file di origine, in ordine (norme/aggiorna_paesi.py)",
         "codici": cc}
    with open(USCITA, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(cc)} codici in {USCITA}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
