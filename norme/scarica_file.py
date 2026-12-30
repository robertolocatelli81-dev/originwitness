#!/usr/bin/env python3
"""Scarica una fonte di tipo «file» seguita in norme/fonti.json e controlla che abbia lo sha256 dello stato accettato
(norme/stato.json). Uso: scarica_file.py [--verifica] <id-fonte> <file>   uscita 0 = uguale, 2 = altrimenti (file non scritto).
Con --verifica non scarica: rilegge il file che c'è già (per esempio da una cache) e lo confronta con lo stesso sha256.
Per i file che non stanno nel repo (per esempio lo schema GS1 EUDR, © GS1): si scaricano dalla fonte e si confrontano."""
import hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sorveglia as S


def main(argv):
    verifica = argv[1:2] == ["--verifica"]
    argv = argv[:1] + argv[2:] if verifica else argv
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    fonti = {f["id"]: f for f in S.carica_fonti(open(S.FONTI, encoding="utf-8").read())}
    f = fonti.get(argv[1])
    if not f or f["tipo"] != "file":
        print(f"fermo: {argv[1]!r} non è una fonte di tipo file", file=sys.stderr)
        return 2
    atteso = json.load(open(S.STATO, encoding="utf-8")).get(argv[1], {}).get("sha256")
    try:
        if verifica:
            with open(argv[2], "rb") as fh:
                corpo = fh.read()
        else:
            corpo = S.scarica(f["url"])
    except (S.Illeggibile, OSError) as e:
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    if not atteso or hashlib.sha256(corpo).hexdigest() != atteso:
        print(f"fermo: {argv[1]} ha uno sha256 diverso dallo stato accettato", file=sys.stderr)
        return 2
    if verifica:
        return 0
    try:
        with open(argv[2], "xb") as fh:
            fh.write(corpo)
    except OSError as e:                  # il file c'è già, la cartella manca: fermo con il motivo, non una traccia
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    print(f"{argv[2]}: sha256 come nello stato accettato")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
