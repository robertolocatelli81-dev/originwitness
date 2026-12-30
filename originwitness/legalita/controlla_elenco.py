"""Riga di comando: scarica l'elenco white list di una prefettura, lo conserva e stampa la ricevuta (indirizzo, istante,
impronta dei byte, impronta della partita IVA per cui lo si conserva), con le due marche del tempo se richieste.
Specifica: originwitness/legalita/WHITE_LIST.md.

    python -m originwitness.legalita.controlla_elenco --url https://prefettura.interno.gov.it/... --elenco iscritti \\
        --piva 00123456782 --chiave-file chiave.bin --salva elenco.pdf [--aggiornato-al 2026-11-30] [--marca]

Il programma NON legge il documento: l'esito della ricevuta è sempre «non_stabilito», lo legge una persona, che poi dichiara
che cosa ha visto con `dichiara_lettura` (la lettura automatica non fa parte di questa versione: WHITE_LIST.md, 2.6). Uscita 0: documento conservato e ricevuta stampata
(JSON); 2: argomenti, scarico o scrittura non validi; 4: ricevuta fatta ma una marca del tempo non ottenuta.
"""
import json
import sys
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

from originwitness.base import cli, file_privato

from . import marca, white_list

TEMPO = 60
MAX_DOCUMENTO = 64 * 1024 * 1024           # byte scaricati
UA = "originwitness-legalita"
INTESTAZIONI = {"last_modified": "Last-Modified", "etag": "ETag", "content_type": "Content-Type"}
USCITA = {"ricevuta", "impronta", "marche", "nota"}      # le chiavi del JSON stampato, qui e da dichiara_lettura


class _SoloPrefetture(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        white_list._url(newurl)   # un rinvio fuori dal sito delle prefetture è un rifiuto
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def scarica(url):
    """(byte, intestazioni http della ricevuta). Solo https verso i siti istituzionali delle prefetture
    (white_list.SITI_ISTITUZIONALI), anche dopo i rinvii."""
    white_list._url(url)
    apri = urllib.request.build_opener(_SoloPrefetture)
    with apri.open(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=TEMPO) as r:
        white_list._url(r.geturl())
        pezzi, n = [], 0
        while n <= MAX_DOCUMENTO and (pezzo := r.read(1 << 20)):   # a pezzi: read(tetto + 1) riserva il tetto
            pezzi.append(pezzo)
            n += len(pezzo)
        corpo = b"".join(pezzi)
        atteso = r.headers.get("Content-Length")
        # read(k) di http.client non segnala una risposta finita prima: un elenco tagliato non si conserva come intero
        if n <= MAX_DOCUMENTO and atteso is not None and atteso.strip().isdigit() and int(atteso) != n:
            raise white_list.RicevutaNonValida(f"risposta tagliata: {n} byte su {atteso.strip()} dichiarati")
        http = {}
        for k, nome in INTESTAZIONI.items():
            v = r.headers.get(nome)
            # un valore che la ricevuta non può contenere si lascia fuori, non si accorcia
            if v and len(v) <= white_list.MAX_HTTP and all(0x20 <= ord(c) != 0x7f for c in v):
                http[k] = v
    if len(corpo) > MAX_DOCUMENTO:
        raise white_list.RicevutaNonValida(f"documento di oltre {MAX_DOCUMENTO} byte")
    return corpo, http


def stampa(r, nota, marcatori, out, err):
    """Il JSON della ricevuta con le marche ottenute. -> uscita 0, o 4 se una marca manca"""
    risultato = {"ricevuta": r, "impronta": white_list.impronta(r), "marche": [], "nota": nota}
    rc = 0
    for f in marcatori:
        try:
            risultato["marche"].append(f(risultato["impronta"]))
        except marca.MarcaNonOttenuta as e:
            print(f"marca non ottenuta: {e}", file=err)
            rc = 4
    print(json.dumps(risultato, sort_keys=True), file=out)
    return rc


def esegui(argv, scarica=scarica, adesso=None, marca_rfc3161=marca.marca_rfc3161, marca_ots=marca.marca_ots,
           out=sys.stdout, err=sys.stderr):
    p = cli.Parser(prog="python -m originwitness.legalita.controlla_elenco")
    p.add_argument("--url", required=True)
    p.add_argument("--elenco", required=True, choices=sorted(white_list.ELENCHI))
    p.add_argument("--piva", required=True)
    p.add_argument("--chiave-file", required=True, help=f"file con la chiave dell'operatore (almeno "
                                                        f"{white_list.MIN_CHIAVE} byte)")
    p.add_argument("--aggiornato-al", default=None, help="data AAAA-MM-GG scritta nel documento, se c'è")
    p.add_argument("--marca", action="store_true", help="marca RFC 3161 (freetsa.org) e OpenTimestamps")
    p.add_argument("--salva", required=True, help="file dove conservare il documento scaricato: lo legge una persona")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        chiave = cli.leggi_privato("--chiave-file", a.chiave_file)
        white_list.impronta_piva(a.piva, chiave)            # partita IVA e chiave prima di andare in rete
        white_list._url(a.url)
        if a.aggiornato_al is not None:
            white_list._data(a.aggiornato_al, "aggiornato_al")
    except (OSError, ValueError) as e:
        print(f"errore: {e}", file=err)
        return 2
    try:
        corpo, http = scarica(a.url)
    except white_list.RicevutaNonValida as e:
        print(f"errore: {e}", file=err)
        return 2
    except Exception as e:   # rete, TLS, HTTP 4xx/5xx
        print(f"errore: lettura di {urlsplit(a.url).hostname} non riuscita ({type(e).__name__})", file=err)
        return 2
    letto_il = (adesso or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")   # a risposta ricevuta
    try:
        # il documento non si apre e non si interpreta: nessun esito viene da qui (white_list.ricevuta: non_stabilito)
        r = white_list.ricevuta(a.url, corpo, letto_il, http, a.aggiornato_al, a.elenco, a.piva, chiave)
    except white_list.RicevutaNonValida as e:
        print(f"errore: {e}", file=err)
        return 2
    try:
        file_privato.scrivi(a.salva, corpo)   # mai sopra un file che c'è; del solo proprietario: ha nomi di persone
    except OSError as e:
        print(f"errore: --salva: {cli.motivo(e)}", file=err)
        return 2
    return stampa(r, "documento conservato, non letto dal programma: l'esito lo stabilisce una persona",
                  (marca_rfc3161, marca_ots) if a.marca else (), out, err)


if __name__ == "__main__":
    sys.exit(esegui(sys.argv[1:]))
