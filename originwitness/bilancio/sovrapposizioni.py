"""Appezzamenti dello stesso file che si sovrappongono in parte: coppie e area comune, per bilancio.geo.

Regola di questo progetto (30/12/2026): la documentazione del sistema EUDR non dice nulla sulle sovrapposizioni, quindi
l'esito è un avviso, mai un rifiuto.
- Si confrontano i poligoni a due a due, sulle coordinate troncate a 6 decimali che il sistema conserva, con lati dritti in
  longitudine e latitudine (RFC 7946 §3.1.1). I buchi si tolgono.
- Un bordo comune non è una sovrapposizione. Il troncamento sposta ogni vertice di meno di un milionesimo di grado per
  asse (circa 11 cm), quindi due confini uguali con vertici diversi possono accavallarsi di una striscia sottile: si
  segnala solo l'area comune oltre 1 m² e oltre un milionesimo di grado per la lunghezza, nel riquadro comune, del bordo
  del poligono con meno vertici (somma dei tratti in longitudine e in latitudine: non meno di quella vera).
  Una sovrapposizione più stretta di così non si distingue da un bordo comune, e non è segnalata.
- Un lato lungo più di 180° di longitudine attraversa l'antimeridiano per la via breve. Se letto così il poligono non si
  chiude (gira intorno a un polo) o si incrocia, non è confrontato e l'avviso lo dice.
- Il lavoro ha un tetto (MAX_LAVORO, MAX_COPPIE): oltre, l'avviso dice che la ricerca non è completa. I punti, che non
  hanno un contorno, e i poligoni di file diversi non si confrontano.

Metodo: l'area comune è la somma, su ogni coppia di lati non verticali dei due poligoni, dell'integrale del più basso dei
due sulle longitudini comuni, col segno + se sopra il lato c'è l'esterno e - se c'è l'interno. Prima in numeri interi, sul
piano, per decidere se c'è; poi sull'ellissoide, come geo.area_ettari, per gli ettari."""
import math

from . import geo

GIRO = 360_000_000                       # milionesimi di grado
MAX_LAVORO = 3_000_000                   # coppie di riquadri e di lati confrontate. Misurato il 30/12/2026 (x86_64, Python 3.11,
#                                          un core) su tre file ostili che arrivano al tetto: da 2 a 9 secondi
MAX_COPPIE = 1000                        # coppie elencate
MINIMO_PIANO = 80                        # milionesimi di grado al quadrato: a ogni latitudine non più di 1 m²
BIT = 40                                 # cifre binarie dopo la virgola delle latitudini a metà di un lato


class _Tetto(Exception):
    pass


def _conta(lavoro, n):
    lavoro[0] += n
    if lavoro[0] > MAX_LAVORO:
        raise _Tetto(f"oltre {MAX_LAVORO} confronti")


def _svolgi(anello, ovest=-GIRO // 2):
    """L'anello con le longitudini continue, la più a ovest non prima di `ovest`: None se non si chiude."""
    fuori, giri = [anello[0]], 0
    for (x0, _), (x1, y1) in zip(anello, anello[1:]):
        giri += (x1 - x0 < -GIRO // 2) - (x1 - x0 > GIRO // 2)
        fuori.append((x1 + giri * GIRO, y1))
    if giri:
        return None
    if min(x for x, _ in fuori) < ovest:
        return [(x + GIRO, y) for x, y in fuori]
    return fuori


def _immagini(nome, anelli, chi, lavoro):
    """[(riquadro, lati, anelli, nome, chi, vista dall'altra parte)], una o due; None se il contorno non si legge."""
    contorno = _svolgi(anelli[0])
    if contorno is None:
        return None
    if contorno != anelli[0]:
        try:
            geo._incroci(contorno, nome, "", {"_confronti": lavoro})
        except geo.Rifiuto:
            return None
        finally:
            _conta(lavoro, 0)
    svolti = [contorno] + [_svolgi(a, min(x for x, _ in contorno)) for a in anelli[1:]]
    out = []
    for sposta in (0, GIRO) if max(x for x, _ in contorno) > GIRO // 2 else (0,):
        visti = [[(x - sposta, y) for x, y in a] for a in svolti]
        xs, ys = zip(*visti[0])
        out.append(((min(xs), min(ys), max(xs), max(ys)), _lati(visti), visti, nome, chi, bool(sposta)))
    return out


def _lati(anelli):
    """I lati non verticali da ovest a est, (x0, y0, x1, y1, segno). Il primo anello è il contorno, gli altri i buchi."""
    out = []
    for k, a in enumerate(anelli):
        antiorario = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(a, a[1:])) > 0
        verso = 1 if antiorario == (k == 0) else -1
        for (x0, y0), (x1, y1) in zip(a, a[1:]):
            if x0 < x1:
                out.append((x0, y0, x1, y1, -verso))
            elif x0 > x1:
                out.append((x1, y1, x0, y0, verso))
    return sorted(out)


def _alto(lato, x):
    x0, y0, x1, y1, _ = lato
    return (y0 << BIT) + ((y1 - y0) * (x - x0) << BIT) // (x1 - x0)


def _tratti(a, b, lavoro):
    """Per ogni coppia di lati con longitudini in comune: (segno, inizio, fine, altezze dell'uno e dell'altro ai due capi)."""
    attivi = [[], []]
    for lato, chi in sorted([(x, 0) for x in a] + [(x, 1) for x in b]):
        altri = attivi[1 - chi] = [f for f in attivi[1 - chi] if f[2] > lato[0]]
        _conta(lavoro, 1 + len(altri))
        for f in altri:
            inizio, fine = lato[0], min(lato[2], f[2])
            yield lato[4] * f[4], inizio, fine, _alto(lato, inizio), _alto(lato, fine), _alto(f, inizio), _alto(f, fine)
        attivi[chi].append(lato)


def _piano(tratti):
    """L'area comune sul piano, in milionesimi di grado al quadrato."""
    s = 0
    for segno, inizio, fine, e0, e1, f0, f1 in tratti:
        d0, d1 = e0 - f0, e1 - f1
        somma = abs(d0) + abs(d1)
        scarto = somma if (d0 >= 0) == (d1 >= 0) or not somma else (d0 * d0 + d1 * d1) // somma
        s += segno * (fine - inizio) * (e0 + e1 + f0 + f1 - scarto)
    return s >> (BIT + 2)


def _ettari(tratti):
    parti, grado = [], 1e6 * (1 << BIT)
    for segno, inizio, fine, e0, e1, f0, f1 in tratti:
        d0, d1 = e0 - f0, e1 - f1
        pezzi = [(1.0, min(e0, f0), min(e1, f1))]
        if d0 * d1 < 0:                   # si incrociano: due pezzi, col punto d'incrocio in mezzo
            t = d0 / (d0 - d1)
            m = e0 + (e1 - e0) * t
            pezzi = [(t, min(e0, f0), m), (1 - t, m, min(e1, f1))]
        parti += [segno * math.radians((fine - inizio) / 1e6) * quota * geo.media_seno(y0 / grado, y1 / grado)
                  for quota, y0, y1 in pezzi]
    return math.fsum(parti) * geo.R_AUTALICO ** 2 / 10_000


def _bordo(anelli, w, s, e, n):
    """Quanto bordo cade nel riquadro, al più: per ogni lato, i tratti di longitudine e di latitudine che vi entrano."""
    t = 0
    for a in anelli:
        for (x0, y0), (x1, y1) in zip(a, a[1:]):
            dx, dy = min(max(x0, x1), e) - max(min(x0, x1), w), min(max(y0, y1), n) - max(min(y0, y1), s)
            if dx >= 0 and dy >= 0:
                t += dx + dy
    return t


def _comune(p, q, lavoro):
    """Ettari comuni a due immagini, 0 se non c'è più di un bordo."""
    w, s, e, n = (f(x, y) for f, x, y in zip((max, max, min, min), p[0], q[0]))
    if w >= e or s >= n:
        return 0.0
    _conta(lavoro, (len(p[1]) + len(q[1])) // 4)                        # una passata sui lati, più breve di un confronto
    a, b = ([x for x in o[1] if x[0] < e and x[2] > w] for o in (p, q))
    piano = _piano(_tratti(a, b, lavoro))
    if piano < MINIMO_PIANO or piano <= _bordo(min(p[2], q[2], key=lambda x: sum(map(len, x))), w, s, e, n):
        return 0.0
    return _ettari(_tratti(a, b, lavoro))


def cerca(poligoni, lavoro):
    """poligoni: [(nome, [contorno, buco, ...]), ...], anelli chiusi di (longitudine, latitudine) intere in milionesimi di
    grado. lavoro: un elenco di un intero, lo stesso per più file della stessa dichiarazione. Ritorna gli avvisi."""
    avvisi, immagini, trovate, attive = [], [], {}, []
    if len(poligoni) < 2:
        return []
    try:
        for chi, (nome, anelli) in enumerate(poligoni):
            viste = _immagini(nome, anelli, chi, lavoro)
            if viste is None:
                avvisi.append(f"{nome}: letto attraverso l'antimeridiano non è un contorno semplice, o è troppo intricato: "
                              "le sue sovrapposizioni non sono cercate")
            immagini += viste or ()
        for i in sorted(immagini, key=lambda i: i[0]):
            _conta(lavoro, 1 + len(attive) // 16)                       # un riquadro si scarta in molto meno di un confronto
            attive = [j for j in attive if j[0][2] > i[0][0]]
            for j in attive:
                if j[0][3] <= i[0][1] or i[0][3] <= j[0][1] or i[4] == j[4] or (i[5] and j[5]):
                    continue
                _conta(lavoro, 1)
                ettari = _comune(i, j, lavoro)
                if ettari >= geo.AREA_MINIMA:
                    coppia = tuple(o[3] for o in sorted((i, j), key=lambda o: o[4]))
                    if coppia not in trovate and len(trovate) == MAX_COPPIE:
                        raise _Tetto(f"oltre {MAX_COPPIE} coppie")
                    trovate[coppia] = trovate.get(coppia, 0.0) + ettari
            attive.append(i)
    except _Tetto as e:
        avvisi.append(f"ricerca delle sovrapposizioni non completa ({e}): possono essercene altre")
    return [f"{a} e {b}: si sovrappongono per {h:.4f} ha" for (a, b), h in trovate.items()] + avvisi
