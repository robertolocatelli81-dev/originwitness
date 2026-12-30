#!/usr/bin/env python3
"""Rigenera originwitness/base/allegato1_eudr.json dall'allegato I del regolamento (UE) 2023/1115 (fonte eudr di
norme/fonti.json): per ogni materia prima le voci della nomenclatura combinata dei prodotti interessati, se sono «ex»
(solo la parte descritta dall'allegato) e la data da cui si applicano quando l'allegato ne indica una.
Uso: aggiorna_allegato1.py   uscita 0 = scritto, 2 = fermo.

Legge il testo consolidato CONSOLIDATO (Cellar, inglese e italiano). Si ferma (2) se: gli atti che modificano il
regolamento nello stato accettato (norme/stato.json) non sono quelli integrati nel testo consolidato (va letto il
consolidato nuovo); c'è una rettifica inglese o italiana non ancora letta (RETTIFICHE_LETTE); il testo non si legge; una delle 7 materie prime manca; una data di applicazione non si legge o
non si abbina a una voce; le voci inglesi e italiane non coincidono.
"""
import hashlib, json, os, re, sys
from datetime import datetime, timezone
from html.parser import HTMLParser
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sorveglia as S
from aggiorna_rischio import scarica

USCITA = os.path.join(os.path.dirname(S.QUI), "originwitness", "base", "allegato1_eudr.json")
CONSOLIDATO = "02023R1115-20260918"
CELLAR = f"https://publications.europa.eu/resource/celex/{CONSOLIDATO}"
RETTIFICHE_LETTE = frozenset()          # «CELEX ENG|ITA» come in stato.json: lette, e l'allegato I qui sotto ne tiene conto
LINGUE = {
    "en": {"allegato": ("ANNEX I</p>", "ANNEX II"),
           "materie": {"Cattle": "bovini", "Cocoa": "cacao", "Coffee": "caffe", "Oil palm": "palma",
                       "Rubber": "gomma", "Soya": "soia", "Wood": "legno"},
           "data": r"\(\s*This provision shall apply\s*from\s*(\d{1,2})\s*([A-Za-z]+)\s*(\d{4})\s*\)",
           "mesi": ("january", "february", "march", "april", "may", "june", "july", "august", "september",
                    "october", "november", "december")},
    "it": {"allegato": ("ALLEGATO I</p>", "ALLEGATO II"),
           "materie": {"Bovini": "bovini", "Cacao": "cacao", "Caffè": "caffe", "Palma da olio": "palma",
                       "Gomma": "gomma", "Soia": "soia", "Legno": "legno"},
           "data": r"\(\s*A decorrere\s*dal\s*(\d{1,2})\s*([a-z]+)\s*(\d{4})\s*\)",
           "mesi": ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
                    "ottobre", "novembre", "dicembre")},
}
VOCE = re.compile(r"(ex )?(\d{2}(?:\d{2})?(?: \d{2}){0,3})(?=\s*(?:,|and\b|ed?\b|\D|$))")
TESTA = re.compile(r"(?:(?:ex )?\d{2}(?:\d{2})?(?: \d{2}){0,3}\s*(?:,|and\b|ed?\b)?\s*)+")


class _Tabella(HTMLParser):
    """Righe di tabella come liste di celle; un <br/> diventa \\x00 (i ritorni a capo del sorgente sono solo spazi)."""
    def __init__(self):
        super().__init__()
        self.righe, self.riga, self.cella = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.riga = []
        elif tag == "td" and self.riga is not None:
            self.cella = []
        elif tag == "br" and self.cella is not None:
            self.cella.append("\x00")

    def handle_endtag(self, tag):
        if tag == "td" and self.cella is not None:
            self.riga.append("".join(self.cella))
            self.cella = None
        elif tag == "tr" and self.riga is not None:
            self.righe.append(self.riga)
            self.riga = None

    def handle_data(self, data):
        if self.cella is not None:
            self.cella.append(data)


def atti_integrati(xhtml):
    """Gli atti modificativi elencati in testa al consolidato («►M1 … 2024/3234 …»), come CELEX."""
    t = " ".join(re.sub(r"<[^>]+>", " ", xhtml.decode("utf-8", "replace")).split())
    return sorted({f"3{a}R{int(n):04d}" for a, n in re.findall(r"►M\d+ [^►]*?\(\w+\) (\d{4})/(\d{1,4})", t[:6000])})


def voci(xhtml, lingua):
    """[{"materia", "codice", "ex", "dal"}] dall'allegato I nella lingua data; S.Illeggibile se il testo non torna."""
    L = LINGUE[lingua]
    raw = xhtml.decode("utf-8", "replace")
    i = raw.find(L["allegato"][0])
    j = raw.find(L["allegato"][1], i)
    if i < 0 or j < 0:
        raise S.Illeggibile(f"{lingua}: allegato I non trovato")
    p = _Tabella()
    p.feed(raw[i:j])
    date_nel_testo = len(re.findall(L["data"], " ".join(re.sub(r"<[^>]+>", " ", raw[i:j]).split())))
    out, viste, date_usate = [], set(), 0
    for riga in p.righe:
        nome = re.sub(r"\(\s*\d\s*\)", "", " ".join(riga[0].split())).strip() if len(riga) == 2 else None
        if nome not in L["materie"]:      # una materia prima nuova, o una riga di seguito con altre celle, non si salta zitti
            if any(re.match(r"\s*(►M\d+\s*)?(ex )?\d{4}\b", r) for c in riga for r in c.split("\x00")):
                raise S.Illeggibile(f"{lingua}: riga dell'allegato I con voci doganali e senza una materia prima nota: {str(riga)[:80]}")
            continue
        viste.add(nome)
        ultime = []
        for r in riga[1].split("\x00"):
            r = " ".join(r.replace("►M3", " ").replace("◄", " ").split())
            if re.match(r"(ex )?\d{2}(?:\d{2})?\b", r):
                ultime = []
                for ex, c in VOCE.findall(TESTA.match(r).group(0) + " ."):
                    v = {"materia": L["materie"][nome], "codice": c.replace(" ", ""), "ex": bool(ex), "dal": None}
                    out.append(v)
                    ultime.append(v)
            lette = re.findall(L["data"], r)
            sciolte = re.findall(r"(?<!\d)\d{1,2}\s*(?:" + "|".join(L["mesi"]) + r")\s*\d{4}\b", r, re.I)
            if len(sciolte) != len(lette):           # una data scritta in un'altra forma non passa come «senza data»
                raise S.Illeggibile(f"{lingua}: data non letta dalla regola in «{r[:80]}»")
            for g, m, a in lette:
                if not ultime or m.lower() not in L["mesi"]:
                    raise S.Illeggibile(f"{lingua}: data «{g} {m} {a}» senza voce o con mese sconosciuto")
                for v in ultime:
                    v["dal"] = f"{int(a):04d}-{L['mesi'].index(m.lower()) + 1:02d}-{int(g):02d}"
                date_usate += 1
    if viste != set(L["materie"]):
        raise S.Illeggibile(f"{lingua}: materie prime mancanti {sorted(set(L['materie']) - viste)}")
    if date_usate != date_nel_testo:
        raise S.Illeggibile(f"{lingua}: {date_nel_testo} date di applicazione nel testo, {date_usate} abbinate a voci")
    return out


def main(argv):
    if len(argv) != 1:                                # nessun argomento: un argomento ignorato sarebbe un errore muto
        print(__doc__, file=sys.stderr)
        return 2
    vig = json.load(open(S.STATO, encoding="utf-8")).get("eudr")
    if not vig or vig.get("repeals"):
        print(f"fermo: 32023R1115 abrogato o assente nello stato accettato ({vig})", file=sys.stderr)
        return 2
    if nuove := sorted(set(vig.get("corrects", ())) - RETTIFICHE_LETTE):
        print(f"fermo: rettifiche da leggere: {nuove}", file=sys.stderr)
        return 2
    try:
        en, it = scarica(CELLAR, "en"), scarica(CELLAR, "it")
        integrati = atti_integrati(en)
        if integrati != sorted(vig["amends"]):
            raise S.Illeggibile(f"il consolidato {CONSOLIDATO} integra {integrati}, lo stato accettato elenca "
                                f"{sorted(vig['amends'])}: leggere il consolidato nuovo")
        v_en, v_it = voci(en, "en"), voci(it, "it")
    except S.Illeggibile as e:
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    if v_en != v_it:
        diff = [(a, b) for a, b in zip(v_en, v_it) if a != b][:3] or (len(v_en), len(v_it))
        print(f"fermo: voci diverse tra inglese e italiano: {diff}", file=sys.stderr)
        return 2
    d = {"fonte": "eudr", "atto": "Regolamento (UE) 2023/1115, allegato I, testo consolidato",
         "celex": CONSOLIDATO, "eli": "http://data.europa.eu/eli/reg/2023/1115/2026-09-18",
         "atti_integrati": integrati, "sha256_xhtml_en": hashlib.sha256(en).hexdigest(),
         "letto_il": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
         "nota": "testo consolidato: strumento di documentazione senza effetto giuridico; fa fede la GU. «ex»: solo "
                 "la parte della voce descritta dall'allegato; «dal»: data da cui la voce si applica",
         "voci": v_en}
    with open(USCITA, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(v_en)} voci, {sum(1 for v in v_en if v['dal'])} con data di applicazione, in {USCITA}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
