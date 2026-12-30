"""Fascicolo del fornitore: che cosa risultava di un'impresa a una data, secondo il registro, con le prove.
Specifica: originwitness/fascicolo/FASCICOLO.md (originwitness-fascicolo/0.3)."""
import base64
import binascii
import hashlib
import hmac
import re

from originwitness.base import registro as R
from originwitness.base._nucleo.canonical import canonical_json_jcs
from originwitness.base._nucleo.jsonio import JsonRefused, json_loads_bounded, json_loads_strict
from originwitness.bilancio import conserva, gfc, risposta_traces, whisp
from originwitness.legalita import equivalenza, ocds, protocolli, white_list

FORMATO = "originwitness-fascicolo/0.3"
CHIAVI = {"formato", "impresa", "valido_al", "registrato_entro", "registro", "eventi", "attestazioni", "per_tipo",
          "prove"}
MAX_FASCICOLO = 256 * 1024 * 1024
MAX_PROVA = 64 * 1024 * 1024
ESA = re.compile(r"[0-9a-f]{64}")
RICEVUTA, DOCUMENTO = "ricevuta_nostra", "documento_esterno"      # che cos'è un allegato: lo dichiara chi lo allega
RICEVUTE = {white_list.FORMATO: white_list, conserva.FORMATO: conserva, risposta_traces.FORMATO: risposta_traces}
# esito di una positiva, dal più debole; per_tipo prende il più debole (FASCICOLO.md, 2.3 e 2.4)
POSITIVI = ("numero_inesistente", "numero_non_utilizzabile", "non_documentato", "numero_dichiarato_non_confermato",
            "positivo_dichiarato", "positivo_con_scheda", "positivo_con_risposta")
CON_RISPOSTA = {risposta_traces.UTILIZZABILE: "positivo_con_risposta", risposta_traces.NON_UTILIZZABILE: "numero_non_utilizzabile",
                risposta_traces.INESISTENTE: "numero_inesistente"}
NEGATIVI = ("negativo_non_documentato", "negativo_dichiarato")
PER_TIPO = (*POSITIVI, *NEGATIVI, "mancante")
# un documento esterno non è una nostra ricevuta (FASCICOLO.md, 2.5): i nomi dei formati, in qualunque versione, e le chiavi
# con cui comincia una ricevuta tagliata prima del nome
NOMI = re.compile(b"|".join(re.escape(m.FORMATO.partition("/")[0].encode()) + rb"/[0-9]"
                            for m in (white_list, conserva, equivalenza, protocolli, ocds, gfc, risposta_traces, whisp)))
PRIMA_CHIAVE = re.compile(rb'\{[ \t\r\n]*(?:"([a-z0-9_]*)("|\Z)|\Z)')
# della risposta TRACES solo la prima in ordine canonico: «data» o «stato» aprono anche file di altri
CHIAVI_RICEVUTE = {k.encode() for k in white_list.CHIAVI | conserva.CHIAVI | {min(risposta_traces.CHIAVI)}}


class FascicoloNonValido(ValueError):
    pass


def _json(corpo, dove):
    try:
        return json_loads_strict(corpo, max_depth=16)
    except JsonRefused as e:
        raise FascicoloNonValido(f"{dove}: non è JSON stretto in UTF-8 ({e})") from None


def _ricevuta(corpo, dove):
    """La ricevuta o la scheda in `corpo`, controllata: i byte canonici esatti di un formato di RICEVUTE, o un rifiuto."""
    o = _json(corpo, dove)
    nome = o.get("formato") if isinstance(o, dict) else None
    if not isinstance(nome, str) or nome not in RICEVUTE:
        raise FascicoloNonValido(f"{dove}: una {RICEVUTA} ha uno dei formati {sorted(RICEVUTE)}")
    if canonical_json_jcs(o) != corpo:
        raise FascicoloNonValido(f"{dove}: {nome} non in forma canonica JCS")
    try:
        return RICEVUTE[nome].controlla(o)
    except (white_list.RicevutaNonValida, conserva.SchedaNonValida, risposta_traces.RispostaNonValida) as e:
        raise FascicoloNonValido(f"{dove}: {nome} non valida: {e}") from None


def _documento(corpo, dove):
    """Un documento esterno vale per la sua impronta e non si legge, salvo che per rifiutare una nostra ricevuta."""
    # senza NUL un testo ASCII in UTF-16 o UTF-32 torna ASCII; i BOM di UTF-8, UTF-16 e UTF-32 sono solo questi byte
    nudo = corpo.replace(b"\0", b"").lstrip(b"\xef\xbb\xbf\xfe\xff \t\r\n")
    t = re.sub(rb"\\u00([2-7][0-9a-fA-F])", lambda m: bytes([int(m[1], 16)]), nudo).replace(b"\\/", b"/")
    t = re.sub(rb"\\(?:u[0-9a-fA-F]{0,3})?\Z", b"", t)      # una sequenza \u tagliata a metà
    if NOMI.search(t):
        raise FascicoloNonValido(f"{dove}: nomina il formato di una ricevuta di questo progetto: si allega la ricevuta, come "
                                 f"{RICEVUTA}, nei suoi byte canonici")
    m = PRIMA_CHIAVE.match(t)
    if m and (m[2] == b'"' and m[1] in CHIAVI_RICEVUTE
              or m[2] != b'"' and any(k.startswith(m[1] or b"") for k in CHIAVI_RICEVUTE)):
        try:
            json_loads_bounded(nudo)
        except ValueError:
            raise FascicoloNonValido(f"{dove}: comincia come una ricevuta di questo progetto e non è JSON intero: file "
                                     "tagliato?") from None


def _esito(a, tipo, o, risposta=None):
    """(controllo, esito) dell'attestazione `a` con l'allegato di quel tipo (None: non allegato); `o`: la ricevuta letta;
    `risposta`: la ricevuta della risposta del sistema UE sul numero della scheda `o`, se è allegata."""
    positivo = a["esito"] == "positivo_dichiarato"
    if tipo is None:
        return None, "non_documentato" if positivo else NEGATIVI[0]
    if tipo == DOCUMENTO:
        # una DDS o una SD ha un numero del sistema, e un file che non si legge non lo conferma
        return "solo_impronta", "numero_dichiarato_non_confermato" if positivo and a["tipo"] == "dds_eudr" else a["esito"]
    dove = f"prova {a['fonte_sha256'][:12]}… (seq {a['seq']})"
    if o["formato"] == white_list.FORMATO:
        if a["tipo"] != "white_list":
            raise FascicoloNonValido(f"{dove}: una ricevuta white list sostiene solo un'attestazione white_list")
        if o["esito"] == white_list.NON_STABILITO or (o["esito"] == white_list.ASSENTE and positivo):
            raise FascicoloNonValido(f"{dove}: una ricevuta «{o['esito']}» non sostiene questa attestazione ({a['esito']})")
        if o["dichiarato"]["il"] > a["dichiarato_il"]:
            raise FascicoloNonValido(f"{dove}: la ricevuta è dichiarata dopo l'attestazione che la cita")
        return "white_list_ricevuta", a["esito"]      # che cosa dice l'elenco lo dichiara una persona
    if o["formato"] == risposta_traces.FORMATO:
        raise FascicoloNonValido(f"{dove}: la ricevuta di una risposta si allega accanto alla sua scheda: non è la fonte di "
                                 "un'attestazione")
    if a["tipo"] != "documento" and not (a["tipo"] == "dds_eudr" and o["tipo"] in ("dds", "dichiarazione_semplificata")):
        raise FascicoloNonValido(f"{dove}: una scheda di conservazione sostiene documento, e dds_eudr se è di una DDS o di una "
                                 "dichiarazione semplificata")
    if not positivo:
        return "scheda_conservazione", a["esito"]
    if o["riferimento"] is None:
        return "scheda_conservazione", "positivo_con_scheda"
    return "scheda_conservazione", CON_RISPOSTA[risposta["esito"]] if risposta else "numero_dichiarato_non_confermato"


def _risposte(prove, fonti, lette):
    """{sha256 della scheda: (sha256 della ricevuta, ricevuta)} delle risposte allegate: una per scheda, e la scheda c'è."""
    out = {}
    for h, (tipo, corpo) in sorted(prove.items()):
        if tipo != RICEVUTA or h in fonti:
            continue
        o = _ricevuta(corpo, f"prova {h[:12]}…")
        if o["formato"] != risposta_traces.FORMATO:
            continue                      # la rifiuta _costruisci: non è la fonte di niente
        s = o["scheda_sha256"]
        if s not in fonti or prove.get(s, (None,))[0] != RICEVUTA:
            raise FascicoloNonValido(f"prova {h[:12]}…: risposta su una scheda che non è allegata a un'attestazione valida quel giorno")
        if s in out:
            raise FascicoloNonValido(f"prova {h[:12]}…: due risposte sulla stessa scheda")
        lette[h], scheda = o, _ricevuta(prove[s][1], f"prova {s[:12]}…")
        try:
            risposta_traces.della_scheda(o, conserva.controlla(scheda))
        except (risposta_traces.RispostaNonValida, conserva.SchedaNonValida) as e:
            raise FascicoloNonValido(f"prova {h[:12]}…: {e}") from None
        out[s] = h, o
    return out


def _costruisci(impresa, valido_al, entro, info, eventi, prove):
    """Il fascicolo dagli eventi dell'impresa (già controllati) e dalle prove {sha256: (tipo, bytes)}."""
    per_seq = {e["seq"]: e for e in eventi}
    attestazioni, lette = [], {}      # ogni prova si legge una volta, non una per attestazione che la cita
    valide = R.stato_al(eventi, impresa["schema"], impresa["valore"], valido_al, entro)
    risposte = _risposte(prove, {per_seq[a["seq"]]["fonte_sha256"] for a in valide}, lette)
    for a in valide:
        h = per_seq[a["seq"]]["fonte_sha256"]
        tipo, corpo = prove.get(h, (None, None))
        if tipo is not None and h not in lette:
            lette[h] = (_ricevuta if tipo == RICEVUTA else _documento)(corpo, f"prova {h[:12]}…")
        a = dict(a, fonte_sha256=h, prova=tipo or "non_allegata")
        a["risposta"], risposta = risposte.get(h, (None, None))
        a["controllo"], a["esito"] = _esito(a, tipo, lette.get(h), risposta)
        attestazioni.append(a)
    for h in sorted(set(prove) - set(lette)):
        raise FascicoloNonValido(f"prova {h[:12]}…: non è la fonte di nessuna attestazione valida il {valido_al}")
    per_tipo = {}
    for t in R.TIPI_ATTESTAZIONE:
        esiti = {a["esito"] for a in attestazioni if a["tipo"] == t}
        # una negativa basta, e conta la meglio documentata; delle positive conta la più debole
        per_tipo[t] = next((e for e in (*reversed(NEGATIVI), *POSITIVI) if e in esiti), "mancante")
    return {"formato": FORMATO, "impresa": impresa, "valido_al": valido_al, "registrato_entro": entro,
            "registro": info, "eventi": eventi, "attestazioni": attestazioni, "per_tipo": per_tipo,
            "prove": {h: {"tipo": t, "contenuto": base64.b64encode(c).decode("ascii")} for h, (t, c) in sorted(prove.items())}}


def _info(testo, eventi):
    return {"sha256": hashlib.sha256(testo).hexdigest(), "eventi": len(eventi),
            "ultimo_hash": eventi[-1]["hash"] if eventi else R.ZERO}


def _dell_impresa(eventi, impresa, entro):
    return [e for e in eventi if e["impresa"] == impresa and e["registrato"] <= entro]


def crea(testo_registro, schema, valore, valido_al, prove=(), registrato_entro=None):
    """Bytes del fascicolo (JCS). testo_registro: i bytes del registro; prove: elenco di (tipo, bytes), dove il tipo è
    RICEVUTA o DOCUMENTO e lo dichiara chi allega (FASCICOLO.md, 2.1)."""
    try:
        eventi = R.leggi(testo_registro)
        R._data(valido_al, "valido_al")
    except (R.RegistroRotto, TypeError) as e:
        raise FascicoloNonValido(f"registro: {e}") from None
    if not eventi:
        raise FascicoloNonValido("registro vuoto")
    entro = eventi[-1]["registrato"] if registrato_entro is None else registrato_entro
    if not (R._istante_vero(entro)):
        raise FascicoloNonValido("registrato_entro: AAAA-MM-GGThh:mm:ssZ")
    impresa = {"schema": schema, "valore": valore}
    mie = _dell_impresa(eventi, impresa, entro)
    if not mie:
        raise FascicoloNonValido(f"impresa {schema}:{valore} non iscritta nel registro entro {entro}")
    raccolte = {}
    for p in prove:
        if not isinstance(p, tuple) or len(p) != 2 or p[0] not in (RICEVUTA, DOCUMENTO):
            raise FascicoloNonValido(f"prova: (tipo, bytes), con tipo {RICEVUTA!r} o {DOCUMENTO!r}")
        c = p[1]
        if not isinstance(c, bytes) or not c or len(c) > MAX_PROVA:
            raise FascicoloNonValido(f"prova: bytes non vuoti, al più {MAX_PROVA}")
        h = hashlib.sha256(c).hexdigest()
        if h in raccolte:
            raise FascicoloNonValido(f"prova {h[:12]}…: ripetuta")
        raccolte[h] = p
    corpo = canonical_json_jcs(_costruisci(impresa, valido_al, entro, _info(testo_registro, eventi), mie, raccolte))
    if len(corpo) > MAX_FASCICOLO:
        raise FascicoloNonValido(f"fascicolo di oltre {MAX_FASCICOLO} byte: allegare meno prove")
    return corpo


def _eventi(evs, entro, info):
    """Ricontrolla gli eventi di un fascicolo come fa il registro, per quanto si può senza le righe delle altre imprese."""
    if not isinstance(evs, list) or not evs:
        raise FascicoloNonValido("eventi: elenco non vuoto")
    seq_prima, istante_prima, attestazioni = 0, "", set()
    for i, ev in enumerate(evs):
        try:
            R._controlla_evento(ev, i + 1)
        except R.RegistroRotto as e:
            raise FascicoloNonValido(f"eventi[{i}]: {e}") from None
        if R._hash(ev) != ev["hash"]:
            raise FascicoloNonValido(f"eventi[{i}]: hash dell'evento non torna")
        if ev["seq"] <= seq_prima or ev["seq"] > info["eventi"] or ev["registrato"] < istante_prima \
                or ev["registrato"] > entro or ev["impresa"] != evs[0]["impresa"]:
            raise FascicoloNonValido(f"eventi[{i}]: ordine, impresa o istante fuori dal fascicolo")
        if (ev["evento"] == "iscrizione") != (i == 0):
            raise FascicoloNonValido(f"eventi[{i}]: l'iscrizione è il primo evento e uno solo")
        if ev["evento"] == "attestazione":
            attestazioni.add(ev["seq"])
        if ev["evento"] == "revoca" and ev["revoca_seq"] not in attestazioni:
            raise FascicoloNonValido(f"eventi[{i}]: revoca di un'attestazione che non è nel fascicolo")
        if ev["seq"] == info["eventi"] and ev["hash"] != info["ultimo_hash"]:
            raise FascicoloNonValido(f"eventi[{i}]: è l'ultimo del registro ma l'hash non è ultimo_hash")
        seq_prima, istante_prima = ev["seq"], ev["registrato"]
    return evs


def verifica(corpo, testo_registro=None, chiave=None, controllo=None):
    """Il fascicolo (dict) se è valido; altrimenti FascicoloNonValido con il motivo. Per un'impresa PIVA_IT, con la
    chiave dell'operatore oppure con il «controllo» della sua partita IVA (white_list.chiave_di_controllo: è ciò che
    riceve chi controlla da fuori) ogni ricevuta white list allegata deve essere di quella partita IVA."""
    if chiave is not None and controllo is not None:
        raise FascicoloNonValido("chiave dell'operatore oppure controllo della partita IVA, non tutti e due")
    if not isinstance(corpo, bytes) or len(corpo) > MAX_FASCICOLO:
        raise FascicoloNonValido(f"fascicolo: bytes, al più {MAX_FASCICOLO}")
    f = _json(corpo, "fascicolo")
    if not isinstance(f, dict) or set(f) != CHIAVI:
        raise FascicoloNonValido(f"chiavi: esattamente {sorted(CHIAVI)}")
    if f["formato"] != FORMATO:
        raise FascicoloNonValido(f"formato: {FORMATO} (uno 0.2 si verifica con la versione 0.2.0 di questo progetto)")
    if canonical_json_jcs(f) != corpo:
        raise FascicoloNonValido("non è nella forma canonica JCS")
    info = f["registro"]
    if not (isinstance(info, dict) and set(info) == {"sha256", "eventi", "ultimo_hash"}
            and isinstance(info["sha256"], str) and ESA.fullmatch(info["sha256"])
            and isinstance(info["ultimo_hash"], str) and ESA.fullmatch(info["ultimo_hash"])
            and type(info["eventi"]) is int and info["eventi"] >= 1):
        raise FascicoloNonValido("registro: {sha256, eventi (intero ≥ 1), ultimo_hash}")
    entro = f["registrato_entro"]
    if not (R._istante_vero(entro)):
        raise FascicoloNonValido("registrato_entro: AAAA-MM-GGThh:mm:ssZ")
    try:
        R._data(f["valido_al"], "valido_al")
    except R.RegistroRotto as e:
        raise FascicoloNonValido(str(e)) from None
    eventi = _eventi(f["eventi"], entro, info)
    if f["impresa"] != eventi[0]["impresa"]:
        raise FascicoloNonValido("impresa: non è quella degli eventi")
    p = f["prove"]
    if not isinstance(p, dict):
        raise FascicoloNonValido("prove: oggetto {sha256: {tipo, contenuto}}")
    prove = {}
    for h, voce in p.items():
        if not isinstance(voce, dict) or set(voce) != {"tipo", "contenuto"} or voce["tipo"] not in (RICEVUTA, DOCUMENTO):
            raise FascicoloNonValido(f"prove[{h[:12]!r}]: {{tipo, contenuto}}, con tipo {RICEVUTA!r} o {DOCUMENTO!r}")
        b = voce["contenuto"]
        try:
            # la ricodifica c'è più sotto: _costruisci rifà il fascicolo dalle prove decodificate e lo confronta con f
            c = base64.b64decode(b, validate=True) if isinstance(b, str) else None  # classe-ok: C184 ricodifica più sotto
        except (binascii.Error, ValueError):
            c = None
        if c is None or not c or len(c) > MAX_PROVA or hashlib.sha256(c).hexdigest() != h:
            raise FascicoloNonValido(f"prove[{h[:12]!r}]: base64 di un file non vuoto con quella SHA-256")
        prove[h] = (voce["tipo"], c)
    if _costruisci(f["impresa"], f["valido_al"], entro, info, eventi, prove) != f:
        raise FascicoloNonValido("attestazioni, per_tipo o controlli non sono quelli che gli eventi e le prove danno")
    if testo_registro is not None:
        try:
            tutti = R.leggi(testo_registro)
        except (R.RegistroRotto, TypeError) as e:
            raise FascicoloNonValido(f"registro dato per il confronto: {e}") from None
        if _info(testo_registro, tutti) != info:
            raise FascicoloNonValido("registro dato per il confronto: non è quello da cui il fascicolo è tratto")
        if _dell_impresa(tutti, f["impresa"], entro) != eventi:
            raise FascicoloNonValido("eventi: non sono tutti e soli quelli dell'impresa nel registro")
    if chiave is not None or controllo is not None:
        if f["impresa"]["schema"] != "PIVA_IT":
            raise FascicoloNonValido("chiave o controllo: solo per un'impresa con schema PIVA_IT")
        try:
            cercata = white_list.impronta_piva(f["impresa"]["valore"], chiave) if controllo is None else \
                white_list.impronta_da_controllo(f["impresa"]["valore"], controllo)
        except white_list.RicevutaNonValida as e:
            raise FascicoloNonValido(str(e)) from None
        for h in sorted({a["fonte_sha256"] for a in f["attestazioni"] if a["controllo"] == "white_list_ricevuta"}):
            if not hmac.compare_digest(_json(prove[h][1], "prova")["piva_hmac"], cercata):
                raise FascicoloNonValido(f"prova {h[:12]}…: ricevuta di un'altra partita IVA")
    return f
