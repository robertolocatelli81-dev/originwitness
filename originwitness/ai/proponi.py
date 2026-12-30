"""Proposte di un modello linguistico, marcate e chiuse in originwitness/ai/proposte/ (specifica: originwitness/ai/AI.md).

    python -m originwitness.ai.proponi casi --spec originwitness/legalita/OCDS.md
    python -m originwitness.ai.proponi traduzioni --lingua de
    python -m originwitness.ai.proponi correzione --diff uscita_di_sorveglia_check.txt

Il modello è quello scritto nella variabile d'ambiente ORIGINWITNESS_AI_MODELLO, obbligatoria: nessun modello predefinito
(senza, rifiuto con il motivo). Con ORIGINWITNESS_AI_LOCALE (http://127.0.0.1:PORTA) è un modello che gira su questo computer;
senza, è il servizio del pacchetto anthropic, con la chiave di chi lo usa. Riceve solo un file .md di originwitness/, il
catalogo, o l'uscita della sorveglianza delle norme: niente dati di imprese o persone (gli ingressi che ne sembrano
contenere, o che sembrano contenere un segreto, sono rifiutati). Una proposta non cambia nulla: entra nel progetto
solo come modifica scritta, provata dai test e approvata dall'autore."""
import hashlib
import http.client
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

from originwitness.base import cli, file_privato
from originwitness.base._nucleo.jsonio import json_loads_strict

QUI = os.path.dirname(os.path.abspath(__file__))
PROPOSTE = os.path.join(QUI, "proposte")
PACCHETTO = os.path.dirname(QUI)             # originwitness/: da qui vengono le specifiche che si possono mandare
MARCATURA = ("PROPOSTA GENERATA DA UN MODELLO LINGUISTICO: non è una prova, non è un esito, non ha effetto finché "
             "non diventa una modifica provata dai test e approvata dall'autore Locatelli")
MAX_INGRESSO = 200_000
MAX_RISPOSTA = 4 * 1024 * 1024               # byte letti da un modello locale
TEMPO_LOCALE = 1800                          # secondi: su un computer senza scheda grafica una risposta è lenta
LOCALE = re.compile(r"http://(?:127\.0\.0\.1|\[::1\]):[1-9][0-9]{0,4}")      # non «localhost»: un nome lo decide il sistema
# dati personali o d'impresa che un ingresso non deve portare: e-mail, codice fiscale di persona, partita IVA, IBAN.
# (?<!…) nell'e-mail: si prova solo dall'inizio di ogni parola, non da ogni sua lettera (era quadratica)
SENSIBILI = [re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]+"), re.compile(r"\b[A-Z]{6}[0-9]{2}[A-Z][0-9]{2}[A-Z][0-9]{3}[A-Z]\b"),
             re.compile(r"\bIT[0-9]{2}[A-Z][0-9]{10}[0-9A-Z]{12}\b"), re.compile(r"(?<![0-9])[0-9]{11}(?![0-9])"),
             # segreti: una chiave privata PEM, o «password/secret/token/api_key = valore»
             re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
             re.compile(r"(?i)\b(pass(word|wd)?|secret|token|api[_-]?key)\b\s*[:=]\s*\S{8,}")]
# l'uscita di «sorveglia.py check», e nient'altro: una fonte, il valore di prima, quello di ora; in fondo il conto
USCITA_CHECK = re.compile(r"(?:[a-z0-9_]+:\n  prima: [^\n]+\n  ora:   [^\n]+\n)+(?:[0-9]+ fonti lette su [0-9]+, [0-9]+ cambiate\n?)?")
SCHEMI = {
    "casi": {"type": "object", "additionalProperties": False, "required": ["casi"], "properties": {"casi": {
        "type": "array", "items": {"type": "object", "additionalProperties": False,
                                   "required": ["descrizione", "ingresso", "esito_atteso", "regola_citata"],
                                   "properties": {"descrizione": {"type": "string"}, "ingresso": {"type": "string"},
                                                  "esito_atteso": {"type": "string"},
                                                  "regola_citata": {"type": "string"}}}}}},
    "traduzioni": {"type": "object", "additionalProperties": False, "required": ["voci"], "properties": {"voci": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["codice", "testo"],
                                   "properties": {"codice": {"type": "string"}, "testo": {"type": "string"}}}}}},
    "correzione": {"type": "object", "additionalProperties": False, "required": ["fonti", "file_da_rivedere", "nota"],
                   "properties": {"fonti": {"type": "array", "items": {"type": "string"}},
                                  "file_da_rivedere": {"type": "array", "items": {"type": "string"}},
                                  "nota": {"type": "string"}}}}
ISTRUZIONI = {
    "casi": "Dalla specifica che segue, proponi casi di prova che la mettano in difficoltà: per ognuno l'ingresso, "
            "l'esito atteso e la frase della specifica che lo decide, citata alla lettera. Niente casi che la "
            "specifica non decide.",
    "traduzioni": "Traduci ogni voce del catalogo italiano che segue nella lingua indicata, con lo stesso senso "
                  "giuridico e tecnico, senza aggiungere né togliere informazioni. Al più 400 caratteri per voce.",
    "correzione": "L'uscita che segue è della sorveglianza delle norme: dice quali fonti sono cambiate. Indica quali "
                  "file del progetto vanno riletti per quel cambiamento e perché, senza inventare il contenuto delle "
                  "norme che non vedi."}


class ProposteNonValide(ValueError):
    pass


def _controlla_ingresso(testo):
    if not isinstance(testo, str) or not testo.strip() or len(testo) > MAX_INGRESSO:
        raise ProposteNonValide(f"ingresso: testo non vuoto, al più {MAX_INGRESSO} caratteri")
    for r in SENSIBILI:
        if r.search(testo):
            raise ProposteNonValide("ingresso con dati che sembrano personali o d'impresa: non si manda a un modello")


def _modello():
    m = os.environ.get("ORIGINWITNESS_AI_MODELLO", "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}", m):
        raise ProposteNonValide("ORIGINWITNESS_AI_MODELLO: il nome del modello da usare (obbligatoria: qui non c'è un modello "
                                "predefinito)")
    return m


class _NessunRinvio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                          # il rinvio diventa un errore HTTP: l'ingresso non va altrove


def _conforme(o, schema):
    """`o` ha la forma di uno SCHEMI: un modello può non rispettare lo schema chiesto"""
    if schema["type"] == "object":
        return isinstance(o, dict) and set(o) == set(schema["properties"]) and all(
            _conforme(v, schema["properties"][k]) for k, v in o.items())
    if schema["type"] == "array":
        return isinstance(o, list) and all(_conforme(v, schema["items"]) for v in o)
    return isinstance(o, str)


def _contenuto(tipo, testo):
    try:
        o = json_loads_strict(testo, max_depth=16)
    except ValueError:
        o = None
    if not _conforme(o, SCHEMI[tipo]):
        raise ProposteNonValide("la risposta non è il JSON chiesto: nessuna proposta")
    return o


def _chiedi_locale(indirizzo, modello, tipo, sistema, domanda):
    """Il testo di un programma di questo computer con l'interfaccia /v1/chat/completions (Ollama, llama.cpp…)"""
    if not LOCALE.fullmatch(indirizzo):
        raise ProposteNonValide("ORIGINWITNESS_AI_LOCALE: http://127.0.0.1:PORTA o http://[::1]:PORTA, solo questo computer")
    corpo = {"model": modello, "stream": False, "messages": [{"role": "system", "content": sistema},
                                                              {"role": "user", "content": domanda}],
             "response_format": {"type": "json_schema", "json_schema": {"name": tipo, "strict": True, "schema": SCHEMI[tipo]}}}
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NessunRinvio())     # mai per un proxy
    try:
        req = urllib.request.Request(indirizzo + "/v1/chat/completions", json.dumps(corpo).encode("utf-8"),
                                     {"Content-Type": "application/json"})
        with apri.open(req, timeout=TEMPO_LOCALE) as r:
            grezzo = r.read(MAX_RISPOSTA + 1)
            dichiarati = r.headers.get("Content-Length")
    except (OSError, OverflowError, http.client.HTTPException) as e:       # OverflowError: una porta oltre 65535
        raise ProposteNonValide(f"il modello locale non risponde ({type(e).__name__}): nessuna proposta") from None
    if len(grezzo) > MAX_RISPOSTA or dichiarati is not None and dichiarati != str(len(grezzo)):
        raise ProposteNonValide("la risposta del modello locale è troppo lunga o tagliata: nessuna proposta")
    try:
        scelta, = json_loads_strict(grezzo, max_depth=32)["choices"]
        fine, testo = scelta["finish_reason"], scelta["message"]["content"]
    except (ValueError, KeyError, TypeError):
        raise ProposteNonValide("la risposta del modello locale non ha la forma attesa: nessuna proposta") from None
    if fine != "stop" or not isinstance(testo, str):
        raise ProposteNonValide("il modello locale non ha finito: nessuna proposta")
    return testo


def chiedi(tipo, ingresso, client=None, modello=None):
    """Il contenuto proposto (dict secondo SCHEMI[tipo]). client: un client anthropic (per i test, uno finto).
    modello: in mancanza, quello di ORIGINWITNESS_AI_MODELLO; senza, rifiuto prima di ogni chiamata."""
    _controlla_ingresso(ingresso)
    modello = modello or _modello()
    sistema = ("Lavori per un progetto open source di prove documentali sulla filiera. Proponi soltanto: un umano "
               "decide. Se non sai, dillo nel testo invece di indovinare.")
    domanda = ISTRUZIONI[tipo] + "\n\n" + ingresso
    if client is None and "ORIGINWITNESS_AI_LOCALE" in os.environ:       # anche vuota: chi la scrive non vuole il servizio in rete
        testo = _chiedi_locale(os.environ["ORIGINWITNESS_AI_LOCALE"], modello, tipo, sistema, domanda)
        return _contenuto(tipo, testo), modello + " (locale)"
    if client is None:
        try:
            import anthropic
        except ImportError:
            raise ProposteNonValide("serve il pacchetto anthropic (facoltativo): pip install anthropic") from None
        client = anthropic.Anthropic()
    r = client.beta.messages.create(
        model=modello, max_tokens=16000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMI[tipo]}},
        system=sistema, messages=[{"role": "user", "content": domanda}])
    if r.stop_reason != "end_turn":
        raise ProposteNonValide(f"il modello non ha finito (stop_reason {r.stop_reason!r}): nessuna proposta")
    testo = "".join(b.text for b in r.content if getattr(b, "type", None) == "text")
    return _contenuto(tipo, testo), r.model


def salva(tipo, ingresso, contenuto, modello, adesso=None, cartella=None):
    """Scrive la proposta marcata in un file nuovo di originwitness/ai/proposte/ e ne restituisce il percorso."""
    istante = (adesso or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H%M%SZ")
    cartella = cartella or PROPOSTE            # letta alla chiamata, non alla definizione
    os.makedirs(cartella, exist_ok=True)
    corpo = {"marcatura": MARCATURA, "tipo": tipo, "modello": modello, "creata_il": istante,
             "ingresso_sha256": hashlib.sha256(ingresso.encode("utf-8")).hexdigest(), "contenuto": contenuto}
    percorso = os.path.join(cartella, f"{istante}-{tipo}.json")
    # mai sopra una proposta che c'è già
    file_privato.scrivi(percorso, (json.dumps(corpo, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return percorso


def esegui(argv, client=None, out=sys.stdout, err=sys.stderr):
    p = cli.Parser(prog="python -m originwitness.ai.proponi")
    sub = p.add_subparsers(dest="tipo", required=True)
    sub.add_parser("casi").add_argument("--spec", required=True)
    sub.add_parser("traduzioni").add_argument("--lingua", required=True)
    sub.add_parser("correzione").add_argument("--diff", required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        if a.tipo == "traduzioni":
            if not re.fullmatch(r"[a-z]{2}", a.lingua) or a.lingua == "it":
                raise ProposteNonValide("--lingua: codice ISO 639-1 diverso da it")
            from . import spiega
            voci = {k: v["testi"]["it"] for k, v in spiega.carica()["voci"].items()}
            ingresso = f"Lingua: {a.lingua}\n" + json.dumps(voci, ensure_ascii=False, indent=1)
        else:
            if a.tipo == "casi":       # solo una specifica del pacchetto: non un file qualsiasi del disco
                vero, radice = os.path.realpath(a.spec), os.path.realpath(PACCHETTO)
                if not vero.endswith(".md") or os.path.commonpath([vero, radice]) != radice:
                    raise ProposteNonValide("--spec: un file .md dentro originwitness/")
            opzione = "--spec" if a.tipo == "casi" else "--diff"
            ingresso = cli.leggi(opzione, a.spec if a.tipo == "casi" else a.diff, 4 * MAX_INGRESSO).decode("utf-8")
            if a.tipo == "correzione" and not USCITA_CHECK.fullmatch(ingresso.replace("\r\n", "\n")):
                raise ProposteNonValide("--diff: solo l'uscita di «sorveglia.py check» con almeno un cambiamento")
        contenuto, modello = chiedi(a.tipo, ingresso, client)
        percorso = salva(a.tipo, ingresso, contenuto, modello)
    except (OSError, ValueError) as e:       # ProposteNonValide e un file non UTF-8 (UnicodeDecodeError) sono ValueError
        print(f"errore: {cli.motivo(e)}", file=err)
        return 2
    print(json.dumps({"proposta": percorso, "marcatura": MARCATURA}), file=out)
    return 0


if __name__ == "__main__":
    sys.exit(esegui(sys.argv[1:]))
