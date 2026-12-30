"""Legame CIG → processo di gara nei dati OCDS di ANAC, letto con data e impronta (specifica: originwitness/legalita/OCDS.md).

Fonte: «Italy ANAC» nel registro dei dati dell'Open Contracting Partnership (publication 117, prefisso OCID
`ocds-hu01ve`, raccolta mensile; licenza dell'editore dichiarata: CC BY 4.0). Il portale ANAC respinge le richieste
automatiche (letto il 2/12/2026): si legge la copia dell'OCP e la ricevuta dice quale file, con la sua SHA-256.

La ricevuta tiene il CIG, l'OCID, la release, l'ente appaltante (codice fiscale di 11 cifre: un ente), l'importo del
lotto e le aggiudicazioni; gli aggiudicatari entrano SOLO come impronta HMAC con la chiave dell'operatore, perché
tra loro ci sono persone fisiche (misurato nel 2020 e nel 2025: 334 voci con un codice fiscale personale su 14 532,
298 identificativi distinti su 4 227).
Le regole OCDS 1.1 che la release non rispetta sono elencate in `controlli_ocds`: la ricevuta dice com'è il dato,
non lo corregge."""
import gzip
import zlib
import hashlib
import hmac
import io
import json
import os
import re
import stat
from decimal import Decimal, InvalidOperation

from originwitness.base import cli, impronte
from originwitness.base._nucleo.canonical import canonical_json_jcs
from originwitness.base._nucleo.jsonio import json_loads_bounded

from . import white_list

FORMATO = "originwitness-ocds-ricevuta/0.1"
PREFISSO = "ocds-hu01ve-"
CIG = re.compile(r"[0-9A-Z]{10}")
OCID = re.compile(r"ocds-hu01ve-[0-9]{1,12}")
ENTE = re.compile(r"[0-9]{11}")
# date-time di RFC 3339 (OCDS 1.1: «date-time»)
DATA_ORA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})")
CONTESTO_HMAC = b"originwitness-ocds/fornitore/0.1\x00"
MAX_RIGA = 16 * 1024 * 1024
MAX_ESPANSO = 4 * 1024 * 1024 * 1024
CHIAVI = {"formato", "cig", "ocid", "release_id", "release_date", "ente_appaltante", "importo_lotto",
          "aggiudicazioni", "controlli_ocds", "fonte"}


class OcdsNonValido(ValueError):
    pass


def _id_byte(identificativo):
    if not isinstance(identificativo, str) or not identificativo or len(identificativo) > 64:
        raise OcdsNonValido("identificativo del fornitore: testo da 1 a 64 caratteri")
    # surrogatepass: un «\ud800» isolato è JSON valido e sta nei dati; l'impronta resta definita, senza eccezione
    return identificativo.encode("utf-8", "surrogatepass")


def controllo_fornitore(identificativo, chiave):
    """Il «controllo» di questo solo identificativo (originwitness/base/impronte.py): l'operatore lo mostra, con
    l'identificativo, a chi deve ricalcolare l'impronta; la chiave non si mostra mai."""
    dato = _id_byte(identificativo)
    if not isinstance(chiave, bytes) or len(chiave) < white_list.MIN_CHIAVE:
        raise OcdsNonValido(f"chiave: almeno {white_list.MIN_CHIAVE} byte")
    return impronte.controllo(chiave, CONTESTO_HMAC, dato)


def impronta_fornitore(identificativo, chiave=None, controllo=None):
    """Impronta a due livelli dell'identificativo, dalla chiave dell'operatore o dal «controllo» dell'identificativo."""
    if (chiave is None) == (controllo is None):
        raise OcdsNonValido("la chiave dell'operatore oppure il controllo dell'identificativo, uno dei due")
    try:
        return impronte.da_controllo(controllo_fornitore(identificativo, chiave) if controllo is None else controllo,
                                     CONTESTO_HMAC, _id_byte(identificativo))
    except OcdsNonValido:
        raise
    except ValueError as e:
        raise OcdsNonValido(str(e)) from None


def _senza_doppie(coppie):
    d = dict(coppie)
    if len(d) != len(coppie):         # con una chiave ripetuta json.loads tiene l'ultima: quale «awards» vale?
        raise ValueError("chiave ripetuta")
    return d


def _righe(corpo):
    if corpo[:2] == b"\x1f\x8b":
        f = gzip.GzipFile(fileobj=io.BytesIO(corpo))
    else:
        f = io.BytesIO(corpo)
    letti = 0
    try:
        while True:
            riga = f.readline(MAX_RIGA + 1)
            if not riga:
                return
            letti += len(riga)
            if len(riga) > MAX_RIGA or letti > MAX_ESPANSO:
                raise OcdsNonValido("riga o file espanso oltre il limite")
            yield riga
    except (OSError, EOFError, zlib.error) as e:      # zlib.error: un flusso deflate rotto dentro un gzip dall'intestazione buona
        raise OcdsNonValido(f"file non leggibile ({type(e).__name__})") from None


def _importo(v, dove, problemi):
    """L'importo in euro con due decimali; None se manca. Se c'è ma non si legge (valuta diversa, NaN, infinito, non
    numero) è None E il problema va in controlli_ocds: corrotto non è assente."""
    if v is None:
        return None
    if not isinstance(v, dict) or v.get("currency") != "EUR" or isinstance(v.get("amount"), bool) \
            or not isinstance(v.get("amount"), (int, float)):
        problemi.append(f"{dove}: importo presente ma non in euro o non numerico")
        return None
    try:
        d = Decimal(str(v["amount"]))
        if d.is_finite() and abs(d) < Decimal("1e15") and d == d.quantize(Decimal("0.01")):   # mai arrotondare
            return str(d.quantize(Decimal("0.01")))
    except InvalidOperation:  # classe-ok: C9 il problema è registrato qui sotto, non perso
        pass
    problemi.append(f"{dove}: importo non leggibile ({v['amount']!r})"[:200])
    return None


def controlli_ocds(r):
    """Le regole OCDS 1.1 (campi obbligatori della release e loro forma) che la release non rispetta."""
    p = []
    for k in ("ocid", "id", "date", "tag", "initiationType"):
        if k not in r:
            p.append(f"{k}: assente (obbligatorio)")
    if "date" in r and not (isinstance(r["date"], str) and DATA_ORA.fullmatch(r["date"])):
        p.append("date: non è un date-time RFC 3339")
    if "ocid" in r and not (isinstance(r["ocid"], str) and r["ocid"].startswith(PREFISSO)):
        p.append(f"ocid: senza il prefisso {PREFISSO}")
    if "initiationType" in r and r["initiationType"] != "tender":
        p.append("initiationType: diverso da «tender»")
    return p


def _argomenti(cig, url, letto_il, chiave):
    if not (isinstance(cig, str) and CIG.fullmatch(cig)):
        raise OcdsNonValido("CIG: 10 caratteri, cifre e lettere maiuscole")
    if not (isinstance(url, str) and url.startswith("https://") and len(url) <= 500 and " " not in url):
        raise OcdsNonValido("url: https, al più 500 caratteri")
    try:
        white_list._istante(letto_il, "letto_il")
    except white_list.RicevutaNonValida as e:
        raise OcdsNonValido(str(e)) from None
    impronta_fornitore("x", chiave)                     # chiave giusta prima di leggere


def cerca(corpo, cig, url, letto_il, chiave):
    """La ricevuta del CIG nel file OCDS (bytes, .jsonl o .jsonl.gz). OcdsNonValido se il CIG non c'è o il file non
    si legge; più release con lo stesso CIG: rifiuto (nel dato misurato non accade)."""
    _argomenti(cig, url, letto_il, chiave)
    trovate, n, segno = [], 0, cig.encode()
    for riga in _righe(corpo):
        n += 1
        try:                    # ogni riga, anche senza il CIG nei byte: può essere tagliata o averlo scritto con \\u; annidamento limitato (mai RecursionError) e chiavi ripetute rifiutate
            r = json_loads_bounded(riga, max_depth=64, object_pairs_hook=_senza_doppie)
        except ValueError as e:
            raise OcdsNonValido(f"riga {n}: non è JSON ({type(e).__name__})") from None
        gara = r.get("tender") if isinstance(r, dict) else None
        lotti = gara.get("lots") if isinstance(gara, dict) else None
        storti = not isinstance(r, dict) or not isinstance(gara, (dict, type(None))) or not (
            lotti is None or isinstance(lotti, list) and all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in lotti))
        if storti and (segno in riga or cig in json.dumps(r)):
            raise OcdsNonValido(f"riga {n}: nomina il CIG, ma tender.lots non è un elenco di lotti con il loro id")
        if not storti and any(x["id"] == cig for x in lotti or []):
            trovate.append(r)
    if not trovate:
        raise OcdsNonValido(f"CIG {cig} non presente nel file ({n} release lette)")
    if len(trovate) > 1:
        raise OcdsNonValido(f"CIG {cig} in {len(trovate)} release: ricevuta non univoca")
    r = trovate[0]
    lotto = next(x for x in r["tender"]["lots"] if x["id"] == cig)
    problemi = controlli_ocds(r)

    def nota(testo):
        if testo not in problemi:
            problemi.append(testo)
    aggiudicazioni = []
    piu_lotti = len(r["tender"]["lots"]) > 1
    premi = r.get("awards")
    if not isinstance(premi, (list, type(None))):
        nota("awards: non è un elenco, nessuna aggiudicazione letta")
    for a in premi if isinstance(premi, list) else []:
        if not isinstance(a, dict):
            nota("awards: una voce non è un oggetto, non letta")
            continue
        rel = a.get("relatedLots")
        if rel is not None and not (isinstance(rel, list) and all(isinstance(x, str) for x in rel)):
            nota("awards: relatedLots non è un elenco di testi, aggiudicazione non attribuita a questo CIG")
            continue
        if rel and cig not in rel:
            continue
        if not rel and piu_lotti:      # di quale lotto è? Non si attribuisce a questo CIG, e la ricevuta lo dice
            nota("awards: aggiudicazione senza relatedLots in una gara con più lotti, non attribuita a questo CIG")
            continue
        voci = a.get("suppliers")
        buoni = [s["id"] for s in (voci if isinstance(voci, list) else [])
                 if isinstance(s, dict) and isinstance(s.get("id"), str) and 0 < len(s["id"]) <= 64]
        if voci is not None and not (isinstance(voci, list) and len(buoni) == len(voci)):
            nota("awards.suppliers: un aggiudicatario senza identificativo leggibile, non riportato")
        aggiudicazioni.append({
            "importo": _importo(a.get("value"), "awards.value", problemi),
            "stato": a["status"] if isinstance(a.get("status"), str) and len(a["status"]) <= 40 else None,
            "fornitori_hmac": sorted(impronta_fornitore(s, chiave) for s in buoni)})
    buyer = r.get("buyer", {}).get("id") if isinstance(r.get("buyer"), dict) else None
    ricevuta = {
        "formato": FORMATO, "cig": cig,
        "ocid": r["ocid"] if isinstance(r.get("ocid"), str) and OCID.fullmatch(r["ocid"]) else None,
        "release_id": r["id"] if isinstance(r.get("id"), str) and len(r["id"]) <= 200 else None,
        "release_date": r["date"] if isinstance(r.get("date"), str) and len(r["date"]) <= 64 else None,
        "ente_appaltante": buyer if isinstance(buyer, str) and ENTE.fullmatch(buyer) else None,
        "importo_lotto": _importo(lotto.get("value"), "lots.value", problemi),
        "aggiudicazioni": aggiudicazioni,
        "controlli_ocds": problemi,
        "fonte": {"url": url, "sha256": hashlib.sha256(corpo).hexdigest(), "letto_il": letto_il, "release": n}}
    return controlla(ricevuta)


def controlla(r):
    """La ricevuta se è nella forma chiusa; altrimenti OcdsNonValido."""
    if not isinstance(r, dict) or set(r) != CHIAVI or r["formato"] != FORMATO:
        raise OcdsNonValido(f"chiavi: esattamente {sorted(CHIAVI)}, formato {FORMATO}")
    if not (isinstance(r["cig"], str) and CIG.fullmatch(r["cig"])):
        raise OcdsNonValido("cig")
    for k, rx in (("ocid", OCID), ("ente_appaltante", ENTE)):
        if r[k] is not None and not (isinstance(r[k], str) and rx.fullmatch(r[k])):
            raise OcdsNonValido(f"{k}: nella forma attesa o null")
    for k, m in (("release_id", 200), ("release_date", 64)):
        if r[k] is not None and not (isinstance(r[k], str) and 0 < len(r[k]) <= m):
            raise OcdsNonValido(f"{k}: testo o null")
    imp = re.compile(r"-?(0|[1-9][0-9]*)\.[0-9]{2}")
    if r["importo_lotto"] is not None and not (isinstance(r["importo_lotto"], str) and imp.fullmatch(r["importo_lotto"])):
        raise OcdsNonValido("importo_lotto: euro con due decimali o null")
    if not isinstance(r["aggiudicazioni"], list):
        raise OcdsNonValido("aggiudicazioni: elenco")
    for a in r["aggiudicazioni"]:
        if not isinstance(a, dict) or set(a) != {"importo", "stato", "fornitori_hmac"}:
            raise OcdsNonValido("aggiudicazioni: {importo, stato, fornitori_hmac}")
        if a["importo"] is not None and not (isinstance(a["importo"], str) and imp.fullmatch(a["importo"])):
            raise OcdsNonValido("aggiudicazioni.importo")
        if a["stato"] is not None and not (isinstance(a["stato"], str) and 0 < len(a["stato"]) <= 40):
            raise OcdsNonValido("aggiudicazioni.stato")
        f = a["fornitori_hmac"]
        if not isinstance(f, list) or f != sorted(f) or not all(isinstance(x, str) and white_list.ESA.fullmatch(x)
                                                               for x in f):
            raise OcdsNonValido("aggiudicazioni.fornitori_hmac: impronte ordinate")
    if not isinstance(r["controlli_ocds"], list) or not all(isinstance(x, str) and len(x) <= 200
                                                             for x in r["controlli_ocds"]):
        raise OcdsNonValido("controlli_ocds: elenco di testi")
    f = r["fonte"]
    if not (isinstance(f, dict) and set(f) == {"url", "sha256", "letto_il", "release"}
            and isinstance(f["url"], str) and f["url"].startswith("https://")
            and isinstance(f["sha256"], str) and white_list.ESA.fullmatch(f["sha256"])
            and type(f["release"]) is int and f["release"] >= 1):
        raise OcdsNonValido("fonte: {url https, sha256, letto_il, release}")
    try:
        white_list._istante(f["letto_il"], "fonte.letto_il")
    except white_list.RicevutaNonValida as e:
        raise OcdsNonValido(str(e)) from None
    try:
        canonical_json_jcs(r)             # ciò che è valido ha un'impronta (interi sotto 2^53, niente surrogati isolati)
    except ValueError as e:
        raise OcdsNonValido(f"senza forma canonica JCS ({e})") from None
    return r


def aggiudicataria(r, identificativo, chiave=None, controllo=None):
    """True se l'impresa (partita IVA o codice fiscale) è tra i fornitori di un'aggiudicazione ATTIVA della ricevuta
    (status «active» di OCDS 1.1: un'aggiudicazione annullata, non riuscita, in attesa o senza stato non conta).
    Con la chiave dell'operatore oppure con il «controllo» dell'identificativo (controllo_fornitore)."""
    controlla(r)
    h = impronta_fornitore(identificativo, chiave, controllo)
    return any(hmac.compare_digest(h, x) for a in r["aggiudicazioni"] if a["stato"] == "active"
               for x in a["fornitori_hmac"])


def impronta(r):
    return hashlib.sha256(canonical_json_jcs(controlla(r))).hexdigest()


def esegui(argv, out=None, err=None):
    """python -m originwitness.legalita.ocds --file F --url URL --cig CIG --chiave-file K [--letto-il ISTANTE] [--impresa ID]
    Uscita 0: ricevuta stampata; 2: argomenti o file non validi; 3: CIG non trovato o file non leggibile."""
    import sys
    from datetime import datetime, timezone
    out, err = out or sys.stdout, err or sys.stderr
    p = cli.Parser(prog="python -m originwitness.legalita.ocds")
    p.add_argument("--file", required=True, help="il file OCDS scaricato (.jsonl o .jsonl.gz)")
    p.add_argument("--url", required=True, help="da dove è stato scaricato")
    p.add_argument("--cig", required=True)
    p.add_argument("--chiave-file", required=True)
    p.add_argument("--letto-il", default=None, help="istante dello scaricamento (in mancanza: adesso)")
    p.add_argument("--impresa", default=None, help="partita IVA o codice fiscale da cercare tra gli aggiudicatari")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        chiave = cli.leggi_privato("--chiave-file", a.chiave_file)      # oltre 4096 byte è un rifiuto: prima se ne usavano i primi 4096
        if not stat.S_ISREG(os.stat(a.file).st_mode):      # una FIFO terrebbe fermo il comando
            raise ValueError("--file: not a regular file")
        with open(a.file, "rb") as fh:      # a pezzi: read(4 GiB) chiede 4 GiB di memoria anche per un file piccolo
            pezzi, letti = [], 0
            while letti <= MAX_ESPANSO:
                pezzo = fh.read(1024 * 1024)
                if not pezzo:
                    break
                pezzi.append(pezzo)
                letti += len(pezzo)
            corpo = b"".join(pezzi)
    except (OSError, ValueError, MemoryError) as e:
        print(f"errore: {'--file: ' if isinstance(e, OSError) else ''}{cli.motivo(e)}", file=err)
        return 2
    letto = a.letto_il or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        _argomenti(a.cig, a.url, letto, chiave)      # un argomento sbagliato è uscita 2, non «non_trovato»
        if a.impresa is not None:
            impronta_fornitore(a.impresa, chiave)
    except OcdsNonValido as e:
        print(f"errore: {e}", file=err)
        return 2
    try:
        r = cerca(corpo, a.cig, a.url, letto, chiave)
    except OcdsNonValido as e:
        print(json.dumps({"stato": "non_trovato", "motivo": str(e), "sha256": hashlib.sha256(corpo).hexdigest()}),
              file=out)
        return 3
    risultato = {"ricevuta": r, "impronta": impronta(r)}
    if a.impresa is not None:
        risultato["aggiudicataria"] = aggiudicataria(r, a.impresa, chiave)
    print(json.dumps(risultato, sort_keys=True), file=out)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(esegui(sys.argv[1:]))
