"""Prova facoltativa di originwitness/base/identificativi.py su codici veri, dati da un'altra fonte. Con la rete:

    python3 norme/prova_gleif.py

Legge 100 record di imprese italiane dall'API pubblica di GLEIF (dati CC0 1.0; categoria GENERAL: nessuna ditta
individuale) e controlla ogni LEI e ogni codice fiscale di 11 cifre. Non scrive niente: quei codici non stanno nel
repository, dove i test ne usano di inventati (tests/aiuti.py). Uscita 0: tutti validi; 1: uno no; 2: non letto."""
import json
import os
import re
import sys

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import sorveglia  # noqa: E402
from originwitness.base import identificativi as I  # noqa: E402

INDIRIZZO = ("https://api.gleif.org/api/v1/lei-records?filter%5Bentity.legalAddress.country%5D=IT"
             "&filter%5Bentity.category%5D=GENERAL&page%5Bsize%5D=100")
MINIMO = 20                                 # con meno codici la prova non direbbe niente


def main(get=sorveglia.scarica):
    try:
        righe = json.loads(get(INDIRIZZO))["data"]
        lei = [r["id"] for r in righe]
        cf = [c for r in righe if re.fullmatch("[0-9]{11}", c := r["attributes"]["entity"].get("registeredAs") or "")]
    except (sorveglia.Illeggibile, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"GLEIF non letto: {type(e).__name__}", file=sys.stderr)
        return 2
    if min(len(lei), len(cf)) < MINIMO:
        print(f"troppo pochi: {len(lei)} LEI e {len(cf)} codici fiscali", file=sys.stderr)
        return 2
    male = sum(not I.lei_valido(x) for x in lei) + sum(not I.piva_valida(x) for x in cf)
    print(f"{len(lei)} LEI e {len(cf)} codici fiscali di 11 cifre, {male} non validi")
    return 1 if male else 0


if __name__ == "__main__":
    sys.exit(main())
