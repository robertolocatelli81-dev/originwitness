"""Livello di rischio di un paese ai sensi dell'art. 29 del regolamento (UE) 2023/1115, dall'allegato del regolamento di
esecuzione (UE) 2025/1093 (originwitness/base/rischio_paesi.json, rigenerato da norme/aggiorna_rischio.py): «basso», «alto», oppure
«standard» per ogni altro paese. Nessun punteggio nostro: solo la classificazione dell'atto, con la sua fonte. Per i
prodotti di soli paesi a basso rischio l'art. 13 del regolamento (UE) 2023/1115 prevede la dovuta diligenza
semplificata; il modulo lo segnala, la valutazione resta dell'operatore. L'art. 13 è quello del testo di origine anche
nel testo consolidato del 18/09/2026 (letto sul Cellar il 14/12/2026): i regolamenti (UE) 2024/3234 e 2025/2650 e il
regolamento delegato (UE) 2026/2102 (che modifica solo l'allegato I) non lo toccano. Art. 38, paragrafo 2: gli articoli da 3
a 13, da 16 a 24, 26, 31 e 32 si applicano dal 30 dicembre 2026. Paragrafo 3: dal 30 giugno 2027 per gli operatori che
sono persone fisiche o micro o piccole imprese (direttiva 2013/34/UE, art. 3, paragrafi 1 e 2, primo comma), stabiliti
come tali entro il 31 dicembre 2024, e non per i prodotti dell'allegato del regolamento (UE) n. 995/2010 (legno), per
i quali vale il 30 dicembre 2026 (riletto sul testo consolidato il 29/12/2026).
"""
import json
import os

from .geo import PAESI_ISO

_DATI = None


def _carica():
    global _DATI
    if _DATI is None:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "base", "rischio_paesi.json")
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        _DATI = (frozenset(d["basso"]), frozenset(d["alto"]), d["eli"])
    return _DATI


def livello(codice):
    """{"paese", "livello": basso|standard|alto, "fonte"}; ValueError se il codice non è assegnato in ISO 3166-1."""
    if not isinstance(codice, str) or codice not in PAESI_ISO:
        raise ValueError(f"{codice!r}: non è un codice ISO 3166-1 alfa-2 assegnato")
    basso, alto, eli = _carica()
    lv = "basso" if codice in basso else "alto" if codice in alto else "standard"
    return {"paese": codice, "livello": lv, "fonte": f"reg. di esecuzione (UE) 2025/1093, allegato ({eli})"}


def semplificata(codici):
    """True se tutti i paesi di produzione sono a basso rischio (art. 13 del regolamento (UE) 2023/1115); lista vuota:
    ValueError (senza paesi non c'è nulla da valutare)."""
    codici = list(codici)
    if not codici:
        raise ValueError("nessun paese di produzione")
    return all(livello(c)["livello"] == "basso" for c in codici)
