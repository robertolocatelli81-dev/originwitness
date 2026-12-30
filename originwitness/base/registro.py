"""Registro dei fornitori: un file JSON Lines solo in aggiunta, a catena di hash, chiuso per costruzione.

Ogni riga è un evento; hash = SHA-256 del JSON canonico (RFC 8785, JCS del nucleo comune) dell'evento senza «hash»;
«prev» è l'hash della riga prima (64 zeri per la prima). Eventi:
- iscrizione: un'impresa entra nel registro (solo il suo identificativo);
- attestazione: un fatto con un periodo di validità (white list, DDS EUDR, protocollo di legalità, documento), con
  l'impronta SHA-256 della fonte, un esito e il ruolo di chi lo dichiara; nessun testo libero oltre a un riferimento
  breve. Il registro non controlla la fonte: ogni esito qui è la dichiarazione di una persona, e la lettura lo scrive
  nell'esito («positivo_dichiarato», «negativo_dichiarato»);
- revoca: toglie un'attestazione da una data in poi.
Privacy: nessun campo per nomi, indirizzi o persone; le chiavi ammesse sono solo quelle qui sotto. L'identificativo
dell'impresa è in chiaro: per una ditta individuale la partita IVA è un dato personale, e da un registro solo in
aggiunta non si toglie (lo valuta l'operatore prima di iscriverla).
Che cosa prova la catena: che le righe non sono state cambiate o tolte NEL MEZZO senza rifare tutti gli hash dopo.
Non è firmata: chi può scrivere il file può rifarla tutta, e una coda tolta non si vede. L'ancora è fuori: le marche
del tempo sull'impronta di un fascicolo (che porta l'ultimo hash del registro) o una copia tenuta da un terzo.

Lettura a una data, su due assi: «valido_al» (il giorno di cui si chiede) e «registrato_entro» (che cosa il registro
sapeva fino a quel momento): così un controllo rifà oggi la risposta che il registro dava a una data passata.

Scrittura: un lucchetto per creazione esclusiva (funziona su Linux, macOS e Windows), lettura e verifica dell'intera
catena prima di aggiungere (un registro corrotto non si scrive mai: si ferma), aggiunta in binario con O_APPEND e
fsync. Il file nuovo nasce con permessi del solo proprietario (ACL su Windows) dal nucleo comune.
"""
import hashlib
import os
import re
from datetime import datetime, timezone

from . import identificativi
from .file_privato import scrivi_tutto
from ._nucleo.canonical import canonical_json_jcs
from ._nucleo.files import create_private, read_regular
from ._nucleo.jsonio import JsonRefused, json_loads_strict

FORMATO = "originwitness-registro/0.2"
MAX_REGISTRO = 256 * 1024 * 1024      # quanto un fascicolo (fascicolo.MAX_FASCICOLO), che lo legge
ZERO = "0" * 64
TIPI_ATTESTAZIONE = ("white_list", "dds_eudr", "protocollo_legalita", "documento")
# chi dichiara, in forma di ruolo: lista chiusa, perché un testo libero prima o poi porta un nome
RUOLI = ("operatore", "responsabile_conformita", "responsabile_acquisti", "consulente", "revisore", "altro_incaricato")
COMUNI = {"formato", "seq", "registrato", "evento", "impresa", "prev", "hash"}
PER_EVENTO = {"iscrizione": set(), "attestazione": {"tipo", "valido_dal", "valido_fino", "esito", "fonte_sha256",
                                                    "riferimento", "dichiarante"}, "revoca": {"revoca_seq", "dal"}}
DATA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ISTANTE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
ESA = re.compile(r"[0-9a-f]{64}")


class RegistroRotto(Exception):
    pass


def _data(s, dove):
    if not (isinstance(s, str) and DATA.fullmatch(s)):
        raise RegistroRotto(f"{dove}: data AAAA-MM-GG")
    try:
        datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        raise RegistroRotto(f"{dove}: data inesistente {s!r}")
    return s


def _istante_vero(s):
    """La forma non basta: «2026-99-99T99:99:99Z» ha la forma giusta, e come ultima riga blocca ogni aggiunta."""
    if not (isinstance(s, str) and ISTANTE.fullmatch(s)):
        return False
    try:
        datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _hash(ev):
    return hashlib.sha256(canonical_json_jcs({k: v for k, v in ev.items() if k != "hash"})).hexdigest()


def _controlla_evento(ev, n):
    dove = f"riga {n}"
    if not isinstance(ev, dict):
        raise RegistroRotto(f"{dove}: un evento è un oggetto")
    tipo = ev.get("evento")
    if not isinstance(tipo, str) or tipo not in PER_EVENTO:          # una lista qui non è hashable: si rifiuta prima
        raise RegistroRotto(f"{dove}: evento sconosciuto {tipo!r}")
    attese = COMUNI | PER_EVENTO[tipo]
    if set(ev) != attese:
        raise RegistroRotto(f"{dove}: chiavi {sorted(set(ev) ^ attese)} non previste o mancanti ({FORMATO})")
    if ev["formato"] != FORMATO:
        raise RegistroRotto(f"{dove}: formato {ev['formato']!r}, atteso {FORMATO}")
    if type(ev["seq"]) is not int or not _istante_vero(ev["registrato"]):
        raise RegistroRotto(f"{dove}: seq intero e registrato AAAA-MM-GGThh:mm:ssZ, un istante che esiste")
    imp = ev["impresa"]
    if not isinstance(imp, dict) or set(imp) != {"schema", "valore"}:
        raise RegistroRotto(f"{dove}: impresa = {{schema, valore}}")
    motivo = identificativi.controlla(imp["schema"], imp["valore"])
    if motivo:
        raise RegistroRotto(f"{dove}: {motivo}")
    for k in ("prev", "hash"):
        if not (isinstance(ev[k], str) and ESA.fullmatch(ev[k])):
            raise RegistroRotto(f"{dove}: {k} = 64 cifre esadecimali minuscole")
    if tipo == "attestazione":
        if ev["tipo"] not in TIPI_ATTESTAZIONE:
            raise RegistroRotto(f"{dove}: tipo di attestazione sconosciuto {ev['tipo']!r}")
        dal = _data(ev["valido_dal"], f"{dove}.valido_dal")
        if ev["valido_fino"] is not None and _data(ev["valido_fino"], f"{dove}.valido_fino") < dal:
            raise RegistroRotto(f"{dove}: valido_fino prima di valido_dal")
        if ev["esito"] not in ("positivo", "negativo"):
            raise RegistroRotto(f"{dove}: esito positivo o negativo")
        if not (isinstance(ev["fonte_sha256"], str) and ESA.fullmatch(ev["fonte_sha256"])):
            raise RegistroRotto(f"{dove}: fonte_sha256 = impronta della fonte")
        if ev["dichiarante"] not in RUOLI:
            raise RegistroRotto(f"{dove}: dichiarante = il ruolo di chi dichiara, uno di {list(RUOLI)}, mai un nome")
        r = ev["riferimento"]
        if not (isinstance(r, str) and re.fullmatch(r"[0-9A-Za-z._/-]{1,100}", r)):
            raise RegistroRotto(f"{dove}: riferimento breve (lettere, cifre, . _ / -), non testo libero")
    if tipo == "revoca":
        if type(ev["revoca_seq"]) is not int:
            raise RegistroRotto(f"{dove}: revoca_seq intero")
        _data(ev["dal"], f"{dove}.dal")


def leggi(testo):
    """Bytes del registro → elenco di eventi verificati. Ogni difetto ferma con RegistroRotto e il motivo."""
    if not isinstance(testo, bytes):
        raise TypeError("il registro si legge in bytes")
    if not testo:
        return []
    if not testo.endswith(b"\n"):
        raise RegistroRotto("ultima riga senza a capo: scrittura interrotta?")
    eventi, prev, iscritte, ultimo = [], ZERO, set(), ""
    for n, riga in enumerate(testo.split(b"\n")[:-1], 1):
        if riga.endswith(b"\r"):
            raise RegistroRotto(f"riga {n}: CR prima dell'a capo (il registro si scrive in binario, LF)")
        try:
            ev = json_loads_strict(riga, max_depth=8)
        except JsonRefused as e:
            raise RegistroRotto(f"riga {n}: non è JSON stretto in UTF-8 ({e})") from None
        _controlla_evento(ev, n)
        if canonical_json_jcs(ev) != riga:
            raise RegistroRotto(f"riga {n}: non è nella forma canonica JCS")
        if ev["seq"] != n or ev["prev"] != prev or _hash(ev) != ev["hash"]:
            raise RegistroRotto(f"riga {n}: catena rotta (seq, prev o hash)")
        if ev["registrato"] < ultimo:
            raise RegistroRotto(f"riga {n}: registrato prima della riga precedente")
        chiave = (ev["impresa"]["schema"], ev["impresa"]["valore"])
        if ev["evento"] == "iscrizione":
            if chiave in iscritte:
                raise RegistroRotto(f"riga {n}: impresa già iscritta")
            iscritte.add(chiave)
        elif chiave not in iscritte:
            raise RegistroRotto(f"riga {n}: impresa non iscritta")
        if ev["evento"] == "revoca":
            t = ev["revoca_seq"]
            if not 1 <= t < n or eventi[t - 1]["evento"] != "attestazione" or eventi[t - 1]["impresa"] != ev["impresa"]:
                raise RegistroRotto(f"riga {n}: revoca di un'attestazione inesistente o di un'altra impresa")
        eventi.append(ev)
        prev, ultimo = ev["hash"], ev["registrato"]
    return eventi


def stato_al(eventi, schema, valore, valido_al, registrato_entro=None):
    """Attestazioni di un'impresa valide il giorno valido_al, secondo ciò che il registro sapeva fino a
    registrato_entro (AAAA-MM-GGThh:mm:ssZ; None = tutto). Ritorna un elenco di dict (seq, tipo, esito, riferimento, valido_dal,
    valido_fino, dichiarante, dichiarato_il). esito: «positivo_dichiarato» o «negativo_dichiarato», dalla persona col
    ruolo dichiarante all'istante dichiarato_il (quello della registrazione); che cosa ne provi la fonte lo dice il
    fascicolo (originwitness/fascicolo/FASCICOLO.md, 2.3)."""
    _data(valido_al, "valido_al")
    if registrato_entro is not None and not _istante_vero(registrato_entro):
        raise ValueError("registrato_entro: AAAA-MM-GGThh:mm:ssZ")
    noti = [e for e in eventi if registrato_entro is None or e["registrato"] <= registrato_entro]
    revocate = {e["revoca_seq"] for e in noti if e["evento"] == "revoca" and e["dal"] <= valido_al}
    out = []
    for e in noti:
        if (e["evento"] == "attestazione" and e["impresa"] == {"schema": schema, "valore": valore}
                and e["valido_dal"] <= valido_al and (e["valido_fino"] is None or valido_al <= e["valido_fino"])
                and e["seq"] not in revocate):
            out.append({**{k: e[k] for k in ("seq", "tipo", "riferimento", "valido_dal", "valido_fino", "dichiarante")},
                        "esito": e["esito"] + "_dichiarato", "dichiarato_il": e["registrato"]})
    return out


def aggiungi(percorso, evento, adesso=None):
    """Aggiunge un evento (dict senza formato, seq, registrato, prev, hash) dopo aver verificato tutto il registro.
    Ritorna l'evento scritto."""
    lucchetto = percorso + ".lucchetto"
    try:
        fd = os.open(lucchetto, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)   # classe-ok: C112 file vuoto, nessun dato
    except FileExistsError:
        raise RegistroRotto(f"registro occupato: esiste {os.path.basename(lucchetto)} (scrittura in corso o interrotta)")
    os.close(fd)
    try:
        if os.path.exists(percorso):
            eventi = leggi(read_regular(percorso, MAX_REGISTRO))
        else:
            eventi = None
        prev = eventi[-1]["hash"] if eventi else ZERO
        n = len(eventi) + 1 if eventi else 1
        istante = adesso or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ev = dict(evento, formato=FORMATO, seq=n, registrato=istante, prev=prev)
        ev["hash"] = _hash(ev)
        riga = canonical_json_jcs(ev) + b"\n"
        leggi((b"".join(canonical_json_jcs(e) + b"\n" for e in eventi or [])) + riga)   # tutto il registro ancora valido
        if eventi is None:
            cartella = os.path.dirname(os.path.abspath(percorso))
            fd, tmp = create_private(cartella, ".registro-")
            try:
                scrivi_tutto(fd, riga)
            finally:
                os.close(fd)
            os.replace(tmp, percorso)
        else:
            fd = os.open(percorso, os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0))
            try:
                prima = os.fstat(fd).st_size
                try:
                    scrivi_tutto(fd, riga)
                except BaseException:
                    os.ftruncate(fd, prima)      # mai mezza riga in fondo alla catena: bloccherebbe ogni aggiunta
                    raise
            finally:
                os.close(fd)
        return ev
    finally:
        os.remove(lucchetto)
