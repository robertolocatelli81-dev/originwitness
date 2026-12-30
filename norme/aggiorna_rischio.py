#!/usr/bin/env python3
"""Rigenera originwitness/base/rischio_paesi.json dall'allegato del regolamento di esecuzione (UE) 2025/1093 (fonte eudr_paesi di
norme/fonti.json): paesi a basso e ad alto rischio ai sensi dell'art. 29 del regolamento (UE) 2023/1115; ogni altro
paese è a rischio standard (art. 29, par. 2). Uso: aggiorna_rischio.py   uscita 0 = scritto, 2 = fermo.

Si ferma (2) se: lo stato accettato dice che l'atto è modificato o abrogato (va riletto da una persona); il testo non
si legge dal Cellar; le versioni inglese e italiana dell'allegato non hanno gli stessi conteggi; un nome non si abbina
a un codice ISO 3166-1 assegnato. I nomi si abbinano ai codici con i nomi ufficiali di Debian iso-codes (fonte
iso3166_1, sha256 dello stato accettato) e con la tabella ECCEZIONI, scritta e motivata qui sotto.
"""
import hashlib, html, json, os, re, sys, unicodedata
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sorveglia as S

USCITA = os.path.join(os.path.dirname(S.QUI), "originwitness", "base", "rischio_paesi.json")
PAESI = os.path.join(os.path.dirname(S.QUI), "originwitness", "base", "paesi_iso3166.json")
CELEX = "32025R1093"
CELLAR = f"https://publications.europa.eu/resource/celex/{CELEX}"
# nomi dell'allegato (inglese, GU L 2025/1093 del 23/05/2025) che non coincidono con un nome di iso-codes, letti l'1/12/2026
ECCEZIONI = {"iran (islamic republic of)": "IR", "lao people's democratic republic": "LA",
             "micronesia (federated states of)": "FM", "netherlands (kingdom of the)": "NL", "palestine": "PS",
             "republic of korea": "KR", "democratic people's republic of korea": "KP",
             "solomon island": "SB"}       # così nella GU: «Solomon Island», senza la s finale


def scarica(url, lingua):
    """Il testo XHTML dell'atto nella lingua chiesta; ogni errore è Illeggibile (mai «vuoto»). Solo https: il Cellar
    rinvia a un indirizzo http dello stesso ospite (misurato il 2/12/2026), che qui si riscrive in https; in chiaro,
    chi sta sulla rete cambierebbe le liste dei paesi."""
    import urllib.request

    class SoloHttps(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if newurl.startswith("http://publications.europa.eu/"):
                newurl = "https://" + newurl[len("http://"):]
            if not newurl.startswith("https://publications.europa.eu/"):
                raise S.Illeggibile(f"rinvio fuori da https://publications.europa.eu/: {newurl[:100]}")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    req = urllib.request.Request(url, headers={"User-Agent": "originwitness-norme",
                                               "Accept": "application/xhtml+xml", "Accept-Language": lingua})
    try:
        with urllib.request.build_opener(SoloHttps).open(req, timeout=90) as r:
            if not r.geturl().startswith("https://publications.europa.eu/"):
                raise S.Illeggibile(f"risposta da {r.geturl()[:100]}")
            pezzi, n = [], 0
            while n <= S.MAX_RISPOSTA and (pezzo := r.read(1 << 20)):   # a pezzi: read(tetto + 1) riserva il tetto
                pezzi.append(pezzo)
                n += len(pezzo)
            if n > S.MAX_RISPOSTA:
                raise S.Illeggibile(f"risposta di oltre {S.MAX_RISPOSTA} byte")
            S.corta(r, n, url)                 # meno byte di Content-Length: illeggibile, non una pagina più corta
            corpo = b"".join(pezzi)
            tipo = r.headers.get("Content-Type", "")
    except Exception as e:
        raise S.Illeggibile(f"{url} ({lingua}): {type(e).__name__}: {e}")
    if "xhtml" not in tipo or not corpo:
        raise S.Illeggibile(f"{url} ({lingua}): risposta {tipo!r} di {len(corpo)} byte")
    return corpo


def norma(s):
    s = s.replace("’", "'")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()


def liste(xhtml, basso, alto, fine):
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", xhtml.decode("utf-8", "replace"))))
    try:
        a = t[t.index(basso):]
        lb = a[len(basso):a.index(alto)]
        la = a[a.index(alto) + len(alto):a.index(fine)]
    except ValueError:
        raise S.Illeggibile("allegato del 2025/1093: intestazioni delle due liste non trovate")

    def voci(s):
        return [x.strip().rstrip(".").strip() for x in re.split(r",(?![^()]*\))", s) if x.strip()]
    return voci(lb), voci(la)


def main(argv):
    if len(argv) != 1:                                # nessun argomento: un argomento ignorato sarebbe un errore muto
        print(__doc__, file=sys.stderr)
        return 2
    stato = json.load(open(S.STATO, encoding="utf-8"))
    vig = stato.get("eudr_paesi")
    if not vig or vig.get("amends") or vig.get("repeals"):
        print(f"fermo: {CELEX} modificato o abrogato nello stato accettato ({vig}): rileggere l'atto", file=sys.stderr)
        return 2
    iso_ok = stato.get("iso3166_1")
    fonti = {f["id"]: f for f in S.carica_fonti(open(S.FONTI, encoding="utf-8").read())}
    try:
        en = scarica(CELLAR, "en")
        it = scarica(CELLAR, "it")
        corpo_iso = S.scarica(fonti["iso3166_1"]["url"])
        if not iso_ok or hashlib.sha256(corpo_iso).hexdigest() != iso_ok["sha256"]:
            raise S.Illeggibile("iso-codes: sha256 diverso dallo stato accettato")
        bassi, alti = liste(en, "Low risk countries", "High risk countries", "ELI:")
        bi, ai = liste(it, "Paesi a basso rischio", "Paesi ad alto rischio", "ELI:")
    except S.Illeggibile as e:
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    if (len(bi), len(ai)) != (len(bassi), len(alti)):
        print(f"fermo: conteggi diversi tra inglese ({len(bassi)}, {len(alti)}) e italiano ({len(bi)}, {len(ai)})",
              file=sys.stderr)
        return 2
    nomi = {}
    for v in json.loads(corpo_iso)["3166-1"]:
        for k in ("name", "common_name", "official_name"):
            if k in v:
                nomi[norma(v[k])] = v["alpha_2"]
    assegnati = set(json.load(open(PAESI, encoding="utf-8"))["codici"])
    codici = {}
    for gruppo, elenco in (("basso", bassi), ("alto", alti)):
        out = []
        for nome in elenco:
            c = ECCEZIONI.get(norma(nome)) or nomi.get(norma(nome))
            if c is None or c not in assegnati:
                print(f"fermo: «{nome}» non si abbina a un codice ISO 3166-1 assegnato", file=sys.stderr)
                return 2
            out.append(c)
        codici[gruppo] = sorted(out)
    if len(set(codici["basso"])) != len(bassi) or len(set(codici["alto"])) != len(alti) \
            or set(codici["basso"]) & set(codici["alto"]):
        print("fermo: codici doppi o in entrambe le liste", file=sys.stderr)
        return 2
    d = {"fonte": "eudr_paesi", "atto": "Regolamento di esecuzione (UE) 2025/1093 della Commissione, allegato",
         "eli": "http://data.europa.eu/eli/reg_impl/2025/1093/oj", "celex": CELEX,
         "base": "art. 29 del regolamento (UE) 2023/1115; i paesi non elencati sono a rischio standard",
         "letto_il": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
         "vigenza": "nessun atto che modifica o abroga nello stato accettato di norme/stato.json",
         "basso": codici["basso"], "alto": codici["alto"]}
    with open(USCITA, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(codici['basso'])} a basso rischio, {len(codici['alto'])} ad alto rischio in {USCITA}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
