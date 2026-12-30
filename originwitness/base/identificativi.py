"""Identificativi d'impresa ammessi nel registro: solo identificativi, mai nomi (un nome di ditta individuale è un dato
personale). Controlli di forma e cifra di controllo, senza rete.

- LEI: ISO 17442, 20 caratteri, cifre di controllo ISO 7064 MOD 97-10 (misurato il 29/11/2026: 40 LEI italiani veri
  di GLEIF, dati CC0 1.0, tutti validi; riletti il 29/12/2026 altri 100, tutti validi: norme/prova_gleif.py).
- PIVA_IT: partita IVA italiana, 11 cifre, cifra di controllo (misurato: i 100 codici fiscali d'impresa a 11 cifre
  degli stessi 100 record GLEIF, tutti validi). Struttura (sette cifre di matricola, tre dell'ufficio, una di controllo):
  D.M. 23/12/1976; qui si controllano forma e cifra di controllo.
  Undici zeri tornano con la cifra di controllo e non indicano né una matricola né un ufficio: rifiutati. Questo programma
  non sa quale sia la prima matricola e non ha l'elenco dei codici d'ufficio: una matricola o un ufficio di soli zeri, da soli, non sono un rifiuto.
  Non prova che il numero sia assegnato né che la partita sia attiva: per quello serve l'Agenzia delle Entrate.
- EORI: il codice dello Stato membro che lo ha assegnato e fino a 15 caratteri alfanumerici (reg. di esecuzione (UE)
  2015/2447, allegato 12-01, titolo II: «Identifier of the Member State (country code) a2» e «Unique identifier in a
  Member State an..15»; testo consolidato dell'1/07/2026, letto il 29/12/2026). I codici sono i 27 Stati membri (GR
  per la Grecia: nomenclatura dei paesi, non il prefisso EL dell'IVA) e XI per l'Irlanda del Nord. Solo la forma: la
  validità si legge nel sistema EORI. Un numero «ZZ…» o «GB…» non è un EORI dell'Unione.
- IVA_UE: partita IVA di un paese UE con il prefisso del paese (EL per la Grecia, XI per l'Irlanda del Nord), solo
  la FORMA della tabella dell'amministrazione fiscale finlandese «VAT numbers issued by different EU countries»
  (vero.fi, aggiornata il 17/01/2025, letta il 2/12/2026: 9 = cifra, X = cifra o lettera, L = lettera, S = lettera,
  cifra o altro carattere). La cifra di controllo si prova solo per l'Italia (PIVA_IT); per gli altri paesi la
  validità la dice VIES. GB non vale più dal 1/01/2021.
- EUID: European Unique Identifier dei registri delle imprese (BRIS). Reg. di esecuzione (UE) 2021/1042, allegato,
  punto 9 (vigente: nessuna modifica né abrogazione nel Cellar il 2/12/2026): conforme a ISO 6523, con codice del
  paese, identificativo del registro e numero d'iscrizione obbligatori, cifra di verifica facoltativa. La norma non
  fissa la sintassi; qui la forma d'uso «paese + registro, punto, numero» (DICHIARATO da esempi pubblici come
  CYDRCOR.HE000000, qui con il numero azzerato), paese UE o SEE; i codici dei registri non si controllano.
- GLN: GS1 Global Location Number, 13 cifre con la cifra di controllo GS1 (modulo 10, pesi 3 e 1 da destra; GS1
  General Specifications §7.9). GTIN (8, 12, 13 o 14 cifre, stessa cifra di controllo) identifica prodotti, non
  imprese: `gtin_valido` c'è ma GTIN non è uno schema del registro.
"""
import re

SCHEMI = ("LEI", "PIVA_IT", "EORI", "GLN", "IVA_UE", "EUID")
PAESI_BRIS = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES", "FI", "FR", "HR", "HU", "IE", "IT", "LT", "LU",
              "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK", "IS", "LI", "NO"}
_IVA = {   # paese → strutture dopo il prefisso (vero.fi, 17/01/2025)
    "AT": ["U99999999"], "BE": ["9999999999"], "BG": ["999999999", "9999999999"], "HR": ["99999999999"],
    "CY": ["99999999L"], "CZ": ["99999999", "999999999", "9999999999"], "DK": ["99999999"], "EE": ["999999999"],
    "FI": ["99999999"], "FR": ["XX999999999"], "DE": ["999999999"], "EL": ["999999999"], "HU": ["99999999"],
    "IE": ["9S99999L", "9999999LL"], "IT": ["99999999999"], "LV": ["99999999999"], "LT": ["999999999", "999999999999"],
    "LU": ["99999999"], "MT": ["99999999"], "NL": ["999999999B99"], "PT": ["999999999"], "PL": ["9999999999"],
    "RO": ["9" * n for n in range(2, 11)], "SE": ["9999999999" + "01"], "SK": ["9999999999"], "SI": ["99999999"],
    "ES": ["X9999999X"], "XI": ["999999999", "999999999999", "GD999", "HA999"]}
_SIMBOLI = {"9": "[0-9]", "X": "[0-9A-Z]", "L": "[A-Z]", "S": "[0-9A-Z+*]"}


def lei_valido(s):
    return (isinstance(s, str) and re.fullmatch(r"[0-9A-Z]{18}[0-9]{2}", s) is not None
            and int("".join(str(int(c, 36)) for c in s)) % 97 == 1)


def piva_valida(s):
    if not (isinstance(s, str) and re.fullmatch(r"[0-9]{11}", s)) or s == "0" * 11:
        return False
    t = 0
    for i, c in enumerate(s[:10]):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        t += n
    return (10 - t % 10) % 10 == int(s[10])


def _gs1(s, lunghezze):
    if not (isinstance(s, str) and len(s) in lunghezze and re.fullmatch(r"[0-9]+", s)):
        return False
    t = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(s[:-1])))
    return (10 - t % 10) % 10 == int(s[-1])


def gln_valido(s):
    return _gs1(s, (13,))


def gtin_valido(s):
    return _gs1(s, (8, 12, 13, 14))


def _struttura(st):
    # 9, X, L, S sono i simboli della legenda; ogni altro carattere è un letterale delle note (U, B, GD, HA, 01 finale)
    return "".join(_SIMBOLI.get(c, re.escape(c)) for c in st)


_IVA_RE = {p: [re.compile(_struttura(st)) for st in lista] for p, lista in _IVA.items()}


def iva_ue_valida(s):
    if not (isinstance(s, str) and s[:2] in _IVA_RE):          # le lunghezze le fissano le strutture
        return False
    p, resto = s[:2], s[2:]
    if not any(r.fullmatch(resto) for r in _IVA_RE[p]):
        return False
    if p == "ES" and resto[0].isdigit() and resto[-1].isdigit():   # nota della tabella: non entrambi cifre
        return False
    return piva_valida(resto) if p == "IT" else True


def euid_valido(s):
    m = re.fullmatch(r"([A-Z]{2})([A-Z0-9]{1,15})\.([0-9A-Za-z][0-9A-Za-z/-]{0,39})", s) if isinstance(s, str) else None
    return m is not None and m.group(1) in PAESI_BRIS


STATI_EORI = frozenset(("AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE", "IT", "LT",
                        "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK", "XI"))


def eori_valido(s):
    return isinstance(s, str) and re.fullmatch(r"[A-Z]{2}[0-9A-Z]{1,15}", s) is not None and s[:2] in STATI_EORI


def controlla(schema, valore):
    """None se valido, altrimenti il motivo."""
    if schema not in SCHEMI:
        return f"schema d'identificativo sconosciuto {schema!r} (ammessi: {', '.join(SCHEMI)})"
    ok = {"LEI": lei_valido, "PIVA_IT": piva_valida, "EORI": eori_valido, "GLN": gln_valido,
          "IVA_UE": iva_ue_valida, "EUID": euid_valido}[schema](valore)
    return None if ok else f"{schema} non valido: forma o cifra di controllo"
