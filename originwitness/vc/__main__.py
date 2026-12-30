"""Riga di comando delle credenziali (originwitness/vc/USCITE.md, §4). Tutto senza rete.

    python -m originwitness.vc chiave --uscita seme.bin [--algoritmo eddsa|mldsa44|mldsa65|slhdsa128]
    python -m originwitness.vc emetti --tipo ricevuta|fascicolo|conservazione|equivalenza|protocollo|ocds --file F --seme seme.bin \\
        --seme pq.bin|--solo-classica --id urn:uuid:… --dal 2026-12-02T10:00:00Z [--suite rdfc] [--stato SCOPO URL_LISTA INDICE ...]
    python -m originwitness.vc verifica --file VC.json [--emittente DID ...] [--firmatario DID ...] [--lista LISTA.json ...] \\
        [--lista-non-prima ISTANTE] [--fascicolo F]
    python -m originwitness.vc lista nuova --id URL --scopo revocation --seme seme.bin --seme pq.bin|--solo-classica \\
        --dal ISTANTE --uscita L.json
    python -m originwitness.vc lista imposta --file L.json --indice N --valore 1 --seme seme.bin \\
        --seme pq.bin|--solo-classica --dal ISTANTE --uscita L2.json

Uscita 0: fatto o credenziale valida; 1: credenziale non valida (con i motivi); 2: argomenti o file non validi.
I file si scrivono sempre nuovi (mai sopra uno che c'è); il seme nasce leggibile dal solo proprietario, e un seme che
altri utenti possono leggere non si usa. «verifica» stampa sempre l'emittente: con --emittente una credenziale
firmata da un'altra chiave è non valida, e ogni --firmatario deve avere una prova valida (una credenziale ibrida
senza la sua prova post-quantistica è allora non valida)."""
import json
import re
import sys

from originwitness.base import cli, file_privato
from originwitness.base._nucleo.jsonio import json_loads_strict

from originwitness.legalita.controlla_elenco import USCITA as USCITA_ELENCO

from . import credenziale, firma, stato, uscite

MAX_FILE = 256 * 1024 * 1024
FORME = ("jcs", "rdfc")


def _json(opzione, percorso):
    corpo = cli.leggi(opzione, percorso, MAX_FILE)
    try:
        return json_loads_strict(corpo, max_depth=64)
    except ValueError as e:
        raise ValueError(f"{opzione}: non è JSON ({e})") from None


def _indice(s):
    if not re.fullmatch("[0-9]{1,9}", s):      # int() prenderebbe anche spazi, «+», «_» e cifre non ASCII
        raise ValueError("cifre")
    return int(s)


def _scrivi(percorso, dati):
    file_privato.scrivi(percorso, dati)      # dati d'impresa: chi li vuole pubblici ne cambia i permessi


def _seme(percorso):
    s = cli.leggi_privato("--seme", percorso)
    try:
        firma._segreto(s)
    except ValueError as e:
        raise ValueError(f"--seme: {e}") from None
    return s


def _semi(percorsi, solo_classica):
    """I segreti di --seme. Una firma da conservare anni ha accanto una prova post-quantistica (USCITE.md, §6): con la
    sola Ed25519 si firma soltanto se chi chiama lo scrive."""
    semi = [_seme(s) for s in percorsi]
    if any(firma._segreto(s)[0] != "eddsa" for s in semi) == solo_classica:
        raise ValueError("--solo-classica: c'è un --seme post-quantistico" if solo_classica else
                         "--seme: manca il segreto post-quantistico; si crea con «chiave --algoritmo mldsa65» e si aggiunge "
                         "con un secondo --seme (con la sola Ed25519: --solo-classica)")
    return semi


def esegui(argv, out=sys.stdout, err=sys.stderr):
    p = cli.Parser(prog="python -m originwitness.vc")
    sub = p.add_subparsers(dest="comando", required=True)
    k = sub.add_parser("chiave")
    k.add_argument("--uscita", required=True)
    k.add_argument("--algoritmo", choices=sorted(firma.ALG), default="eddsa",
                   help="mldsa44, mldsa65 o slhdsa128: chiave post-quantistica (da aggiungere a una Ed25519, vedi --seme)")
    e = sub.add_parser("emetti")
    e.add_argument("--tipo", required=True, choices=sorted(uscite.TIPI))
    e.add_argument("--file", required=True)
    e.add_argument("--seme", required=True, action="append",
                   help="ripetibile: il primo è l'emittente, ogni altro aggiunge una prova (credenziale ibrida)")
    e.add_argument("--solo-classica", action="store_true", help="firma senza prova post-quantistica")
    e.add_argument("--id", required=True)
    e.add_argument("--dal", required=True, help="validFrom, AAAA-MM-GGThh:mm:ssZ")
    e.add_argument("--suite", choices=FORME, default="jcs", help="forma canonica delle prove")
    e.add_argument("--stato", nargs=3, action="append", default=[], metavar=("SCOPO", "URL_LISTA", "INDICE"))
    v = sub.add_parser("verifica")
    v.add_argument("--file", required=True)
    v.add_argument("--lista", action="append", default=[])
    v.add_argument("--emittente", action="append", default=None, help="did:key di cui chi verifica si fida")
    v.add_argument("--firmatario", action="append", default=None,
                   help="did:key che deve avere una prova valida (ripetibile: per una credenziale ibrida, tutte)")
    v.add_argument("--lista-non-prima", default=None, help="validFrom minimo delle liste di stato")
    v.add_argument("--fascicolo", default=None)
    lst = sub.add_parser("lista")
    lsub = lst.add_subparsers(dest="azione", required=True)
    n = lsub.add_parser("nuova")
    n.add_argument("--id", required=True)
    n.add_argument("--scopo", required=True, choices=stato.SCOPI)
    for x in (n, lsub.add_parser("imposta")):
        x.add_argument("--seme", required=True, action="append",
                       help="ripetibile: il primo è l'emittente, ogni altro aggiunge una prova (lista ibrida)")
        x.add_argument("--solo-classica", action="store_true", help="firma senza prova post-quantistica")
        x.add_argument("--dal", required=True)
        x.add_argument("--uscita", required=True)
    i = lsub.choices["imposta"]
    i.add_argument("--file", required=True)
    i.add_argument("--indice", required=True, type=_indice)
    i.add_argument("--valore", required=True, choices=("0", "1"))
    try:
        a = p.parse_args(argv)
    except SystemExit as ex:
        return 2 if ex.code else 0
    try:
        if a.comando == "chiave":
            seme, did = firma.chiave_nuova(a.algoritmo)
            file_privato.scrivi(a.uscita, seme)
            print(json.dumps({"did": did, "metodo": firma.metodo(did)}), file=out)
            return 0
        if a.comando == "emetti":
            semi = _semi(a.seme, a.solo_classica)
            if a.tipo == "fascicolo":
                doc = cli.leggi("--file", a.file, MAX_FILE)
            else:
                doc = _json("--file", a.file)
                if a.tipo == "ricevuta" and isinstance(doc, dict) and set(doc) == USCITA_ELENCO:
                    doc = doc["ricevuta"]                    # l'uscita di controlla_elenco o dichiara_lettura
            voci = []
            for scopo, url, indice in a.stato:
                if not stato.INDICE.fullmatch(indice):
                    raise ValueError("--stato: INDICE intero >= 0")
                voci.append(stato.voce(scopo, int(indice), url, f"{url}#{indice}"))
            c = uscite.credenziale_di(a.tipo, doc, semi[0], a.id, a.dal, voci,
                                      firma.suite(firma._segreto(semi[0])[0], a.suite), semi[1:])
            print(json.dumps(c, sort_keys=True), file=out)
            return 0
        if a.comando == "verifica":
            c = _json("--file", a.file)
            liste = {}
            guasti = []      # file accanto che non si leggono: non coprono una credenziale già falsa
            for n, f in enumerate(a.lista, 1):
                try:
                    l_ = _json(f"--lista (n. {n})", f)
                    if not isinstance(l_, dict) or not isinstance(l_.get("id"), str):
                        raise ValueError(f"--lista (n. {n}): una BitstringStatusListCredential con id")
                    if l_["id"] in liste:
                        raise ValueError(f"--lista (n. {n}): due liste con lo stesso id (quale vale?)")
                    liste[l_["id"]] = l_
                except ValueError as ex:
                    guasti.append(str(ex))
            fascicolo = None
            if a.fascicolo is not None:
                try:
                    fascicolo = cli.leggi("--fascicolo", a.fascicolo, MAX_FILE)
                except ValueError as ex:
                    guasti.append(str(ex))

            def carica(url):
                if url not in liste:
                    raise LookupError(f"lista {url} non data (--lista): niente rete")
                return liste[url]
            if a.lista_non_prima is not None:
                credenziale._istante(a.lista_non_prima, "--lista-non-prima")
            r = uscite.verifica(c, carica, fascicolo, emittenti=a.emittente,
                                lista_non_prima=a.lista_non_prima, firmatari=a.firmatario)
            if guasti:
                print("errore: " + "; ".join(guasti), file=err)
                # provato falso = un errore che non dipende da una lista non letta
                if all(x.startswith("STATUS_RETRIEVAL_ERROR") for x in r["errors"]):
                    return 2
            print(json.dumps(r, sort_keys=True), file=out)
            return 0 if r["verified"] else 1
        semi = _semi(a.seme, a.solo_classica)
        seme = semi[0]
        if len({firma.did_key(s) for s in semi}) != len(semi):
            raise ValueError("--seme: chiavi diverse tra loro")
        if a.azione == "nuova":
            c = stato.credenziale_lista(a.id, firma.did_key(seme), a.scopo, bytearray(stato.MIN_BIT // 8), a.dal)
        else:
            vecchia = _json("--file", a.file)
            credenziale.controlla(vecchia, periodo=False)
            # la prova deve essere della chiave dichiarata come issuer: una lista con il nostro issuer ma firmata
            # da un'altra chiave veniva riscritta e firmata da noi, e le sue revoche erano quelle dell'altro (29/12/2026)
            provate = firma.verifica(vecchia)
            credenziale.firmata_dall_emittente(vecchia, provate)
            if vecchia["issuer"] != firma.did_key(seme):
                raise ValueError("--seme: non è la chiave di chi ha emesso la lista")
            # e ogni chiave con cui si firma la nuova deve aver firmato la vecchia: una lista con la sola prova classica
            # (o falsificata rompendo quella) non diventa a doppia firma passando di qui
            if not {firma.did_key(s) for s in semi} <= {m.split("#")[0] for m in provate}:
                raise ValueError("--seme: la lista da cambiare non ha una prova valida di ognuna di queste chiavi; una lista "
                                 "con la sola firma classica si cambia con --solo-classica, o se ne fa una nuova")
            s = vecchia["credentialSubject"]
            bits = bytearray(stato.espandi(s["encodedList"]))
            if not 0 <= a.indice < len(bits) * 8:
                raise ValueError("--indice fuori dalla lista")
            stato.scrivi_bit(bits, a.indice, 1, int(a.valore))
            c = stato.credenziale_lista(vecchia["id"], vecchia["issuer"], s["statusPurpose"], bits, a.dal)
        credenziale.controlla(c, periodo=False)
        c = firma.firma(c, seme)
        for s in semi[1:]:
            c = firma.firma(c, s, aggiungi=True)
        _scrivi(a.uscita, json.dumps(c, ensure_ascii=False, sort_keys=True).encode())
        print(json.dumps({"lista": c["id"], "file": a.uscita}), file=out)
        return 0
    except (OSError, ValueError, LookupError, KeyError, TypeError) as ex:
        # ValueError comprende CredenzialeNonValida, ProvaNonValida, StatoNonValido, UscitaNonValida, JsonLdNonValido
        print(f"errore: {'--uscita: ' if isinstance(ex, OSError) else ''}{cli.motivo(ex)}", file=err)
        return 2


if __name__ == "__main__":
    sys.exit(esegui(sys.argv[1:]))
