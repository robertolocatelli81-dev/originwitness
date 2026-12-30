#!/usr/bin/env python3
"""Sorveglianza delle norme e delle fonti: dice quando una fonte seguita è cambiata, non cambia mai le regole da sola.

  sorveglia.py check   legge le fonti vive e le confronta con norme/stato.json
                       uscita 0 = nessun cambiamento, 1 = cambiamento (diff stampata), 2 = fonte illeggibile o registro
                       errato, 3 = tutte e due le cose: una fonte ferma non nasconde una norma cambiata
  sorveglia.py accetta dopo che una persona ha riletto i cambiamenti: scrive stato.json e aggiunge una voce a registro.jsonl
  sorveglia.py verifica controlla la catena di hash di registro.jsonl

Una fonte illeggibile non vale mai «nessun cambiamento» (uscita 2), e non copre le altre: si leggono tutte, i
cambiamenti di quelle lette escono lo stesso. «accetta» tiene per quelle non lette il valore accettato prima e le nomina
nella voce del registro (non_lette). Impronte scelte perché stabili tra due download
(misurato 29/11/2026): elenco dei CELEX collegati via SPARQL (non i byte del Cellar, che cambiano), testo estratto
dell'articolo vigente su Normattiva, sha256 degli XSD, nomi dei file pubblicati, tag dell'ultima release, numeri dei
documenti del Federal Register per un termine (stabili tra due letture, misurato il 2/12/2026).
"""
import hashlib, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

QUI = os.path.dirname(os.path.abspath(__file__))
FONTI, STATO, REGISTRO = (os.path.join(QUI, n) for n in ("fonti.json", "stato.json", "registro.jsonl"))
SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
RELAZIONI = ("amends", "repeals", "based_on", "proposes_to_amend")   # atti che modificano, abrogano, attuano, propongono di modificare
CHIAVI = {"cellar": {"celex"}, "normattiva": {"urn", "articolo"}, "xsd": {"url"},
          "elenco": {"url"}, "github_release": {"repo"}, "file": {"url"}, "federal_register": {"termine"}}
FEDERAL_REGISTER = "https://www.federalregister.gov/api/v1/documents.json"
CONTROLLO_POSITIVO = ("32023R1115", "amends", {"32024R3234", "32025R2650", "32026R2102"})   # noti il 29/11/2026
LETTURE_CELLAR = 10
TENTATIVI, PAUSA = 3, 10               # rete caduta o 5xx: si riprova (07/12/2026: un solo timeout, lavoro rosso)
MAX_RISPOSTA = 256 * 1024 * 1024       # la fonte più grande seguita (confini Natural Earth) è di 13 MB


class Illeggibile(Exception):
    lette, non_lette = {}, {}            # da leggi_tutto: le impronte lette e {id: motivo} delle altre


class SoloHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):      # mai una fonte letta senza TLS
        if not newurl.startswith("https://"):
            raise Illeggibile(f"{req.full_url}: rinvio senza TLS verso {newurl[:100]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


urllib.request.install_opener(urllib.request.build_opener(SoloHttps))    # per urlopen di questo processo, uno script


def scarica(url, accept=None, timeout=90):
    for n in range(1, TENTATIVI + 1):
        try:
            return _scarica(url, accept, timeout)
        except Illeggibile as e:
            causa = e.__cause__
            passeggero = isinstance(causa, OSError) and getattr(causa, "code", 500) >= 500     # HTTPError è un OSError
            if n == TENTATIVI or not passeggero:
                raise
            time.sleep(PAUSA)


def _scarica(url, accept, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "originwitness-norme",
                                               **({"Accept": accept} if accept else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status != 200:
                raise Illeggibile(f"{url}: HTTP {r.status}")
            pezzi, n = [], 0
            while pezzi_letti := r.read(1 << 20):  # a pezzi: read(MAX + 1) riserverebbe il tetto a ogni chiamata
                n += len(pezzi_letti)
                if n > MAX_RISPOSTA:               # mai una risposta senza fine in memoria
                    raise Illeggibile(f"{url}: risposta di oltre {MAX_RISPOSTA} byte")
                pezzi.append(pezzi_letti)
            corta(r, n, url)
            return b"".join(pezzi)
    except Illeggibile:
        raise
    except Exception as e:                       # rete, TLS, HTTP 4xx/5xx: mai «vuoto»
        raise Illeggibile(f"{url}: {type(e).__name__}: {e}") from e


def corta(r, n, url):
    """Illeggibile se la risposta `r` è finita prima dei byte che dichiara: http.client, letto a pezzi con read(k), non
    lo segnala, e una pagina tagliata prima dell'atto nuovo dava «nessun cambiamento»."""
    atteso = getattr(r, "headers", {}).get("Content-Length")
    if isinstance(atteso, str) and atteso.strip().isdigit() and int(atteso) != n:
        raise Illeggibile(f"{url}: risposta tagliata, {n} byte su {atteso.strip()} dichiarati")


def carica_fonti(testo):
    d = json.loads(testo)
    if set(d) != {"versione_registro", "fonti"} or d["versione_registro"] != "0.1" or not isinstance(d["fonti"], list):
        raise ValueError("fonti.json: chiavi o versione non riconosciute")
    visti = set()
    for f in d["fonti"]:
        if not isinstance(f, dict) or f.get("tipo") not in CHIAVI:
            raise ValueError(f"fonti.json: tipo sconosciuto in {f!r}")
        attese = {"id", "tipo", "nota"} | CHIAVI[f["tipo"]]
        if set(f) != attese:
            raise ValueError(f"fonti.json: {f.get('id')!r} ha chiavi {sorted(set(f) ^ attese)} non previste o mancanti")
        if not re.fullmatch(r"[a-z0-9_]+", str(f["id"])) or f["id"] in visti:
            raise ValueError(f"fonti.json: id non valido o doppio {f['id']!r}")
        visti.add(f["id"])
    return d["fonti"]


def collegati(celex, rel, get=scarica):
    q = ("PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> SELECT DISTINCT ?c WHERE { "
         f'?w cdm:resource_legal_id_celex "{celex}"^^<http://www.w3.org/2001/XMLSchema#string> . '
         f"?a cdm:resource_legal_{rel}_resource_legal ?w . ?a cdm:resource_legal_id_celex ?c }}")
    righe = get(SPARQL + "?" + urllib.parse.urlencode({"query": q}), accept="text/csv").decode("utf-8").split("\n")
    if not righe or righe[0].strip() != '"c"':
        raise Illeggibile(f"SPARQL {celex} {rel}: risposta senza intestazione attesa")
    return sorted(r.strip().strip('"') for r in righe[1:] if r.strip())


def rettifiche(celex, get=scarica):
    """«CELEX LINGUA» delle rettifiche inglesi e italiane dell'atto e degli atti che lo modificano. Una rettifica vale solo
    per le lingue in cui è pubblicata, e qui si leggono solo queste due (29/12/2026: le dieci dell'EUDR sono in altre)."""
    q = ("PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> SELECT DISTINCT ?c ?l WHERE { "
         f'?w cdm:resource_legal_id_celex "{celex}"^^<http://www.w3.org/2001/XMLSchema#string> . '
         "{ ?a cdm:resource_legal_corrects_resource_legal ?w } UNION { ?m cdm:resource_legal_amends_resource_legal ?w . "
         "?a cdm:resource_legal_corrects_resource_legal ?m } ?a cdm:resource_legal_id_celex ?c . "
         "?e cdm:expression_belongs_to_work ?a . ?e cdm:expression_uses_language ?l }")
    righe = get(SPARQL + "?" + urllib.parse.urlencode({"query": q}), accept="text/csv").decode("utf-8").split("\n")
    if righe[0].strip() != '"c","l"':
        raise Illeggibile(f"SPARQL {celex} corrects: risposta senza intestazione attesa")
    out = []
    for r in righe[1:]:
        if r.strip():
            m = re.fullmatch(r'"([^",]+)","http://publications\.europa\.eu/resource/authority/language/([A-Z]{3})"', r.strip())
            if not m:
                raise Illeggibile(f"SPARQL {celex} corrects: riga inattesa {r[:80]!r}")
            if m.group(2) in ("ENG", "ITA"):
                out.append(f"{m.group(1)} {m.group(2)}")
    return sorted(out)


def impronta(f, get=scarica):
    t = f["tipo"]
    if t == "cellar":
        return {**{rel: collegati(f["celex"], rel, get) for rel in RELAZIONI}, "corrects": rettifiche(f["celex"], get)}
    if t == "normattiva":
        s = get(f"https://www.normattiva.it/uri-res/N2Ls?{f['urn']}!vig=").decode("utf-8", "replace")
        testo = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))
        # due impaginazioni misurate il 29/11/2026: «Art. 5 …» (leggi) e «Articolo 23 …» (codici)
        m = re.search(r"(?:Art\.|Articolo) " + re.escape(f["articolo"]) + r"(?![\w-])", testo)
        j = testo.find("articolo precedente articolo successivo nascondi", m.end()) if m else -1
        vig = re.findall(r"Testo in vigore dal: (\d{1,2}-\d{1,2}-\d{4})", testo[:m.start()]) if m else []
        if not m or j < 0 or not vig:
            raise Illeggibile(f"Normattiva {f['urn']}: articolo {f['articolo']} o data di vigenza non trovati nella pagina")
        art = testo[m.start():j].strip()
        return {"in_vigore_dal": vig[-1], "sha256_testo": hashlib.sha256(art.encode()).hexdigest(), "inizio": art[:160]}
    if t == "xsd":
        # dal WSDL si seguono gli import ?wsdl=N e ?xsd=N, ricorsivamente: il numero degli schemi non si scrive a mano
        # (29/11/2026: «6» contati a mano, ma lo schema degli errori importa un settimo)
        visti, coda, out = set(), [f"{f['url']}?wsdl"], {}
        while coda:
            u = coda.pop()
            corpo = get(u)
            nome = u.rsplit("?", 1)[1]
            out[nome] = hashlib.sha256(corpo).hexdigest()
            # anche include, redefine e override portano regole in un altro file
            # <xs:import schemaLocation="…?xsd=N"> e <wsdl:import location="…?wsdl=N">
            for m in re.findall(rb'<[A-Za-z0-9_:]*(?:import|include|redefine|override)\b[^>]*?\b(?:schemaLocation|location)="([^"]+)"', corpo):
                n_ = re.search(rb"\?((?:xsd|wsdl)=\d+)$", m)
                if not n_:
                    raise Illeggibile(f"{u}: import inatteso {m[:80]!r}")
                v = f"{f['url']}?{n_.group(1).decode()}"
                if v not in visti:
                    visti.add(v)
                    coda.append(v)
        if len(out) < 2:
            raise Illeggibile(f"{f['url']}: il WSDL non importa nessuno schema")
        return dict(sorted(out.items()))
    if t == "elenco":
        s = get(f["url"]).decode("utf-8", "replace")
        nomi = sorted(set(re.findall(r'href="([^"?/][^"]*)"', s)))
        if not nomi:
            raise Illeggibile(f"{f['url']}: elenco vuoto")
        if any("://" in n for n in nomi):      # 28/12/2026: il JRC rinviava a una pagina «servizio sospeso», letta come elenco
            raise Illeggibile(f"{f['url']}: non è un elenco di file (link verso altri siti)")
        return {"file": nomi}
    if t == "file":                                         # un file di dati: conta il contenuto, al byte
        corpo = get(f["url"])
        if not corpo:
            raise Illeggibile(f"{f['url']}: file vuoto")
        return {"sha256": hashlib.sha256(corpo).hexdigest(), "byte": len(corpo)}
    if t == "federal_register":                             # i numeri dei documenti più recenti per un termine
        q = urllib.parse.urlencode({"conditions[term]": f["termine"], "order": "newest", "per_page": 20,
                                    "fields[]": "document_number"})
        d = json.loads(get(f"{FEDERAL_REGISTER}?{q}"))
        numeri = [x.get("document_number") for x in d.get("results", []) if isinstance(x, dict)]
        if not d.get("count") or not numeri or not all(isinstance(n, str) and n for n in numeri):
            # il termine ha documenti noti: una risposta vuota è un guasto, mai «nessun cambiamento»
            raise Illeggibile(f"Federal Register {f['termine']!r}: nessun documento (controllo positivo fallito)")
        return {"conteggio": d["count"], "documenti": numeri}
    if t == "github_release":
        d = json.loads(get(f"https://api.github.com/repos/{f['repo']}/releases/latest", accept="application/vnd.github+json"))
        return {"tag": d["tag_name"], "pubblicata": d["published_at"]}
    raise ValueError(t)


def _rilegge_cellar(f, letta, get):
    """Le copie del Cellar dietro lo stesso indirizzo non hanno tutte gli stessi atti: il 29/12/2026, su 16 letture di
    fila, 52025PC0982 c'era in 9 e mancava in 7. Un atto visto in una lettura esiste: si uniscono tutte le
    LETTURE_CELLAR, senza fermarsi alla prima uguale allo stato accettato (una copia rimasta indietro nascondeva un atto
    nuovo); un atto tolto davvero manca in tutte."""
    for _ in range(LETTURE_CELLAR - 1):
        altra = impronta(f, get)
        letta = {k: sorted(set(letta[k]) | set(altra[k])) for k in letta}
    return letta


def leggi_tutto(fonti, get=scarica, vecchio=None):
    celex, rel, noti = CONTROLLO_POSITIVO
    if not noti <= set(collegati(celex, rel, get)):        # l'endpoint risponde ma non vede modifiche note: guasto
        raise Illeggibile(f"controllo positivo fallito: SPARQL non restituisce le modifiche note di {celex}")
    out, giu = {}, {}
    for f in fonti:
        try:
            out[f["id"]] = impronta(f, get)
            if vecchio is not None and f["tipo"] == "cellar":
                out[f["id"]] = _rilegge_cellar(f, out[f["id"]], get)
        except Illeggibile as e:
            giu[f["id"]] = str(e)
        except Exception as e:      # una risposta di forma inattesa (JSON senza il campo, limite dell'API): illeggibile,
            giu[f["id"]] = f"risposta inattesa ({type(e).__name__}: {e})"                  # mai uscita 1 «cambiata»
    if giu:
        e = Illeggibile("; ".join(f"{k}: {v}" for k, v in giu.items()))
        e.lette, e.non_lette = out, giu
        raise e
    return out


def differenze(vecchio, nuovo):
    out = []
    for k in sorted(set(vecchio) | set(nuovo)):
        if vecchio.get(k) != nuovo.get(k):
            out.append(f"{k}:\n  prima: {json.dumps(vecchio.get(k), ensure_ascii=False)}\n  ora:   {json.dumps(nuovo.get(k), ensure_ascii=False)}")
    return out


def _h(voce):
    return hashlib.sha256(json.dumps(voce, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def verifica_registro(percorso=REGISTRO, stato=None):
    """Numero di voci se la catena è integra. Con stato (il percorso di stato.json): l'ultima voce deve portare
    l'impronta di QUEL file, altrimenti uno stato cambiato a mano (per esempio l'impronta di uno schema XSD) passa
    con «catena integra». La catena non ha un'ancora esterna: chi può riscrivere il file la rifà tutta, e una coda
    tolta non si vede; l'ancora è la storia git firmata."""
    prec, n, ultimo = "GENESIS", 0, None
    if os.path.exists(percorso):
        with open(percorso, encoding="utf-8") as fh:
            for n, riga in enumerate(fh, 1):
                try:
                    v = json.loads(riga)
                    h = v.pop("hash")
                except (ValueError, KeyError, AttributeError, TypeError):
                    raise ValueError(f"registro.jsonl: riga {n} non è una voce") from None
                if v.get("prev_hash") != prec or _h(v) != h:
                    raise ValueError(f"registro.jsonl: catena rotta alla riga {n}")
                prec, ultimo = h, v
    if stato is not None and (os.path.exists(stato) or ultimo is not None):
        with open(stato, encoding="utf-8") as fh:
            if ultimo is None or _h(json.load(fh)) != ultimo.get("sha256_stato"):
                raise ValueError("stato.json non è quello dell'ultima voce di registro.jsonl (sha256_stato): cambiato "
                                 "senza «accetta»?")
    return n


def accetta(nuovo, chi, stato=STATO, registro=REGISTRO, non_lette=()):
    vecchio = json.load(open(stato, encoding="utf-8")) if os.path.exists(stato) else {}
    prec = "GENESIS"
    if os.path.exists(registro) and verifica_registro(registro):
        with open(registro, encoding="utf-8") as fh:
            prec = json.loads(fh.read().rstrip("\n").split("\n")[-1])["hash"]
    voce = {"as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"), "riletto_da": chi,
            "cambiati": sorted(k for k in set(vecchio) | set(nuovo) if vecchio.get(k) != nuovo.get(k)),
            "sha256_stato": _h(nuovo), "prev_hash": prec, **({"non_lette": sorted(non_lette)} if non_lette else {})}
    voce["hash"] = _h(voce)
    # nome nuovo a ogni scrittura, aperto con "x": un link messo al nome è rifiutato, mai seguito (05/12/2026)
    tmp = f"{stato}.{os.getpid()}.{os.urandom(4).hex()}.tmp"
    try:
        with open(tmp, "x", encoding="utf-8", newline="\n") as fh:      # stessi byte su ogni sistema
            json.dump(nuovo, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, stato)
    except FileExistsError:
        raise   # il nome non era nostro: resta dov'è
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise
    with open(registro, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(voce, ensure_ascii=False, sort_keys=True) + "\n")
    return voce


def main(argv):
    if len(argv) < 2 or argv[1] not in ("check", "accetta", "verifica") or (argv[1] != "accetta" and len(argv) != 2):
        print(__doc__, file=sys.stderr)
        return 2
    if argv[1] == "accetta" and (len(argv) != 3 or not argv[2].strip() or argv[2].strip().startswith("-")
                                 or not argv[2].isprintable()):
        # prima di leggere le fonti; «--help» non è chi ha riletto: finiva nel registro. Un nome con byte non UTF-8 o
        # caratteri di controllo non si scrive nel registro: fermo qui, non con una traccia dopo aver letto tutto
        print("uso: sorveglia.py accetta <chi ha riletto>", file=sys.stderr)
        return 2
    try:
        if argv[1] == "verifica":
            print(f"registro.jsonl: {verifica_registro(stato=STATO)} voci, catena integra, stato.json è quello "
                  "dell'ultima voce")
            return 0
        with open(FONTI, encoding="utf-8") as fh:
            fonti = carica_fonti(fh.read())
        vecchio = json.load(open(STATO, encoding="utf-8")) if os.path.exists(STATO) else {}
        giu = {}
        try:
            nuovo = leggi_tutto(fonti, vecchio=vecchio)
        except Illeggibile as e:
            if not e.non_lette:                       # il controllo positivo è fallito: nessuna fonte è stata letta
                raise
            nuovo, giu = e.lette, e.non_lette
    except (Illeggibile, ValueError, OSError) as e:
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    for k, motivo in giu.items():
        print(f"illeggibile {k}: {motivo}", file=sys.stderr)
        if k in vecchio:
            nuovo[k] = vecchio[k]
    if argv[1] == "accetta":
        if mai := sorted(set(giu) - set(vecchio)):
            print(f"fermo: fonte mai letta, niente da tenere: {mai}", file=sys.stderr)
            return 2
        print(json.dumps(accetta(nuovo, argv[2], non_lette=giu)))
        return 0
    diff = differenze(vecchio, nuovo)
    for d in diff:
        print(d)
    print(f"{len(fonti) - len(giu)} fonti lette su {len(fonti)}, {len(diff)} cambiate")
    return (3 if diff else 2) if giu else 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
