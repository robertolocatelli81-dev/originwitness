"""Riga di comando: una persona ha letto l'elenco conservato da `controlla_elenco` e dichiara che cosa ha visto.
Specifica: originwitness/legalita/WHITE_LIST.md, 2.1 e 2.6.

    python -m originwitness.legalita.dichiara_lettura --conservazione uscita.json --documento elenco.pdf --piva 00123456782 \\
        --chiave-file chiave.bin --trovata si|no --ruolo operatore --salva ricevuta.json [--marca]

--conservazione è ciò che ha stampato `controlla_elenco`. Il programma non apre il documento: controlla che sia lo stesso
file (lunghezza e SHA-256) e che la ricevuta sia di quella partita IVA; che cosa c'è scritto lo dice solo --trovata. L'esito
è sempre «dichiarato da una persona», col suo ruolo e l'ora del computer. In --salva la ricevuta nei suoi byte canonici, quelli
di `fascicolo crea --ricevuta`. Uscita 0: ricevuta scritta e stampata; 2: argomenti o file non validi; 4: ricevuta fatta ma
una marca del tempo non ottenuta.
"""
import sys
from datetime import datetime, timezone

from originwitness.base import cli, file_privato, registro
from originwitness.base._nucleo.canonical import canonical_json_jcs
from originwitness.base._nucleo.jsonio import json_loads_strict

from . import marca, white_list
from .controlla_elenco import MAX_DOCUMENTO, USCITA, stampa

MAX_RICEVUTA = 1024 * 1024
TROVATA = {"si": True, "no": False}


def dichiarata(doc, corpo, piva, chiave, trovata, ruolo, il):
    """La ricevuta di `doc` (l'uscita di controlla_elenco, o la sua ricevuta) con ciò che la persona dichiara."""
    r = doc["ricevuta"] if isinstance(doc, dict) and set(doc) == USCITA else doc
    white_list.controlla(r)
    if r is not doc and doc["impronta"] != white_list.impronta(r):
        raise white_list.RicevutaNonValida("--conservazione: l'impronta non è quella della ricevuta")
    if r["esito"] != white_list.NON_STABILITO:
        raise white_list.RicevutaNonValida("--conservazione: qualcuno ha già dichiarato che cosa ha letto")
    # rifatta da capo dai byte, dalla partita IVA e dalla chiave: solo la dichiarazione può essere diversa
    nuova = white_list.ricevuta(r["url"], corpo, r["letto_il"], r["http"], r["aggiornato_al"], r["elenco"], piva, chiave,
                                trovata=trovata, ruolo=ruolo, dichiarato_il=il)
    if (nuova["sha256"], nuova["byte"]) != (r["sha256"], r["byte"]):
        raise white_list.RicevutaNonValida("--documento: non è il file conservato con questa ricevuta")
    if nuova["piva_hmac"] != r["piva_hmac"]:
        raise white_list.RicevutaNonValida("--piva: la ricevuta è di un'altra partita IVA, o fatta con un'altra chiave")
    return nuova


def esegui(argv, adesso=None, marca_rfc3161=marca.marca_rfc3161, marca_ots=marca.marca_ots, out=sys.stdout, err=sys.stderr):
    p = cli.Parser(prog="python -m originwitness.legalita.dichiara_lettura")
    p.add_argument("--conservazione", required=True, help="il JSON stampato da controlla_elenco")
    p.add_argument("--documento", required=True, help="il documento conservato, quello che la persona ha letto")
    p.add_argument("--piva", required=True)
    p.add_argument("--chiave-file", required=True, help="la chiave dell'operatore con cui è fatta la ricevuta")
    p.add_argument("--trovata", required=True, choices=sorted(TROVATA), help="la persona ha visto la partita IVA nell'elenco?")
    p.add_argument("--ruolo", required=True, choices=registro.RUOLI, help="di chi ha letto, mai un nome")
    p.add_argument("--salva", required=True, help="file nuovo dove scrivere la ricevuta")
    p.add_argument("--marca", action="store_true", help="marca RFC 3161 (freetsa.org) e OpenTimestamps")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        chiave = cli.leggi_privato("--chiave-file", a.chiave_file)
        testo = cli.leggi("--conservazione", a.conservazione, MAX_RICEVUTA)
        try:
            doc = json_loads_strict(testo, max_depth=16)
        except ValueError as e:
            raise cli.ArgomentoNonValido(f"--conservazione: non è JSON ({type(e).__name__})") from None
        il = (adesso or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
        r = dichiarata(doc, cli.leggi("--documento", a.documento, MAX_DOCUMENTO), a.piva, chiave, TROVATA[a.trovata], a.ruolo, il)
        file_privato.scrivi(a.salva, canonical_json_jcs(r))
    except (OSError, ValueError) as e:       # RicevutaNonValida e ArgomentoNonValido sono ValueError
        print(f"errore: {'--salva: ' if isinstance(e, OSError) else ''}{cli.motivo(e)}", file=err)
        return 2
    return stampa(r, "dichiarato da una persona che ha letto il documento, non provato: il programma non lo ha letto",
                  (marca_rfc3161, marca_ots) if a.marca else (), out, err)


if __name__ == "__main__":
    sys.exit(esegui(sys.argv[1:]))
