"""Riga di comando del fascicolo del fornitore (originwitness/fascicolo/FASCICOLO.md, §4)."""
import hashlib
import json
import sys

from originwitness.base import cli, file_privato
from originwitness.legalita import marca, white_list

from . import DOCUMENTO, FascicoloNonValido, MAX_FASCICOLO, MAX_PROVA, RICEVUTA, crea, verifica


def esegui(argv, marca_rfc3161=marca.marca_rfc3161, marca_ots=marca.marca_ots, out=sys.stdout, err=sys.stderr):
    p = cli.Parser(prog="python -m originwitness.fascicolo")
    sub = p.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("crea")
    c.add_argument("--registro", required=True)
    c.add_argument("--impresa", required=True, help="SCHEMA:VALORE, per esempio PIVA_IT:00123456782")
    c.add_argument("--al", required=True, help="giorno AAAA-MM-GG")
    c.add_argument("--registrato-entro", default=None, help="AAAA-MM-GGThh:mm:ssZ (in mancanza: l'ultimo evento)")
    c.add_argument("--ricevuta", action="append", default=[], help="una ricevuta di questo progetto, nei suoi byte (ripetibile)")
    c.add_argument("--documento", action="append", default=[], help="un file di altri, di cui vale la sola impronta (ripetibile)")
    c.add_argument("--uscita", required=True)
    c.add_argument("--marca", action="store_true", help="marca RFC 3161 (freetsa.org) e OpenTimestamps")
    v = sub.add_parser("verifica")
    v.add_argument("fascicolo")
    v.add_argument("--registro", default=None)
    v.add_argument("--chiave-file", default=None, help="la chiave dell'operatore (solo l'operatore la ha)")
    v.add_argument("--controllo-file", default=None, help="il controllo della partita IVA, dato dall'operatore")
    k = sub.add_parser("controllo", help="il controllo di una partita IVA, da dare a chi verifica al posto della chiave")
    k.add_argument("--impresa", required=True, help="PIVA_IT:VALORE")
    k.add_argument("--chiave-file", required=True)
    k.add_argument("--uscita", required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if a.comando == "controllo":
        schema, _, valore = a.impresa.partition(":")
        try:
            if schema != "PIVA_IT":
                raise FascicoloNonValido("--impresa: PIVA_IT:VALORE")
            c = white_list.chiave_di_controllo(valore, cli.leggi_privato("--chiave-file", a.chiave_file))
            file_privato.scrivi(a.uscita, (c + "\n").encode("ascii"))
        except (OSError, ValueError) as e:       # FascicoloNonValido e RicevutaNonValida sono ValueError
            print(f"errore: {'--uscita: ' if isinstance(e, OSError) else ''}{cli.motivo(e)}", file=err)
            return 2
        print(json.dumps({"controllo": a.uscita}), file=out)
        return 0
    if a.comando == "crea":
        schema, _, valore = a.impresa.partition(":")
        try:
            registro = cli.leggi("--registro", a.registro, MAX_FASCICOLO)
            corpo = crea(registro, schema, valore, a.al,
                         [(tipo, cli.leggi(f"{o} (n. {n})", x, MAX_PROVA))
                          for tipo, o, file in ((RICEVUTA, "--ricevuta", a.ricevuta), (DOCUMENTO, "--documento", a.documento))
                          for n, x in enumerate(file, 1)], a.registrato_entro)
            file_privato.scrivi(a.uscita, corpo)   # mai sopra un file che c'è già; ha dentro i documenti allegati
        except (OSError, ValueError) as e:       # FascicoloNonValido e ArgomentoNonValido sono ValueError
            print(f"errore: {'--uscita: ' if isinstance(e, OSError) else ''}{cli.motivo(e)}", file=err)
            return 2
        f = json.loads(corpo)
        risultato = {"impronta": hashlib.sha256(corpo).hexdigest(), "per_tipo": f["per_tipo"], "marche": []}
        rc = 0
        if a.marca:
            for m in (marca_rfc3161, marca_ots):
                try:
                    risultato["marche"].append(m(risultato["impronta"]))
                except marca.MarcaNonOttenuta as e:
                    print(f"marca non ottenuta: {e}", file=err)
                    rc = 4
        print(json.dumps(risultato, sort_keys=True), file=out)
        return rc
    try:
        corpo = cli.leggi("fascicolo", a.fascicolo, MAX_FASCICOLO)
    except cli.ArgomentoNonValido as e:
        print(f"errore: {e}", file=err)
        return 2
    illeggibili = 0

    def accanto(leggi, opzione, percorso, *resto):      # un file che manca non copre un fascicolo già falso
        nonlocal illeggibili
        try:
            return leggi(opzione, percorso, *resto) if percorso is not None else None
        except cli.ArgomentoNonValido as e:
            print(f"errore: {e}", file=err)
            illeggibili += 1
    registro = accanto(cli.leggi, "--registro", a.registro, MAX_FASCICOLO)
    chiave = accanto(cli.leggi_privato, "--chiave-file", a.chiave_file)
    controllo = accanto(cli.leggi_privato, "--controllo-file", a.controllo_file)
    if controllo is not None:
        controllo = controllo.decode("ascii", "replace").strip()
    try:
        f = verifica(corpo, registro, chiave, controllo)
    except FascicoloNonValido as e:
        print(json.dumps({"esito": "non_valido", "motivo": str(e)}), file=out)
        return 1
    if illeggibili:
        return 2
    print(json.dumps({"esito": "valido", "impronta": hashlib.sha256(corpo).hexdigest(), "per_tipo": f["per_tipo"],
                      "attestazioni": len(f["attestazioni"]), "prove": len(f["prove"]),
                      "registro": "confrontato" if registro is not None else "non_confrontato",
                      # «confrontata» solo se una ricevuta da confrontare c'era: con la chiave e nessuna ricevuta non si
                      # è confrontato niente
                      "partita_iva": "non_confrontata" if chiave is None and controllo is None else "confrontata"
                      if any(x["controllo"] == "white_list_ricevuta" for x in f["attestazioni"]) else "nessuna_ricevuta"},
                     sort_keys=True), file=out)
    return 0


if __name__ == "__main__":
    sys.exit(esegui(sys.argv[1:]))
