"""Messaggi GS1 per l'EUDR («RegulatoryNotification», GS1 European Union Deforestation Regulation Standard Release
P-2, Provisional DRAFT Standard, ottobre 2026, letto su ref.gs1.org il 2/12/2026; la Release P-3 di dicembre 2026 ha
schema e contesto identici al byte, misurato il 14/12/2026; © GS1 AISBL). GS1 dichiara la propria proprietà
intellettuale disponibile royalty-free per quanto possibile, o se necessario con licenza RAND, secondo la GS1 IP Policy;
i brevetti di terzi sono esclusi. Specifica: originwitness/bilancio/GS1.md.

Profilo «gs1-eudr-p2»: la versione dello standard sta nel nome del profilo, perché il @context che lo standard
prescrive (https://ref.gs1.org/standards/eudr/context.jsonld) non porta la versione.

- `messaggio(...)`: costruisce il messaggio da dati controllati più stretti dello schema GS1 (GLN e GTIN con cifra
  di controllo, numeri della DDS come nell'XSD EUDR V4, date reali);
- `valida_schema(msg, schema)`: lo schema JSON ufficiale (Draft 2020-12) applicato con un validatore CHIUSO sulle sole
  parole chiave che quello schema usa: una parola chiave sconosciuta è un errore, non un passaggio in silenzio.
  «format» è un'annotazione in 2020-12 (non si asserisce): i suoi esiti vanno negli avvisi;
- `leggi(msg)`: lo schema GS1 più i nostri controlli; restituisce le DDS con i prodotti.

Lo schema ufficiale non si copia nel repository (© GS1): si scarica con la SHA-256 fissata (norme/scarica_file.py)."""
import re
from datetime import datetime
from urllib.parse import unquote

from originwitness.base import identificativi

CONTESTO = "https://ref.gs1.org/standards/eudr/context.jsonld"
CONTESTI_AMMESSI = (CONTESTO, "https://ref.gs1.org/standards/eudr/p.0.0/context.jsonld",
                    "https://ref.gs1.org/standards/eudr/p.2.0/context.jsonld",
                    "https://ref.gs1.org/standards/eudr/p.3.0/context.jsonld")   # P-3: stesso contesto al byte
PROFILO = "gs1-eudr-p2"
ATTO, TIPO_REG, TIPO_ID = "EU 2023/1115", "DEFORESTATION_REGULATION", "DUE_DILIGENCE_STATEMENT"
RIFERIMENTO = re.compile(r"[\x21-\x7e]{1,14}")       # XSD EUDR V4: ReferenceNumberType al più 14
VERIFICA = re.compile(r"[\x21-\x7e]{5,35}")          # VerificationNumberType da 5 a 35
LOTTO = re.compile(r"[!%-?A-Z_a-z\x22]{1,20}")      # GS1 AI (10)/(21): il pattern dello schema GS1, ancorato
PAROLE_CHIAVE = {"$schema", "$defs", "$ref", "title", "description", "default", "type", "properties", "required",
                 "items", "enum", "pattern", "format", "oneOf", "anyOf", "if", "then"}


class Gs1NonValido(ValueError):
    pass


# ---------------------------------------------------------------- validatore chiuso (JSON Schema 2020-12, sottoinsieme)

def _tipo(v, t):
    return {"object": isinstance(v, dict), "array": isinstance(v, list), "string": isinstance(v, str),
            "boolean": isinstance(v, bool), "null": v is None,
            "integer": isinstance(v, int) and not isinstance(v, bool),
            "number": isinstance(v, (int, float)) and not isinstance(v, bool)}[t]


def _formato(v, f):
    if not isinstance(v, str):
        return True
    if f == "date":
        try:
            datetime.strptime(v, "%Y-%m-%d")
            return re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v) is not None
        except ValueError:
            return False
    if f == "uri":
        return re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s]*", v) is not None
    raise Gs1NonValido(f"schema: format {f!r} non supportato")


def _valida(v, s, radice, dove, errori, avvisi):
    if not isinstance(s, dict):
        raise Gs1NonValido(f"schema in {dove}: non è un oggetto")
    ignote = set(s) - PAROLE_CHIAVE
    if ignote:
        raise Gs1NonValido(f"schema in {dove}: parole chiave non supportate {sorted(ignote)}")
    ok = True

    def err(m):
        nonlocal ok
        ok = False
        errori.append(f"{dove}: {m}")
    if "$ref" in s:
        r = s["$ref"]
        if not (isinstance(r, str) and r.startswith("#/$defs/") and r[8:] in radice.get("$defs", {})):
            raise Gs1NonValido(f"schema in {dove}: $ref {r!r} non risolvibile")
        if not _valida(v, radice["$defs"][r[8:]], radice, dove, errori, avvisi):
            ok = False
    if "type" in s and not _tipo(v, s["type"]):
        err(f"tipo atteso {s['type']}")
        return False
    if "enum" in s and v not in s["enum"]:
        err(f"valore non tra {s['enum']}")
    # ECMA: ricerca non ancorata, \d solo 0-9 (re.ASCII; senza, Python accetta anche cifre Unicode)
    if "pattern" in s and isinstance(v, str) and re.search(s["pattern"], v, re.ASCII) is None:
        err(f"non corrisponde al pattern {s['pattern']!r}")
    if "format" in s and not _formato(v, s["format"]):
        avvisi.append(f"{dove}: non è un {s['format']} (format è un'annotazione in 2020-12: avviso)")
    if isinstance(v, dict):
        for k in s.get("required", []):
            if k not in v:
                err(f"manca {k!r}")
        for k, sk in s.get("properties", {}).items():
            if k in v and not _valida(v[k], sk, radice, f"{dove}.{k}", errori, avvisi):
                ok = False
    if isinstance(v, list) and "items" in s:
        for i, x in enumerate(v):
            if not _valida(x, s["items"], radice, f"{dove}[{i}]", errori, avvisi):
                ok = False
    for chiave in ("oneOf", "anyOf"):
        if chiave in s:
            rami = []
            for x in s[chiave]:
                e, a = [], []
                rami.append((_valida(v, x, radice, dove, e, a), e, a))
            validi = [r for r in rami if r[0]]
            if (chiave == "oneOf" and len(validi) != 1) or (chiave == "anyOf" and not validi):
                err(f"{chiave}: {len(validi)} alternative valide")
                for _, e, _ in rami:                    # i motivi dei rami: chi legge vede che cosa non va
                    errori.extend(e[:3])
            else:
                for _, _, a in validi:                  # gli avvisi di format dei rami validi non si perdono
                    avvisi.extend(a)
    if "if" in s and _valida(v, s["if"], radice, dove, [], []) and "then" in s:
        if not _valida(v, s["then"], radice, dove, errori, avvisi):
            ok = False
    return ok


def _controlla_schema(s, radice, dove):
    """Tutto lo schema, anche i rami che un messaggio non raggiunge: parole chiave note e $ref risolvibili."""
    if not isinstance(s, dict):
        raise Gs1NonValido(f"schema in {dove}: non è un oggetto")
    ignote = set(s) - PAROLE_CHIAVE
    if ignote:
        raise Gs1NonValido(f"schema in {dove}: parole chiave non supportate {sorted(ignote)}")
    if "$ref" in s and not (isinstance(s["$ref"], str) and s["$ref"].startswith("#/$defs/")
                            and s["$ref"][8:] in radice.get("$defs", {})):
        raise Gs1NonValido(f"schema in {dove}: $ref {s['$ref']!r} non risolvibile")
    if "format" in s and s["format"] not in ("date", "uri"):
        raise Gs1NonValido(f"schema in {dove}: format {s['format']!r} non supportato")
    for k in ("properties", "$defs"):
        for n, x in s.get(k, {}).items():
            _controlla_schema(x, radice, f"{dove}.{k}.{n}")
    for k in ("items", "if", "then"):
        if k in s:
            _controlla_schema(s[k], radice, f"{dove}.{k}")
    for k in ("oneOf", "anyOf"):
        for i, x in enumerate(s.get(k, [])):
            _controlla_schema(x, radice, f"{dove}.{k}[{i}]")


def valida_schema(msg, schema):
    """(errori, avvisi) dello schema ufficiale sul messaggio."""
    if not isinstance(schema, dict) or schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        raise Gs1NonValido("schema: JSON Schema Draft 2020-12")
    _controlla_schema(schema, schema, "$")
    errori, avvisi = [], []
    _valida(msg, schema, schema, "$", errori, avvisi)
    return errori, avvisi


# ---------------------------------------------------------------- messaggio

def _data(v, dove):
    if v is None:
        return None
    try:
        if isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
            datetime.strptime(v, "%Y-%m-%d")
            return v
    except ValueError:
        pass
    raise Gs1NonValido(f"{dove}: data AAAA-MM-GG reale")


def _gln(v, dove):
    if not identificativi.gln_valido(v):
        raise Gs1NonValido(f"{dove}: GLN di 13 cifre con la cifra di controllo")
    return {"partyGLN": v}


def _prodotto(p, dove):
    if not isinstance(p, dict) or not set(p) <= {"gtin", "lotto", "seriale"} or "gtin" not in p:
        raise Gs1NonValido(f"{dove}: {{gtin, lotto?, seriale?}}")
    g = p["gtin"]
    if not (identificativi.gtin_valido(g) and len(g) == 14):
        raise Gs1NonValido(f"{dove}.gtin: GTIN-14 con la cifra di controllo")
    out = {"gtin": g}
    for k, nome in (("lotto", "hasBatchLotNumber"), ("seriale", "hasSerialNumber")):
        if k in p:
            if not (isinstance(p[k], str) and LOTTO.fullmatch(p[k])):
                raise Gs1NonValido(f"{dove}.{k}: da 1 a 20 caratteri GS1 AI")
            out[nome] = p[k]
    return out


def messaggio(mittente, destinatario, dds, transazioni=()):
    """Il messaggio RegulatoryNotification. dds: elenco di {riferimento, verifica, prodotti: [{gtin, lotto?,
    seriale?}], dal?, al?, fornitore?} (fornitore: GLN di chi ha presentato la DDS, se non è il mittente).
    transazioni: elenco di {tipo, id, data?}."""
    if not isinstance(dds, (list, tuple)) or not dds:
        raise Gs1NonValido("dds: almeno una")
    ids = []
    for i, d in enumerate(dds):
        dove = f"dds[{i}]"
        if not isinstance(d, dict) or not set(d) <= {"riferimento", "verifica", "prodotti", "dal", "al", "fornitore"}:
            raise Gs1NonValido(f"{dove}: chiavi riferimento, verifica, prodotti, dal, al, fornitore")
        if not (isinstance(d.get("riferimento"), str) and RIFERIMENTO.fullmatch(d["riferimento"])):
            raise Gs1NonValido(f"{dove}.riferimento: da 1 a 14 caratteri ASCII stampabili (XSD EUDR V4)")
        if not (isinstance(d.get("verifica"), str) and VERIFICA.fullmatch(d["verifica"])):
            raise Gs1NonValido(f"{dove}.verifica: da 5 a 35 caratteri ASCII stampabili (XSD EUDR V4)")
        prodotti = d.get("prodotti")
        if not isinstance(prodotti, list) or not prodotti:
            raise Gs1NonValido(f"{dove}.prodotti: almeno uno")
        o = {"regulatoryReferenceNumber": d["riferimento"], "regulatoryVerificationNumber": d["verifica"],
             "regulatoryIdentifierType": TIPO_ID,
             "applicableProducts": [_prodotto(p, f"{dove}.prodotti[{j}]") for j, p in enumerate(prodotti)]}
        dal, al = _data(d.get("dal"), f"{dove}.dal"), _data(d.get("al"), f"{dove}.al")
        if dal and al and al < dal:
            raise Gs1NonValido(f"{dove}: al prima di dal")
        if dal:
            o["regulatoryReferenceApplicabilityStartDate"] = dal
        if al:
            o["regulatoryReferenceApplicabilityEndDate"] = al
        if d.get("fornitore") is not None:
            o["regulatoryInformationProvider"] = _gln(d["fornitore"], f"{dove}.fornitore")
        ids.append(o)
    info = {"regulatoryAct": ATTO, "regulationType": TIPO_REG, "regulatoryIdentifier": ids}
    tr = []
    for i, t in enumerate(transazioni):
        if not isinstance(t, dict) or not set(t) <= {"tipo", "id", "data"} or not all(
                isinstance(t.get(k), str) and 0 < len(t[k]) <= 80 for k in ("tipo", "id")):
            raise Gs1NonValido(f"transazioni[{i}]: {{tipo, id, data?}} testi da 1 a 80 caratteri")
        x = {"transactionType": t["tipo"], "transactionID": t["id"]}
        if "data" in t:
            x["transactionDate"] = _data(t["data"], f"transazioni[{i}].data")
        tr.append(x)
    if tr:
        info["applicableTransactions"] = tr
    return {"@context": CONTESTO, "type": "RegulatoryNotification", "messageSender": _gln(mittente, "mittente"),
            "messageRecipient": _gln(destinatario, "destinatario"), "regulatoryInformation": [info]}


def _non_lette(o, note, dove, avvisi):
    """Lo schema ammette proprietà in più: non sono un errore, ma chi legge deve sapere che non sono state lette."""
    if ignote := sorted(set(o) - note):
        avvisi.append(f"{dove}: proprietà non lette {[k[:40] for k in ignote[:20]]}")


def _elenco(v):
    return v if isinstance(v, list) else [v]


def _gln_letto(v, dove):
    if isinstance(v, dict) and set(v) == {"partyGLN"}:
        g = v["partyGLN"]
    elif isinstance(v, str) and re.fullmatch(r"https://[^\s]*/417/([0-9]{13})", v):
        g = re.fullmatch(r"https://[^\s]*/417/([0-9]{13})", v).group(1)
    else:
        raise Gs1NonValido(f"{dove}: {{partyGLN}} o GS1 Digital Link https://…/417/GLN")
    return g                                 # la cifra di controllo la ricontrolla messaggio() per ogni DDS


def leggi(msg, schema=None):
    """Le DDS del messaggio: [{riferimento, verifica, prodotti, dal, al, fornitore}] più mittente e destinatario.
    Con lo schema ufficiale, prima i suoi controlli; poi i nostri (più stretti): ogni difetto è un rifiuto."""
    avvisi = []
    if schema is not None:
        errori, avvisi = valida_schema(msg, schema)
        if errori:
            raise Gs1NonValido("schema GS1: " + "; ".join(errori[:5]))
    if not isinstance(msg, dict) or msg.get("type") != "RegulatoryNotification":
        raise Gs1NonValido("type: RegulatoryNotification")
    if msg.get("@context") not in CONTESTI_AMMESSI:
        raise Gs1NonValido(f"@context: uno di {CONTESTI_AMMESSI}")
    out = {"profilo": PROFILO, "mittente": _gln_letto(msg.get("messageSender"), "messageSender"),
           "destinatario": _gln_letto(msg.get("messageRecipient"), "messageRecipient"), "dds": [], "avvisi": avvisi}
    _non_lette(msg, {"@context", "type", "messageSender", "messageRecipient", "regulatoryInformation"}, "messaggio", avvisi)
    infos = msg.get("regulatoryInformation")
    if not isinstance(infos, (dict, list)) or not infos:
        raise Gs1NonValido("regulatoryInformation: oggetto o elenco non vuoto")
    for info in _elenco(infos):
        if not isinstance(info, dict) or info.get("regulatoryAct") != ATTO or info.get("regulationType") != TIPO_REG:
            raise Gs1NonValido(f"regulatoryInformation: atto {ATTO} e tipo {TIPO_REG}")
        _non_lette(info, {"regulatoryAct", "regulationType", "regulatoryIdentifier"}, "regulatoryInformation", avvisi)
        for x in _elenco(info.get("regulatoryIdentifier")):
            if not isinstance(x, dict) or x.get("regulatoryIdentifierType") != TIPO_ID:
                raise Gs1NonValido(f"regulatoryIdentifier: oggetti di tipo {TIPO_ID}")
            for k in ("regulatoryReferenceApplicabilityStartDate", "regulatoryReferenceApplicabilityEndDate",
                      "regulatoryInformationProvider"):
                if k in x and x[k] is None:            # presente ma null: un tipo sbagliato, non «assente»
                    raise Gs1NonValido(f"{k}: presente ma null")
            _non_lette(x, {"regulatoryIdentifierType", "regulatoryReferenceNumber", "regulatoryVerificationNumber", "applicableProducts",
                           "regulatoryReferenceApplicabilityStartDate", "regulatoryReferenceApplicabilityEndDate",
                           "regulatoryInformationProvider"}, "regulatoryIdentifier", avvisi)
            d = {"riferimento": x.get("regulatoryReferenceNumber"), "verifica": x.get("regulatoryVerificationNumber"),
                 "prodotti": [], "dal": x.get("regulatoryReferenceApplicabilityStartDate"),
                 "al": x.get("regulatoryReferenceApplicabilityEndDate"),
                 "fornitore": _gln_letto(x["regulatoryInformationProvider"], "regulatoryInformationProvider")
                 if "regulatoryInformationProvider" in x else None}
            for p in _elenco(x.get("applicableProducts")):
                if isinstance(p, str):
                    m = re.fullmatch(r"https://[^\s]*/01/([0-9]{14})(?:/10/([^/?#\s]{1,60}))?(?:/21/([^/?#\s]{1,60}))?", p)
                    if not m:
                        raise Gs1NonValido("applicableProducts: GS1 Digital Link https://…/01/GTIN14[/10/…][/21/…]")
                    # in un URI «AB/1» si scrive AB%2F1: il lotto è quello sciolto, e le sue forme le controlla messaggio()
                    p = {k: unquote(v) for k, v in (("gtin", m.group(1)), ("lotto", m.group(2)), ("seriale", m.group(3))) if v}
                elif isinstance(p, dict) and set(p) <= {"gtin", "hasBatchLotNumber", "hasSerialNumber"}:
                    p = {k: p[n] for k, n in (("gtin", "gtin"), ("lotto", "hasBatchLotNumber"),
                                               ("seriale", "hasSerialNumber")) if n in p}
                else:
                    raise Gs1NonValido("applicableProducts: oggetti {gtin, hasBatchLotNumber?, hasSerialNumber?}")
                d["prodotti"].append(p)
            # gli stessi controlli stretti dell'emissione
            prova = {k: v for k, v in d.items() if v is not None}
            messaggio(out["mittente"], out["destinatario"], [prova])
            out["dds"].append(d)
    if not out["dds"]:
        raise Gs1NonValido("regulatoryIdentifier: almeno una DDS")
    return out
