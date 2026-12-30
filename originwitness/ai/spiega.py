"""Spiegazioni degli esiti da un catalogo fisso (originwitness/ai/catalogo.json): stesso codice, stessa frase, nessun modello.
Ogni risposta dice se la voce è «approvato» (approvata da una persona, con il nome) o ancora «proposta»."""
import json
import os
import re

FORMATO = "originwitness-catalogo-esiti/0.1"
CATALOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogo.json")
LINGUA = re.compile(r"[a-z]{2}")


class CatalogoNonValido(ValueError):
    pass


def carica(percorso=CATALOGO):
    with open(percorso, encoding="utf-8") as fh:
        c = json.load(fh)
    if not isinstance(c, dict) or set(c) != {"formato", "voci"} or c["formato"] != FORMATO \
            or not isinstance(c["voci"], dict):
        raise CatalogoNonValido(f"catalogo: {{formato: {FORMATO}, voci}}")
    for k, v in c["voci"].items():
        if not (isinstance(v, dict) and set(v) == {"stato", "approvato_da", "testi"}):
            raise CatalogoNonValido(f"{k}: {{stato, approvato_da, testi}}")
        if v["stato"] not in ("proposta", "approvato") or (v["stato"] == "approvato") != isinstance(
                v["approvato_da"], str) or (v["approvato_da"] is not None and not v["approvato_da"].strip()):
            raise CatalogoNonValido(f"{k}: «approvato» solo con il nome di chi approva, «proposta» senza")
        t = v["testi"]
        if not isinstance(t, dict) or "it" not in t or not all(
                LINGUA.fullmatch(lg) and isinstance(x, str) and 0 < len(x) <= 400 for lg, x in t.items()):
            raise CatalogoNonValido(f"{k}: testi per lingua (ISO 639-1), italiano compreso, al più 400 caratteri")
    return c


def spiega(codice, lingua="it", catalogo=None):
    """{codice, lingua, testo, stato}. Codice o lingua che il catalogo non ha: CatalogoNonValido con le alternative."""
    c = catalogo or carica()
    v = c["voci"].get(codice) if isinstance(codice, str) else None
    if v is None:
        raise CatalogoNonValido(f"codice {codice!r} non nel catalogo")
    if not isinstance(lingua, str) or lingua not in v["testi"]:
        raise CatalogoNonValido(f"{codice}: lingua {lingua!r} non disponibile (ci sono {sorted(v['testi'])})")
    return {"codice": codice, "lingua": lingua, "testo": v["testi"][lingua], "stato": v["stato"]}
