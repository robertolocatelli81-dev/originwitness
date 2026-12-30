"""Coerenza tra le coordinate di un appezzamento e il paese di produzione dichiarato (ProducerCountry), senza rete.

Confini: Natural Earth 1:10m admin 0 (pubblico dominio), semplificati da norme/aggiorna_confini.py e scritti in
originwitness/base/confini_paesi.json come anelli di interi in unità di 1e-4 gradi. Natural Earth disegna i confini DI FATTO e
generalizzati: per questo l'esito è un AVVISO, mai un rifiuto, e scatta solo se nessuna posizione della geometria
cade nel paese dichiarato o entro TOLLERANZA_KM dal suo confine. La longitudine vale anche a ±360° (una posizione
a -180 è la stessa di 180).
- Codici ISO che Natural Earth disegna dentro un altro paese ('ritagli' del file, es. GF nella Francia): hanno la
  loro parte di geometria, che resta anche nel paese; Cayenne è coerente con GF e con FR, Parigi solo con FR.
- Zone che Natural Earth lascia senza codice ISO ('senza_codice': Cipro nord, Somaliland, Kosovo, basi di Akrotiri
  e Dhekelia, Guantanamo, Siachen e altre, 14 in tutto): se nessuna posizione è coerente, una cade nella zona (o entro
  la tolleranza, fuori da ogni paese) e il paese dichiarato è un vicino della zona (o la zona non ha vicini), l'esito
  è 'non controllabile', non 'fuori'.
- 'contese' del file, linea dell'Unione (decisione dell'autore, 01/12/2026): la Crimea, che Natural Earth disegna nella
  Russia, è attribuita a UA (reg. (UE) n. 692/2014); la parte del Sahara occidentale che Natural Earth disegna nel
  Marocco (a sud di 27°40'N) a EH (Corte di giustizia, C-104/16 P e C-399/22). Una posizione lì dichiarata RU o MA
  riceve l'avviso, con il motivo.
- Isole che Natural Earth 1:10m non disegna (es. Capri, Tarawa): se tutte le posizioni sono in mare per Natural
  Earth, a più di TOLLERANZA_KM da ogni paese, e la prima è entro MARE_KM dal paese dichiarato, l'esito è
  'non controllabile'; oltre MARE_KM resta 'fuori' (un atollo lontano, es. Nukunonu, riceve l'avviso anche con il
  paese giusto; così le coordinate 0, 0).
- Limiti: le altre zone contese seguono il controllo di fatto di Natural Earth (es. Golan, Cisgiordania, Aksai Chin,
  Abyei, triangolo di Ilemi, Hala'ib: l'altra dichiarazione riceve l'avviso); dove il confine generalizzato di
  Natural Earth dista più di TOLLERANZA_KM da quello vero, una posizione a ridosso del confine riceve l'avviso.
  Misura dell'1/12/2026 su 172 155 località di GeoNames (cities1000 dell'1/12/2026, CC BY 4.0, sha256 8ff910ca…)
  dichiarate con il loro paese: 72 avvisi (0,042 %), di cui 4 località del Sahara occidentale che GeoNames dà al
  Marocco (avviso voluto, linea dell'Unione), e 255 «non controllabile»; con l'antipodo di una località su 50: 3443
  avvisi su 3443.
"""
import json
import math
import os

TOLLERANZA_KM = 3.0
FONTI_CONTESE = {"UA": "reg. (UE) n. 692/2014, non riconoscimento dell'annessione della Crimea e di Sebastopoli",
                 "EH": "Corte di giustizia UE, C-104/16 P e C-399/22: territorio distinto dal Marocco"}
MARE_KM = 50.0          # posizione in mare per Natural Earth entro questa distanza dal paese: isola non disegnata?
FASCIA = 0.5            # gradi di latitudine per fascia dell'indice
KM_GRADO = 111.32       # km per grado di latitudine (raggio equatoriale: basta per una tolleranza di km)

_DATI = None


def _carica():
    global _DATI
    if _DATI is None:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "base", "confini_paesi.json")
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        _DATI = ({c: _indice(anelli) for c, anelli in d["paesi"].items()},
                 [(z["nome"], frozenset(z["vicini"]), _indice(z["anelli"])) for z in d["senza_codice"]],
                 dict(d["contese"]))
    return _DATI


def _indice(anelli):                 # (x minimo, y minimo, x massimo, y massimo, lati per fascia di latitudine)
    fasce, xs, ys = {}, [], []
    for a in anelli:
        pt = [(a[i] / 1e4, a[i + 1] / 1e4) for i in range(0, len(a), 2)]
        for (x1, y1), (x2, y2) in zip(pt, pt[1:] + pt[:1]):
            for k in range(math.floor(min(y1, y2) / FASCIA), math.floor(max(y1, y2) / FASCIA) + 1):
                fasce.setdefault(k, []).append((x1, y1, x2, y2))
        xs += [p[0] for p in pt]
        ys += [p[1] for p in pt]
    return min(xs), min(ys), max(xs), max(ys), fasce


def _dentro(x, y, fasce):            # pari/dispari su tutti gli anelli (buchi e isole compresi)
    dentro = False
    for x1, y1, x2, y2 in fasce.get(math.floor(y / FASCIA), ()):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            dentro = not dentro
    return dentro


def _vicino(x, y, fasce, km):        # distanza dal confine sotto km (metrica locale: dx scalato con cos(lat))
    k = math.cos(math.radians(y))
    g = km / KM_GRADO
    ovest, est = x - g / max(k, 1e-6), x + g / max(k, 1e-6)
    visti = set()
    for b in range(math.floor((y - g) / FASCIA), math.floor((y + g) / FASCIA) + 1):
        for s in fasce.get(b, ()):
            x1, y1, x2, y2 = s
            if (x1 < ovest and x2 < ovest) or (x1 > est and x2 > est) or s in visti:      # quasi tutti: lontani in longitudine
                continue
            visti.add(s)
            ax, ay, bx, by = (x1 - x) * k, y1 - y, (x2 - x) * k, y2 - y
            dx, dy = bx - ax, by - ay
            t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
            if math.hypot(ax + t * dx, ay + t * dy) <= g:
                return True
    return False


def paese_di(x, y):
    """Il codice del paese che contiene il punto (lon, lat), o None (mare o zona senza codice ISO)."""
    paesi, _, _ = _carica()
    for xx in (x, x - 360.0, x + 360.0):                   # 180 e -180 sono lo stesso meridiano
        for c, (x0, y0, x1, y1, fasce) in paesi.items():
            if x0 <= xx <= x1 and y0 <= y <= y1 and _dentro(xx, y, fasce):
                return c
    return None


def _tocca(x, y, zona, km=TOLLERANZA_KM):   # dentro la zona o entro km dal suo confine, anche oltre l'antimeridiano
    x0, y0, x1, y1, fasce = zona
    g = km / KM_GRADO
    gx = g / max(math.cos(math.radians(y)), 1e-6)
    return any(x0 - gx <= xx <= x1 + gx and y0 - g <= y <= y1 + g
               and (_dentro(xx, y, fasce) or _vicino(xx, y, fasce, km)) for xx in (x, x - 360.0, x + 360.0))


def scambiate(posizioni, codice=None):
    """Il paese in cui cade la prima posizione leggendola [latitudine, longitudine], o None. Con `codice` risponde solo
    per quel paese; senza, solo se la posizione come scritta è a più di MARE_KM da ogni paese e fuori dalle zone."""
    paesi, senza_codice, _ = _carica()
    if not posizioni:
        return None
    x, y = posizioni[0]
    if codice is not None:
        return codice if codice in paesi and _tocca(y, x, paesi[codice]) else None
    if any(_tocca(x, y, z, MARE_KM) for z in [*paesi.values(), *(z for _, _, z in senza_codice)]):
        return None
    return paese_di(y, x)


def coerenza(posizioni, codice):
    """posizioni: [(lon, lat), ...] di una geometria, numeri finiti. Ritorna (esito, motivo) con esito 'coerente' |
    'fuori' | 'non controllabile' (codice senza confini, nessuna posizione, zona senza codice ISO)."""
    paesi, senza_codice, contese = _carica()
    posizioni = list(posizioni)
    if not isinstance(codice, str) or codice not in paesi:
        return "non controllabile", f"{codice!r}: nessun confine Natural Earth per questo codice"
    if not posizioni:
        return "non controllabile", "nessuna posizione da confrontare"
    if any(_tocca(x, y, paesi[codice]) for x, y in posizioni):
        return "coerente", ""
    for nome, vicini, zona in senza_codice:              # zona contesa o non assegnata: vale per i paesi che la toccano
        if (codice in vicini or not vicini) and any(_tocca(x, y, zona) and paese_di(x, y) is None for x, y in posizioni):
            return "non controllabile", (f"nessuna posizione entro {TOLLERANZA_KM:g} km da {codice}, ma una è nella zona "
                                         f"«{nome}», che Natural Earth lascia senza codice ISO")
    sud, nord = min(y for _, y in posizioni) - 1, max(y for _, y in posizioni) + 1
    alla_latitudine = [z for z in paesi.values() if z[1] <= nord and z[3] >= sud]
    if (_tocca(*posizioni[0], paesi[codice], MARE_KM)
            and not any(_tocca(x, y, z) for x, y in posizioni for z in alla_latitudine)):
        return "non controllabile", (f"nessuna posizione entro {TOLLERANZA_KM:g} km da {codice}: sono tutte in mare "
                                     f"per Natural Earth, a più di {TOLLERANZA_KM:g} km da ogni paese e entro "
                                     f"{MARE_KM:g} km da {codice} (un'isola che Natural Earth 1:10m non disegna?)")
    altro = paese_di(*posizioni[0])
    dove = f"cade in {altro}" if altro else "cade in mare o in una zona senza codice ISO"
    if altro is not None and contese.get(altro) == codice:
        dove += f", in una zona che {codice} controlla di fatto e che l'Unione attribuisce a {altro} ({FONTI_CONTESE[altro]})"
    return "fuori", f"nessuna posizione entro {TOLLERANZA_KM:g} km da {codice}: la prima {dove} (confini Natural Earth)"
