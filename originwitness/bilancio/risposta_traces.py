"""La risposta del sistema d'informazione EUDR su un numero di dichiarazione, salvata dall'operatore e letta fuori rete.
Specifica e fonti: originwitness/bilancio/RISPOSTA_TRACES.md (originwitness-risposta-traces/0.1).

    python -m originwitness.bilancio.risposta_traces --scheda scheda.json --risposta risposta.xml \\
        [--richiesta richiesta.xml] --chiave-file chiave.bin --ruolo operatore --salva ricevuta.json
"""
import hashlib
import hmac
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from originwitness.base import cli, file_privato, registro
from originwitness.base._nucleo.canonical import canonical_json_jcs
from originwitness.base._nucleo.jsonio import json_loads_strict

from . import conserva
from .dds import NS_COM, NS_DDS
from .sd import NS_SD

FORMATO = "originwitness-risposta-traces/0.1"
NS_VER = "http://ec.europa.eu/tracesnt/certificate/eudr/verification/v4"
NS_SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
MAX_XML = 1024 * 1024
VERIFICA = "VerifyDeclarationResponse"
# elemento della risposta: (spazio dei nomi, voce dell'elenco, tipo della scheda)
ELENCHI = {"GetDdsResponse": (NS_DDS, "ddsOverviewList", "dds"),
           "GetDdsByInternalReferenceResponse": (NS_DDS, "ddsOverviewList", "dds"),
           "GetSdResponse": (NS_SD, "sdOverviewList", "dichiarazione_semplificata"),
           "GetSdByInternalReferenceResponse": (NS_SD, "sdOverviewList", "dichiarazione_semplificata")}
MAX_VOCI = 100
# OverviewType e CommunicationToOperatorType (eudrCommon V4): (nome, obbligatorio), in quest'ordine
VOCE = (("uuid", True), ("internalReferenceNumber", True), ("referenceNumber", False), ("referenceNumberInfo", False),
        ("verificationNumber", False), ("status", True), ("rejectionReason", False), ("communicationToOperator", False),
        ("date", False), ("updatedBy", False), ("version", False))
COMUNICAZIONE = (("date", True), ("content", True))
STATI = ("SUBMITTED", "AVAILABLE", "REJECTED", "WITHDRAWN", "CANCELLED", "ARCHIVED", "SUSPENDED", "UPDATED", "GROUPED", "OBSOLETE")
STATI_UTILI = ("AVAILABLE", "ARCHIVED")
STATI_NON_UTILI = ("REJECTED", "WITHDRAWN", "CANCELLED")      # quelli che lo schema della verifica nomina
UTILIZZABILE, NON_UTILIZZABILE, INESISTENTE = "utilizzabile", "non_utilizzabile", "inesistente"
RISULTATI = {"EXISTING_USABLE": UTILIZZABILE, "EXISTING_NON_USABLE": NON_UTILIZZABILE, "NON_EXISTENT": INESISTENTE}
UGUALE, NON_IN_SCHEDA, NON_NELLA_RISPOSTA = "uguale", "non_in_scheda", "non_nella_risposta"
CHIAVI = {"formato", "risposta", "sha256", "byte", "richiesta_sha256", "scheda_sha256", "riferimento", "stato", "esito",
          "data", "verifica", "dichiarato", "avvertenza"}
AVVERTENZA = ("La risposta salvata non è firmata: vale quanto chi l'ha salvata. Dice lo stato alla sua data, non a oggi, e non dice "
              "che la dichiarazione sia di questa impresa né che il suo contenuto sia vero.")
ISTANTE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(\.[0-9]{1,9})?(Z|[+-][0-9]{2}:[0-9]{2})?")
CODIFICA = re.compile(r"""<\?xml[^>]*?\sencoding\s*=\s*["']([^"']*)["']""")


class RispostaNonValida(ValueError):
    pass


def _istante(s, dove):
    """xs:dateTime come datetime in UTC (senza fuso: letto come UTC, basta al confronto a un giorno)."""
    m = ISTANTE.fullmatch(s) if isinstance(s, str) else None
    try:
        fuso = m[3] if m and m[3] not in (None, "Z") else "+00:00"
        return datetime.fromisoformat(m[1] + fuso).astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        raise RispostaNonValida(f"{dove}: data e ora AAAA-MM-GGThh:mm:ss, con fuso facoltativo") from None


def _figli(e, ns, campi, dove):
    """{nome: testo o elemento} dei figli di `e`: solo quelli di `campi`, una volta, nell'ordine e nello spazio dei nomi dati."""
    if e.attrib:
        raise RispostaNonValida(f"{dove}: attributi non previsti")
    if any(t and t.strip() for t in (e.text, *(f.tail for f in e))):
        raise RispostaNonValida(f"{dove}: testo fuori dagli elementi")
    out, k = {}, 0
    for f in e:
        while k < len(campi) and f.tag != f"{{{ns}}}{campi[k][0]}":
            if campi[k][1]:
                raise RispostaNonValida(f"{dove}: atteso {campi[k][0]}")
            k += 1
        if k == len(campi):
            raise RispostaNonValida(f"{dove}: elemento sconosciuto, ripetuto o fuori ordine")
        nome = campi[k][0]
        if nome == "communicationToOperator":
            _figli(f, NS_COM, COMUNICAZIONE, f"{dove}.{nome}")
        elif len(f) or f.attrib:
            raise RispostaNonValida(f"{dove}.{nome}: solo testo, senza elementi né attributi")
        out[nome] = f.text or ""
        k += 1
    if any(obbligatorio for _, obbligatorio in campi[k:]):
        raise RispostaNonValida(f"{dove}: manca {next(n for n, o in campi[k:] if o)}")
    return out


def _corpo(dati, dove):
    """L'elemento dentro la busta SOAP 1.1, o la radice se la busta non c'è."""
    if not isinstance(dati, bytes) or not 0 < len(dati) <= MAX_XML:
        raise RispostaNonValida(f"{dove}: un file non vuoto, al più {MAX_XML} byte")
    try:
        testo = dati.decode("utf-8")
    except UnicodeDecodeError:
        raise RispostaNonValida(f"{dove}: non è UTF-8") from None
    codifica = CODIFICA.match(testo)
    if testo.startswith("\ufeff") or codifica and codifica[1].lower() != "utf-8":
        raise RispostaNonValida(f"{dove}: UTF-8 senza BOM, e nessun'altra codifica dichiarata")
    if "<!DOCTYPE" in testo:
        raise RispostaNonValida(f"{dove}: DOCTYPE non ammesso")
    lettore = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    try:
        lettore.feed(testo)
        radice = lettore.close()
    except (ET.ParseError, ValueError):
        raise RispostaNonValida(f"{dove}: non è XML ben formato") from None
    if radice.tag != f"{{{NS_SOAP}}}Envelope":
        return radice
    parti = [f for f in radice if isinstance(f.tag, str)]           # fuori dalla risposta un commento non conta
    if [f.tag for f in parti] not in ([f"{{{NS_SOAP}}}Body"], [f"{{{NS_SOAP}}}Header", f"{{{NS_SOAP}}}Body"]):
        raise RispostaNonValida(f"{dove}: una busta SOAP 1.1 ha un Header facoltativo e un Body")
    dentro = [f for f in parti[-1] if isinstance(f.tag, str)]
    if len(dentro) != 1:
        raise RispostaNonValida(f"{dove}: un solo elemento nel Body")
    if dentro[0].tag == f"{{{NS_SOAP}}}Fault":
        raise RispostaNonValida(f"{dove}: è un errore del servizio (Fault), non una risposta sul numero")
    return dentro[0]


def _numero(v, dove, minimo, massimo):
    try:
        return conserva._numero(v, dove, minimo, massimo)
    except conserva.SchedaNonValida as e:
        raise RispostaNonValida(str(e)) from None


def _scelta(v, ammessi, dove):
    if v not in ammessi:
        raise RispostaNonValida(f"{dove}: uno di {sorted(ammessi)}")
    return v


def _richiesta(dati):
    e = _corpo(dati, "richiesta")
    if e.tag != f"{{{NS_VER}}}VerifyDeclarationRequest":
        raise RispostaNonValida("richiesta: l'elemento è VerifyDeclarationRequest della versione V4")
    c = _figli(e, NS_VER, (("referenceNumber", True), ("verificationNumber", True)), "richiesta")
    return _numero(c["referenceNumber"], "richiesta.referenceNumber", 1, 14), \
        _numero(c["verificationNumber"], "richiesta.verificationNumber", 5, 35)


def _leggi(risposta, richiesta, riferimento):
    """(elemento, stato, esito, data, numero di verifica o None) di ciò che la risposta dice di `riferimento`."""
    e = _corpo(risposta, "risposta")
    if e.tag == f"{{{NS_VER}}}{VERIFICA}":
        if richiesta is None:
            raise RispostaNonValida("risposta: VerifyDeclarationResponse non porta il numero: serve anche la richiesta")
        numero, verifica = _richiesta(richiesta)
        if numero != riferimento:
            raise RispostaNonValida("richiesta: il numero non è quello della scheda")
        c = _figli(e, NS_VER, (("result", True), ("status", False), ("dateTime", True)), "risposta")
        esito = RISULTATI[_scelta(c["result"], RISULTATI, "risposta.result")]
        stato = _scelta(c["status"], STATI, "risposta.status") if "status" in c else None
        _istante(c["dateTime"], "risposta.dateTime")
        return VERIFICA, stato, esito, c["dateTime"], verifica
    nome = next((n for n, (ns, _, _) in ELENCHI.items() if e.tag == f"{{{ns}}}{n}"), None)
    if nome is None:
        raise RispostaNonValida(f"risposta: l'elemento è uno di {sorted((VERIFICA, *ELENCHI))} della versione V4")
    if richiesta is not None:
        raise RispostaNonValida("richiesta: va data solo con VerifyDeclarationResponse")
    ns, voce, _ = ELENCHI[nome]
    if e.attrib or any(t and t.strip() for t in (e.text, *(f.tail for f in e))) or any(f.tag != f"{{{ns}}}{voce}" for f in e):
        raise RispostaNonValida(f"risposta: solo elementi {voce}")
    if len(e) > MAX_VOCI:
        raise RispostaNonValida(f"risposta: più di {MAX_VOCI} voci")
    voci = [_figli(f, NS_COM, VOCE, f"risposta.{voce}[{i}]") for i, f in enumerate(e)]
    for i, v in enumerate(voci):
        _scelta(v["status"], STATI, f"risposta.{voce}[{i}].status")
    mie = [v for v in voci if v.get("referenceNumber") == riferimento]
    # lo stesso numero con spazi o altre maiuscole è una seconda voce su quel numero, non un'altra dichiarazione
    if any(v not in mie and "".join(v.get("referenceNumber", "").split()).upper() == riferimento.upper() for v in voci):
        raise RispostaNonValida("risposta: una voce ha il numero della scheda scritto in un altro modo")
    if len(mie) != 1:
        raise RispostaNonValida("risposta: " + ("più voci con il numero della scheda" if mie else "non parla del numero della scheda"))
    [v] = mie
    if "date" in v:
        _istante(v["date"], "risposta.date")
    if "verificationNumber" in v:
        _numero(v["verificationNumber"], "risposta.verificationNumber", 5, 35)
    esito = UTILIZZABILE if v["status"] in STATI_UTILI else NON_UTILIZZABILE
    return nome, v["status"], esito, v.get("date"), v.get("verificationNumber")


def controlla(r):
    """La ricevuta se è valida; altrimenti RispostaNonValida con il motivo."""
    if not isinstance(r, dict) or set(r) != CHIAVI:
        raise RispostaNonValida(f"chiavi: esattamente {sorted(CHIAVI)}")
    if r["formato"] != FORMATO or r["avvertenza"] != AVVERTENZA:
        raise RispostaNonValida(f"formato: {FORMATO}, con la sua avvertenza")
    for k in ("risposta", "esito", "verifica"):
        if not isinstance(r[k], str):
            raise RispostaNonValida(f"{k}: un testo")
    _scelta(r["risposta"], (VERIFICA, *ELENCHI), "risposta")
    _scelta(r["esito"], (UTILIZZABILE, NON_UTILIZZABILE, INESISTENTE), "esito")
    _scelta(r["verifica"], (UGUALE, NON_IN_SCHEDA, NON_NELLA_RISPOSTA), "verifica")
    della_verifica = r["risposta"] == VERIFICA
    for k in ("sha256", "scheda_sha256", *(("richiesta_sha256",) if della_verifica else ())):
        if not (isinstance(r[k], str) and conserva.ESA.fullmatch(r[k])):
            raise RispostaNonValida(f"{k}: 64 cifre esadecimali minuscole")
    if not della_verifica and r["richiesta_sha256"] is not None:
        raise RispostaNonValida("richiesta_sha256: null per un elenco")
    if type(r["byte"]) is not int or not 1 <= r["byte"] <= MAX_XML:
        raise RispostaNonValida(f"byte: intero da 1 a {MAX_XML}")
    _numero(r["riferimento"], "riferimento", 1, 14)
    if r["stato"] is not None and not (isinstance(r["stato"], str) and r["stato"] in STATI):
        raise RispostaNonValida(f"stato: null o uno di {sorted(STATI)}")
    d = r["dichiarato"]
    if not (isinstance(d, dict) and set(d) == {"ruolo", "il"} and isinstance(d["ruolo"], str) and d["ruolo"] in registro.RUOLI
            and registro._istante_vero(d["il"])):
        raise RispostaNonValida(f"dichiarato: {{ruolo, il}}, ruolo uno di {sorted(registro.RUOLI)}")
    if r["data"] is not None or della_verifica:
        # una risposta non si salva prima che il sistema l'abbia data (un giorno di margine: il fuso)
        if (_istante(r["data"], "data").date() - _istante(d["il"], "dichiarato.il").date()).days > 1:
            raise RispostaNonValida("data: la risposta è di dopo l'istante in cui è detta salvata")
    if della_verifica:
        torna = r["stato"] is None if r["esito"] == INESISTENTE else \
            not (r["esito"] == UTILIZZABILE and r["stato"] in STATI_NON_UTILI)
        torna = torna and r["verifica"] != NON_NELLA_RISPOSTA
    else:
        torna = r["stato"] is not None and r["esito"] == (UTILIZZABILE if r["stato"] in STATI_UTILI else NON_UTILIZZABILE)
    if not torna:
        raise RispostaNonValida("esito, stato e verifica: non vanno insieme")
    return r


def della_scheda(r, scheda):
    """La ricevuta se parla di questa scheda di conservazione; altrimenti RispostaNonValida con il motivo."""
    controlla(r)
    if r["scheda_sha256"] != conserva.impronta(scheda):
        raise RispostaNonValida("scheda_sha256: è un'altra scheda")
    if r["riferimento"] != scheda["riferimento"]:
        raise RispostaNonValida("riferimento: non è quello della scheda")
    if r["risposta"] in ELENCHI and ELENCHI[r["risposta"]][2] != scheda["tipo"]:
        raise RispostaNonValida("risposta: DDS e dichiarazione semplificata non sono la stessa cosa")
    if (r["verifica"] == UGUALE and scheda["verifica_hmac"] is None) or \
            (r["verifica"] == NON_IN_SCHEDA and scheda["verifica_hmac"] is not None):
        raise RispostaNonValida("verifica: la scheda non dice così")
    if r["esito"] == INESISTENTE and r["verifica"] != UGUALE:
        raise RispostaNonValida("inesistente: il sistema lo dice della coppia dei numeri, e la scheda non ha quello di verifica")
    if r["risposta"] == VERIFICA and \
            (conserva._data(scheda["data_inizio"], "data_inizio") - _istante(r["data"], "data").date()).days > 1:
        raise RispostaNonValida("data: la verifica è di prima della presentazione scritta nella scheda")
    return r


def ricevuta(scheda, risposta, richiesta, chiave, ruolo, il):
    """La ricevuta di ciò che la risposta salvata dice del numero della scheda. chiave: quella dell'operatore, per confrontare il
    numero di verifica con la sua impronta."""
    conserva.controlla(scheda)
    if scheda["riferimento"] is None:
        raise RispostaNonValida("scheda: non ha un numero del sistema")
    nome, stato, esito, data, numero = _leggi(risposta, richiesta, scheda["riferimento"])
    verifica = NON_IN_SCHEDA if scheda["verifica_hmac"] is None else NON_NELLA_RISPOSTA if numero is None else UGUALE
    if verifica == UGUALE and not hmac.compare_digest(conserva.impronta_verifica(numero, chiave), scheda["verifica_hmac"]):
        raise RispostaNonValida("numero di verifica: non è quello della scheda, o la chiave è un'altra")
    return della_scheda({
        "formato": FORMATO, "risposta": nome, "sha256": hashlib.sha256(risposta).hexdigest(), "byte": len(risposta),
        "richiesta_sha256": None if richiesta is None else hashlib.sha256(richiesta).hexdigest(),
        "scheda_sha256": conserva.impronta(scheda), "riferimento": scheda["riferimento"], "stato": stato, "esito": esito,
        "data": data, "verifica": verifica, "dichiarato": {"ruolo": ruolo, "il": il}, "avvertenza": AVVERTENZA}, scheda)


def esegui(argv, adesso=None, out=sys.stdout, err=sys.stderr):
    p = cli.Parser(prog="python -m originwitness.bilancio.risposta_traces")
    p.add_argument("--scheda", required=True, help="la scheda di conservazione, JSON")
    p.add_argument("--risposta", required=True, help="la risposta del servizio UE, XML, com'è stata salvata")
    p.add_argument("--richiesta", default=None, help="VerifyDeclarationRequest, solo con VerifyDeclarationResponse")
    p.add_argument("--chiave-file", required=True, help="la chiave dell'operatore con cui è fatta la scheda")
    p.add_argument("--ruolo", required=True, choices=registro.RUOLI, help="di chi ha salvato la risposta, mai un nome")
    p.add_argument("--salva", required=True, help="file nuovo dove scrivere la ricevuta")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        chiave = cli.leggi_privato("--chiave-file", a.chiave_file)
        try:
            scheda = json_loads_strict(cli.leggi("--scheda", a.scheda, MAX_XML), max_depth=16)
        except cli.ArgomentoNonValido:
            raise
        except ValueError as e:
            raise cli.ArgomentoNonValido(f"--scheda: non è JSON ({type(e).__name__})") from None
        r = ricevuta(scheda, cli.leggi("--risposta", a.risposta, MAX_XML),
                     None if a.richiesta is None else cli.leggi("--richiesta", a.richiesta, MAX_XML), chiave, a.ruolo,
                     (adesso or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        file_privato.scrivi(a.salva, canonical_json_jcs(r))
    except (OSError, ValueError) as e:       # RispostaNonValida, SchedaNonValida e ArgomentoNonValido sono ValueError
        print(f"errore: {'--salva: ' if isinstance(e, OSError) else ''}{cli.motivo(e)}", file=err)
        return 2
    print(json.dumps(r, sort_keys=True), file=out)
    return 0


if __name__ == "__main__":
    sys.exit(esegui(sys.argv[1:]))
