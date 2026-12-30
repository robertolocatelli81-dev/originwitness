"""Geolocalizzazione EUDR: controllo di un file GeoJSON prima della dichiarazione di dovuta diligenza.

Regole e fonti (lette il 29/11/2026):
- Reg. (UE) 2023/1115, art. 2(28): latitudine e longitudine con almeno sei cifre decimali; per gli appezzamenti oltre
  4 ettari, esclusi quelli per i bovini, un poligono con punti sufficienti a descriverne il perimetro.
- RFC 7946 (GeoJSON): WGS 84, posizioni [longitudine, latitudine], anelli chiusi.
- Documentazione del sistema d'informazione EUDR, «GeoJSON File Description» (aggiornata il 17/08/2026): tipi ammessi;
  LineString e MultiLineString non accettati; poligoni con almeno quattro posizioni, senza buchi e senza lati che si
  incrociano; proprietà ProducerName, ProducerCountry (ISO 3166-1 alfa-2), ProductionPlace, Area (ettari, per i
  punti; 4 se manca); altre proprietà ignorate dal sistema: qui segnalate, non rifiutate (si segue la loro regola).
- Stessa pagina, «Common GeoJSON file errors» (rilette il 14/12/2026). La nota dice che il sistema tronca le
  coordinate a 6 decimali prima di salvarle («will truncate»), e lo ripete la pagina «Validation Rules» della stessa
  documentazione, alla regola «Geolocation invalid coordinates» («the system truncate the value to 6 decimals»); l'errore
  n. 7 parla di «6 decimals rounding», ma i suoi due esempi danno lo stesso risultato troncando e arrotondando. Il
  regolamento (UE) 2023/1115, art. 2, punto 28, chiede solo «at least six decimal digits» e non dice come si
  riducono; nulla aggiungono le modifiche 2024/3234, 2025/2650 e 2026/2102, il testo consolidato al 18/09/2026, il
  regolamento di esecuzione (UE) 2024/3084 sul sistema d'informazione e la sua modifica 2026/1565 (letti il
  14/12/2026). La regola che descrive il sistema è quindi il troncamento:
  posizioni uguali (n. 7), posizioni tutte su una retta (n. 6) e lati che si incrociano sono un rifiuto, col motivo,
  sulle coordinate come scritte e troncate, in aritmetica esatta dal testo. Il servizio di
  prova ha pubblicato a dicembre 2026 una versione 8.2.4.2 che non troncava e rifiutava oltre 16 decimali; il 30/12/2026
  le sue tre pagine sono identiche a quelle di produzione (8.2.4.1, troncamento) e i suoi XSD V4 non parlano più di 16
  decimali: quel limite non è più pubblicato e qui non è un rifiuto. Gli stessi difetti che comparirebbero
  solo arrotondando (metà lontano dallo zero) sono un avviso in 'avvisi_arrotondamento', non un rifiuto (decisione
  dell'autore, 14/12/2026: «come la normativa indica»); lo è anche un poligono troppo intricato per cercare gli
  incroci nella sola lettura arrotondata. Che cosa faccia il sistema vero con un file non semplice solo come scritto
  non è misurato. Nomi di proprietà riservati o con maiuscole sbagliate («geometry», «productionplace») sono un
  errore (n. 9).
- ProducerCountry e il paese passato da fuori: un codice ASSEGNATO di ISO 3166-1 (originwitness/base/paesi_iso3166.json, Debian
  iso-codes); lo schema XSD della DDS V4 chiede solo [a-zA-Z]{2}, ma un codice non assegnato non è un paese. Anche XK
  (Kosovo: codice d'uso, non ISO) è rifiutato: il sistema EUDR chiede «ISO2 code» e non pubblica l'elenco dei codici
  che accetta (pagina «GeoJSON File Description» del 17/08/2026, letta l'1/12/2026); l'«EUDR Operator API Reference
  v1.0» dice per il paese di produzione «ISO 3166-1 alpha-2 code» e non cita né il Kosovo né XK (72 pagine, lette
  l'1/12/2026). Decisione dell'autore, 01/12/2026: rifiuto, finché una fonte ufficiale non dice che XK è accettato. Coordinate lontane oltre 3 km dal
  paese dichiarato: avviso in 'avvisi_paese'; zone senza codice ISO e isole non disegnate: 'paese_non_controllato'
  (originwitness/bilancio/confini.py, confini Natural Earth).

Il file è letto chiuso per costruzione: chiavi doppie, NaN/Infinity, tipi non previsti dalla grammatica GeoJSON e membri
fuori posto fermano con un motivo; i membri estranei che RFC 7946 §6.1 ammette sono in 'membri_estranei'. I numeri sono letti come testo per contare le cifre decimali scritte: meno di sei è
un avviso, non una non conformità, perché gli zeri finali spesso non vengono scritti (-49.00683 = -49.006830).
«conforme» = la forma del file passa questi controlli, e niente di più (vedi AVVERTENZA, che sta in ogni esito).
«non conforme» = un punto oltre 4 ettari dove la legge chiede il poligono (bovini esclusi).
"""
import json
import math
from decimal import Decimal
import re
import os

from originwitness.base._nucleo.jsonio import json_loads_bounded

from . import confini

DECIMALI_MINIMI = 6
MAX_DECIMALI = 30                        # limite dei conti di questo programma, non del sistema EUDR, che tronca a 6
SOGLIA_ETTARI = 4.0
AREA_PUNTO_PREDEFINITA = 4.0
SCARTO_AREA = 0.1                        # scelta di questo progetto, non della norma: oltre il 10 % è un avviso
AREA_MINIMA = 0.0001                     # ettari; regola «Geolocation area for point» del sistema EUDR
TIPI_GEOMETRIA = {"Point", "MultiPoint", "Polygon", "MultiPolygon", "GeometryCollection"}
TIPI_RIFIUTATI = {"LineString", "MultiLineString"}
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "base", "paesi_iso3166.json"),
          encoding="utf-8") as _fh:
    PAESI_ISO = frozenset(json.load(_fh)["codici"])     # ISO 3166-1 alfa-2, da norme/aggiorna_paesi.py
PROPRIETA_NOTE = {"ProducerName", "ProducerCountry", "ProductionPlace", "Area"}
# «Common GeoJSON file errors» n. 9: «"geometry" or incorrect property keyword case – "productionplace"» è un errore;
# le altre proprietà sconosciute il sistema le ignora (stessa pagina, «Definitions»): qui solo segnalate
PROPRIETA_ERRATE = {k.lower() for k in PROPRIETA_NOTE} | {"geometry"}
MEMBRI = {"FeatureCollection": {"type", "features", "bbox"}, "Feature": {"type", "geometry", "properties", "id", "bbox"},
          "GeometryCollection": {"type", "geometries", "bbox"}}
for _t in ("Point", "MultiPoint", "Polygon", "MultiPolygon", "LineString", "MultiLineString"):
    MEMBRI[_t] = {"type", "coordinates", "bbox"}
MEMBRI_DEFINITI = set().union(*MEMBRI.values())
CRS_WGS84 = {"urn:ogc:def:crs:OGC:1.3:CRS84", "urn:ogc:def:crs:EPSG::4326", "EPSG:4326"}
MAX_CONFRONTI = 5_000_000               # coppie di lati confrontate per poligono in ogni passata; le passate sono al
#                                         più tre (come scritto, troncato, arrotondato), una sola fino a 6 decimali
MAX_CONFRONTI_FILE = 100_000_000        # le stesse coppie, sommate su tutto il file. Misurato il 29/12/2026 (x86_64,
#                                         Python 3.11, un core): 96 131 040 coppie, 20 poligoni, 1,4 MB: 37 s; il
#                                         rifiuto di 21 poligoni arriva dopo 38 s
NUMERO = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?")


ESPONENTE = re.compile(r"[eE][+-]?0*([0-9]+)\Z")
MAX_CIFRE_ESPONENTE = 8                 # contate dopo gli zeri davanti


def _decimale(testo):
    """Decimal del testo, con un limite nostro sull'esponente: MAX_CIFRE_ESPONENTE cifre. Senza, lo stesso file avrebbe
    esiti diversi su macchine diverse. Misurato il 30/12/2026 su Python 3.13: la libreria in C a 64 bit rifiuta da
    1e1000000000000000000 e da 1e-1999999999999999998 (prima, se ci sono cifre davanti); quella a 32 bit già oltre
    425000000, nove cifre; quella in Python legge gli esponenti di ogni lunghezza che arriva qui, ed è la sola che ha il
    Python 3.15 dei runner Linux di GitHub. Otto cifre stanno sotto tutte le soglie, anche con i 64 caratteri di
    MAX_CARATTERI davanti."""
    m = ESPONENTE.search(testo)
    if m and len(m[1]) > MAX_CIFRE_ESPONENTE:
        raise ArithmeticError(f"esponente con più di {MAX_CIFRE_ESPONENTE} cifre")
    return Decimal(testo)


class Numero:
    """Un numero JSON con il testo con cui è scritto."""
    __slots__ = ("testo", "valore")

    def __init__(self, testo):
        # json senza il suo modulo in C legge come cifre anche «６», fino a Python 3.11 (misurato su PyPy 3.10 il
        # 30/12/2026), e float() le prende su ogni Python: lo stesso motivo che dà il modulo in C
        if not NUMERO.fullmatch(testo):
            raise Rifiuto("non è JSON: JSONDecodeError")
        self.testo, self.valore = testo, float(testo)

    def esatto(self, nome="numero"):
        """Il valore come è scritto, per i confronti con una soglia: 4.0000000000000001 è oltre 4, il float no."""
        if len(self.testo) > MAX_CARATTERI:
            raise Rifiuto(f"{nome}: più di {MAX_CARATTERI} caratteri")
        try:
            return _decimale(self.testo)
        except ArithmeticError:
            raise Rifiuto(f"{nome} {self.testo[:40]} con un esponente fuori misura") from None

    def decimali(self):
        if "e" in self.testo.lower():
            return None                   # notazione esponenziale: cifre decimali non leggibili come scritte
        return len(self.testo.split(".")[1]) if "." in self.testo else 0


class Rifiuto(Exception):
    pass


def _coppie(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Rifiuto(f"chiave doppia {k!r}")
        d[k] = v
    return d


def _costante(nome):
    raise Rifiuto(f"{nome} non è un numero JSON")


def leggi(testo):
    """Testo del file → oggetto, con i numeri come Numero. Rifiuta ciò che non è JSON stretto."""
    if isinstance(testo, bytes):
        try:
            testo = testo.decode("utf-8")
        except UnicodeDecodeError:
            raise Rifiuto("il file non è UTF-8")
    if not isinstance(testo, str):
        raise ValueError(f"il file GeoJSON va passato come testo o byte, non {type(testo).__name__}")
    if testo.startswith("\ufeff"):
        raise Rifiuto("BOM all'inizio: RFC 8259 §8.1 non lo ammette nei testi scambiati")
    try:
        return json_loads_bounded(testo, max_depth=64, object_pairs_hook=_coppie, parse_float=Numero, parse_int=Numero,
                                  parse_constant=_costante)
    except Rifiuto:
        raise
    except ValueError as e:
        raise Rifiuto(f"non è JSON: {type(e).__name__}")


def _posizione(p, dove, esito):
    if not isinstance(p, list) or len(p) < 2 or not all(isinstance(x, Numero) for x in p):
        raise Rifiuto(f"{dove}: una posizione è [longitudine, latitudine] (eventuale altitudine), numeri")
    if len(p) > 3:                        # il sistema EUDR: «at least two elements and may be more»
        esito["avvisi_posizioni"].append(f"{dove}: {len(p)} elementi: contano i primi due (RFC 7946 §3.1.1 ne vuole al più tre)")
    lon, lat = p[0].valore, p[1].valore

    def esatto(n):                        # il valore come è scritto: 90.0000000000000001 è oltre 90, il float no
        try:
            return n.esatto("coordinata")
        except Rifiuto as e:
            raise Rifiuto(f"{dove}: {e}") from None
    if any(math.isinf(x.valore) for x in p[2:]):
        raise Rifiuto(f"{dove}: elemento dopo la latitudine fuori dai numeri in doppia precisione")
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise Rifiuto(f"{dove}: fuori da WGS 84 (lon {p[0].testo}, lat {p[1].testo}); ordine longitudine, latitudine")
    for n, nome in ((p[0], "longitudine"), (p[1], "latitudine")):
        d = n.decimali()
        if d is not None and d > MAX_DECIMALI:
            raise Rifiuto(f"{dove}: coordinata ({nome}) con {d} decimali, più dei {MAX_DECIMALI} che questo programma "
                          "calcola: riscriverla con 6")
        if d is None and esatto(n).as_tuple().exponent < -MAX_DECIMALI:      # notazione esponenziale: come in _cifre
            raise Rifiuto(f"{dove}: coordinata {n.testo[:MAX_CARATTERI]} con più di {MAX_DECIMALI} decimali: riscriverla con 6")
        if d is None or d < DECIMALI_MINIMI:
            # avviso, non non conformità: molti serializzatori (JSON.stringify compreso) tolgono gli zeri finali, e
            # -49.00683 può essere -49.006830; la precisione vera non si legge dal testo
            esito["avvisi_decimali"].append(f"{dove}: {nome} {n.testo} scritta con {d if d is not None else '?'} "
                                            f"decimali (art. 2(28): almeno {DECIMALI_MINIMI}; zeri finali tolti?)")
    if not (-180 <= esatto(p[0]) <= 180 and -90 <= esatto(p[1]) <= 90):       # dopo i tetti: il testo qui è corto
        raise Rifiuto(f"{dove}: fuori da WGS 84 (lon {p[0].testo}, lat {p[1].testo}); ordine longitudine, latitudine")
    esito["_posizioni"].append((lon, lat))
    return lon, lat


SCAMBIATE = "; con longitudine e latitudine scambiate cadrebbe in {}: l'ordine è [longitudine, latitudine]"
MAX_CARATTERI = 64                       # di una coordinata di poligono: -180 con 30 decimali ne ha 35
TRONCATE = " dopo il troncamento a 6 decimali del sistema EUDR (documentazione della versione 8.2.4.1, letta il 30/12/2026)"
AVVERTENZA = ("Controllo della forma del file contro le regole pubblicate. «conforme» non dice che il sistema EUDR lo "
              "accetterà, né che il prodotto è a deforestazione zero o legale, né che l'impresa rispetta il "
              "regolamento (UE) 2023/1115: la dovuta diligenza resta dell'operatore.")
ARROTONDATE = " dopo l'arrotondamento a 6 decimali"      # solo avviso: il n. 7 dice «rounding», la regola «truncate»


def _cifre(n):
    """Il numero scritto come (segno, intero delle cifre, esponente): valore = segno·intero·10^esponente, esatto.
    Rifiuta, senza il luogo (lo aggiunge _esatti), ciò che farebbe crescere gli interi senza limite o che Decimal e
    int non leggono: testo lungo, esponente fuori misura, più di MAX_DECIMALI decimali."""
    if len(n.testo) > MAX_CARATTERI:
        raise Rifiuto(f"coordinata scritta con più di {MAX_CARATTERI} caratteri")
    try:
        t = _decimale(n.testo).as_tuple()
    except ArithmeticError:
        raise Rifiuto(f"coordinata {n.testo} con un esponente fuori misura")
    if t.exponent < -MAX_DECIMALI:
        raise Rifiuto(f"coordinata {n.testo} con più di {MAX_DECIMALI} decimali: "
                      "riscriverla con 6")
    if not any(t.digits):
        return 1, 0, 0                    # zero: 0e9999999 chiederebbe 10**9999999
    return (-1 if t.sign else 1), int("".join(map(str, t.digits))), t.exponent


def _scala(n, d):
    """Il numero per 10^d, troncato verso lo zero, intero: esatto a ogni lunghezza (Decimal con la precisione
    predefinita, 28 cifre, arrotonderebbe prima di troncare)."""
    s, m, e = _cifre(n)
    return s * (m * 10 ** (e + d) if e + d >= 0 else m // 10 ** (-(e + d)))


def _micro(n):
    """Il numero come lo salva il sistema EUDR: troncato a 6 decimali («will truncate coordinate points to 6 decimal
    places before storing», GeoJSON File Description del 17/08/2026), in milionesimi di grado."""
    return _scala(n, 6)


def _arrotondato(n):
    """Il numero arrotondato a 6 decimali, metà lontano dallo zero, in milionesimi di grado: l'altra lettura della
    pagina (errore comune n. 7: «6 decimals rounding»)."""
    v = _scala(n, 7)
    return (abs(v) + 5) // 10 * (-1 if v < 0 else 1)


def _esatti(anello, dove):
    """Le posizioni come interi esatti alla precisione scritta più fine dell'anello, almeno 6 decimali (così fino a 6
    decimali scritti sono gli stessi interi di _micro). Va chiamata per prima: ferma le coordinate che _cifre rifiuta."""
    try:
        d = max(max(DECIMALI_MINIMI, -_cifre(x)[2]) for p in anello for x in p[:2])
    except Rifiuto as e:
        raise Rifiuto(f"{dove}: {e}") from None
    return [(_scala(p[0], d), _scala(p[1], d)) for p in anello]


def _incrociano(a, b, c, d):
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if v == 0 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = o(a, b, c), o(a, b, d), o(c, d, a), o(c, d, b)
    if o1 != o2 and o3 != o4:
        return True

    def su(p, q, r):
        return min(p[0], r[0]) <= q[0] <= max(p[0], r[0]) and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])
    return (o1 == 0 and su(a, c, b)) or (o2 == 0 and su(a, d, b)) or (o3 == 0 and su(c, a, d)) or (o4 == 0 and su(c, b, d))


A_WGS84, E2_WGS84 = 6378137.0, 0.00669437999014      # semiasse maggiore e eccentricità² dell'ellissoide WGS 84


def _q(seno):
    e = math.sqrt(E2_WGS84)
    return (1 - E2_WGS84) * (seno / (1 - E2_WGS84 * seno * seno) - math.log((1 - e * seno) / (1 + e * seno)) / (2 * e))


_QP = _q(1.0)
R_AUTALICO = A_WGS84 * math.sqrt(_QP / 2)


# il seno della latitudine autalica come somma di seni dei multipli dispari della latitudine: la funzione è dispari e
# periodica, e ogni termine è circa e² (0,0067) volte il precedente: 8 bastano alla precisione di un float
_NODI = [math.pi * (k + 0.5) / 64 for k in range(64)]
SERIE = [(m, sum(_q(math.sin(x)) * math.sin(m * x) for x in _NODI) / 32 / _QP) for m in range(1, 16, 2)]


def media_seno(f1, f2):
    """La media del seno della latitudine autalica lungo un lato dritto fra le latitudini f1 e f2, in gradi."""
    meta, mezzo = math.radians(f1 + f2) / 2, math.radians(f2 - f1) / 2
    return sum(c * math.sin(m * meta) * (math.sin(m * mezzo) / (m * mezzo) if mezzo else 1.0) for m, c in SERIE)


def area_ettari(anello):
    """Area di un anello chiuso [(lon, lat), ...] sull'ellissoide WGS 84, in ettari. Lati rettilinei in longitudine e
    latitudine come in RFC 7946 §3.1.1, sulla sfera di uguale area (raggio autalico): ogni lato vale la sua differenza di
    longitudine per la media, lungo il lato, del seno della latitudine autalica. La media è in forma chiusa, quindi il
    costo di un lato non dipende dalla sua lunghezza (29/12/2026: diviso in tratti da 0,0005°, un file di 551 byte con
    lati da un polo all'altro costava 7 secondi)."""
    s = 0.0
    for (l1, f1), (l2, f2) in zip(anello, anello[1:]):
        s += math.radians(l2 - l1) * media_seno(f1, f2)
    return abs(s) * R_AUTALICO ** 2 / 10_000


def _incroci(pos, dove, nota, esito):
    lati = list(zip(pos, pos[1:]))
    alti = [(min(a[1], b[1]), max(a[1], b[1])) for a, b in lati]
    # in ordine di longitudine minima: si confrontano solo i lati le cui longitudini si sovrappongono (gli altri non
    # possono toccarsi). Tutte le coppie, un file di 100 000 vertici teneva occupato il controllo per più di un'ora
    ordine = sorted(range(len(lati)), key=lambda k: min(lati[k][0][0], lati[k][1][0]))
    confronti = 0
    for n, i in enumerate(ordine):
        fine = max(lati[i][0][0], lati[i][1][0])
        for j in ordine[n + 1:]:
            if min(lati[j][0][0], lati[j][1][0]) > fine:
                break
            confronti += 1
            esito["_confronti"][0] += 1
            if esito["_confronti"][0] > MAX_CONFRONTI_FILE:
                raise Rifiuto(f"{dove}: il file ha troppi poligoni intricati (oltre {MAX_CONFRONTI_FILE} coppie di lati con "
                              f"longitudini sovrapposte in tutto{nota}): dividere il file")
            if confronti > MAX_CONFRONTI:
                raise Rifiuto(f"{dove}: poligono troppo intricato per controllare gli incroci{nota} (oltre {MAX_CONFRONTI} "
                              "coppie di lati con longitudini sovrapposte): dividerlo")
            if alti[i][1] < alti[j][0] or alti[j][1] < alti[i][0]:
                continue                  # latitudini disgiunte: non si toccano
            a, b = min(i, j), max(i, j)
            if b == a + 1 or (a == 0 and b == len(lati) - 1):
                continue                  # lati adiacenti: condividono un vertice
            if _incrociano(*lati[a], *lati[b]):
                raise Rifiuto(f"{dove}: lati che si incrociano ({a} e {b}){nota}, non accettato dal sistema EUDR")


def _doppi(pos, dove, nota):
    """Errore comune n. 7: due posizioni uguali (l'ultima chiude l'anello e non conta)."""
    visti = {}
    for k, q in enumerate(pos[:-1]):
        if q in visti:
            raise Rifiuto(f"{dove}: posizioni {visti[q]} e {k} uguali{nota} (errore comune n. 7)")
        visti[q] = k


def _retta(pos, dove, nota):
    """Errore comune n. 6: tutte le posizioni su una retta (prodotti vettoriali nulli, interi esatti)."""
    (x0, y0) = pos[0]
    altro = next((q for q in pos[1:] if q != pos[0]), None)
    if altro is None or all((altro[0] - x0) * (y - y0) - (altro[1] - y0) * (x - x0) == 0 for x, y in pos[1:]):
        raise Rifiuto(f"{dove}: posizioni tutte su una retta{nota} (errore comune n. 6)")


def _poligono(c, dove, esito):
    if not isinstance(c, list) or not c:
        raise Rifiuto(f"{dove}: un poligono è un elenco di anelli")
    if len(c) > 1:
        raise Rifiuto(f"{dove}: poligono con buchi, non accettato dal sistema EUDR (dividerlo in due poligoni)")
    anello = c[0]
    if not isinstance(anello, list) or len(anello) < 4:
        raise Rifiuto(f"{dove}: un poligono ha almeno quattro posizioni")
    pos = [_posizione(p, f"{dove}[{i}]", esito) for i, p in enumerate(anello)]
    es = _esatti(anello, dove)            # per primo: rifiuta i numeri che renderebbero enormi i conti che seguono
    if es[0] != es[-1]:                   # per valore: 10.000000 e 10.0000000 sono la stessa posizione (RFC 7946 §3.1.6)
        raise Rifiuto(f"{dove}: anello non chiuso (prima e ultima posizione diverse)")
    lon = [x for x, _ in pos]
    if max(lon) - min(lon) > 180:         # RFC 7946 §3.1.9: a cavallo dell'antimeridiano si divide; qui i lati sono
        esito["avvisi_area"].append(      # letti dritti in longitudine e l'area esce quella del giro lungo
            f"{dove}: il poligono copre più di 180° di longitudine: se attraversa l'antimeridiano va diviso in due "
            "(RFC 7946 §3.1.9); l'area calcolata qui non è la sua")
    lati = frozenset(frozenset(x) for x in zip(pos, pos[1:]))      # senza verso né punto di partenza
    if lati in esito["_poligoni"]:
        esito["avvisi_area"].append(f"{dove}: poligono uguale a {esito['_poligoni'][lati]}: la sua area è contata due volte "
                                    "(che cosa ne faccia il sistema EUDR non è scritto)")
    else:
        esito["_poligoni"][lati] = dove
    tr = [(_micro(p[0]), _micro(p[1])) for p in anello]
    ar = [(_arrotondato(p[0]), _arrotondato(p[1])) for p in anello]
    # prima i doppi (n. 7): un vertice ripetuto fa toccare due lati, e il motivo giusto è questo
    _doppi(tr, dove, TRONCATE)
    fatte = []
    for nota, v in (("", es), (TRONCATE, tr)):
        if v not in fatte:                # fino a 6 decimali scritti le letture sono uguali: una passata sola
            _retta(v, dove, nota)
            _incroci(v, dove, nota, esito)
            fatte.append(v)
    if ar not in fatte:                   # l'arrotondamento: solo avviso, la regola del sistema è il troncamento
        try:
            _doppi(ar, dove, ARROTONDATE)
            _retta(ar, dove, ARROTONDATE)
            _incroci(ar, dove, ARROTONDATE, esito)
        except Rifiuto as e:
            esito["avvisi_arrotondamento"].append(f"{e} (il sistema EUDR tronca: avviso, non rifiuto)")
    a = area_ettari(pos)
    if a == 0:
        raise Rifiuto(f"{dove}: poligono di area nulla")
    esito["_anelli"].append((dove, [tr]))
    return a


def _membri(o, tipo, dove, esito):
    """RFC 7946 §6.1 ammette membri estranei («name», che scrivono GDAL e QGIS): segnalati, non rifiutati. Rifiutati quelli
    che un altro tipo definisce (§7.1), una proprietà dell'EUDR fuori da 'properties' (andrebbe persa in silenzio) e
    un «crs» diverso da WGS 84 (§4: le coordinate sarebbero altre)."""
    for k in sorted(set(o) - MEMBRI[tipo]):
        if k.lower() in MEMBRI_DEFINITI or k.lower() in PROPRIETA_ERRATE:
            raise Rifiuto(f"{dove}: membro {k!r} non previsto per {tipo}")
        if k.lower() == "crs":
            c = o[k]
            nome = c.get("properties", {}).get("name") if isinstance(c, dict) and isinstance(c.get("properties"), dict) else None
            if not (isinstance(nome, str) and nome in CRS_WGS84):
                raise Rifiuto(f"{dove}: 'crs' diverso da WGS 84 (o non leggibile): il sistema EUDR vuole WGS 84")
        esito["membri_estranei"].append(f"{dove}: {k!r} (RFC 7946 §6.1; la documentazione EUDR non ne parla)")


def _riquadro(o, dove, posizioni, esito):
    """bbox (RFC 7946 §5): facoltativo, e il sistema EUDR non dice di usarlo. Se c'è e non contiene ciò che descrive, uno
    dei due è sbagliato: avviso, non rifiuto."""
    if "bbox" not in o:
        return
    b = o["bbox"]
    if not (isinstance(b, list) and len(b) in (4, 6) and all(isinstance(x, Numero) for x in b)):
        esito["avvisi_posizioni"].append(f"{dove}: bbox non è un elenco di 4 o 6 numeri (RFC 7946 §5)")
        return
    ovest, sud, est, nord = (b[i].valore for i in (0, 1, len(b) // 2, len(b) // 2 + 1))
    # ovest > est: il riquadro attraversa l'antimeridiano (§5.2)
    if not all(sud <= lat <= nord and (ovest <= lon <= est if ovest <= est else lon >= ovest or lon <= est) for lon, lat in posizioni):
        esito["avvisi_posizioni"].append(f"{dove}: bbox non contiene tutte le posizioni")


def _geometria(g, dove, esito, props, bovini):
    if not isinstance(g, dict) or not isinstance(g.get("type"), str):
        raise Rifiuto(f"{dove}: una geometria è un oggetto con 'type'")
    t = g["type"]
    if t in TIPI_RIFIUTATI:
        raise Rifiuto(f"{dove}: {t} non descrive un luogo di produzione e non è accettato dal sistema EUDR")
    if t not in TIPI_GEOMETRIA:
        raise Rifiuto(f"{dove}: tipo di geometria sconosciuto {t!r}")
    _membri(g, t, dove, esito)
    if t == "GeometryCollection":
        gs = g.get("geometries")
        if not isinstance(gs, list) or not gs:
            raise Rifiuto(f"{dove}: GeometryCollection senza geometrie")
        for i, x in enumerate(gs):
            k = len(esito["_posizioni"])
            _geometria(x, f"{dove}.geometries[{i}]", esito, props, bovini)
            _riquadro(x, f"{dove}.geometries[{i}]", esito["_posizioni"][k:], esito)
        return
    if "coordinates" not in g:
        raise Rifiuto(f"{dove}: manca 'coordinates'")
    c = g["coordinates"]
    if t in ("Point", "MultiPoint"):
        punti = [c] if t == "Point" else c
        if t == "MultiPoint" and (not isinstance(c, list) or not c):
            raise Rifiuto(f"{dove}: MultiPoint senza punti")
        for i, p in enumerate(punti):
            _posizione(p, f"{dove}[{i}]" if t == "MultiPoint" else dove, esito)
        area = props.get("Area")
        esito["punti"] += len(punti)
        if area is None and not bovini:
            esito["avvisi_area"].append(f"{dove}: punto senza Area: il sistema EUDR mette {AREA_PUNTO_PREDEFINITA:g} ha, "
                                        "un appezzamento più grande vuole il poligono")
        if area is not None and area.esatto(f"{dove}: Area") > Decimal(str(SOGLIA_ETTARI)) and not bovini:
            esito["serve_poligono"].append(f"{dove}: punto con Area {area.testo} ha > {SOGLIA_ETTARI:g}: "
                                           "art. 2(28) chiede un poligono")
        return
    poligoni = [c] if t == "Polygon" else c
    if t == "MultiPolygon" and (not isinstance(c, list) or not c):
        raise Rifiuto(f"{dove}: MultiPolygon senza poligoni")
    for i, p in enumerate(poligoni):
        a = _poligono(p, f"{dove}[{i}]" if t == "MultiPolygon" else dove, esito)
        esito["poligoni"] += 1
        esito["ettari_calcolati"] += a


def _proprieta(p, dove, esito):
    if p is None:
        return {}
    if not isinstance(p, dict):
        raise Rifiuto(f"{dove}: 'properties' è un oggetto o null")
    for k in sorted(set(p) - PROPRIETA_NOTE):
        if k.lower() in PROPRIETA_ERRATE:
            raise Rifiuto(f"{dove}: proprietà {k!r} non valida per il sistema EUDR (errore comune n. 9: nome "
                          "riservato o maiuscole sbagliate)")
        esito["proprieta_ignorate"].append(f"{dove}: {k!r} (il sistema EUDR la ignora)")
    if "Area" in p and (not isinstance(p["Area"], Numero) or not p["Area"].esatto(f"{dove}: Area") >= Decimal(str(AREA_MINIMA))):
        raise Rifiuto(f"{dove}: Area è un numero di ettari non minore di {AREA_MINIMA} (regola del sistema EUDR)")
    if "ProducerCountry" in p and not (isinstance(p["ProducerCountry"], str)
                                        and re.fullmatch(r"[A-Z]{2}", p["ProducerCountry"])):
        raise Rifiuto(f"{dove}: ProducerCountry è un codice ISO 3166-1 alfa-2 (due lettere maiuscole)")
    if "ProducerCountry" in p and p["ProducerCountry"] not in PAESI_ISO:
        raise Rifiuto(f"{dove}: ProducerCountry {p['ProducerCountry']!r} non è un codice assegnato di ISO 3166-1")
    for k in ("ProducerName", "ProductionPlace"):
        if k in p and not isinstance(p[k], str):
            raise Rifiuto(f"{dove}: {k} è una stringa")
    return p


def controlla(testo, bovini=False, paese=None, confronti=None):
    """Controlla un file GeoJSON di geolocalizzazione. Ritorna un dict con 'esito' = 'conforme' | 'non conforme' |
    'rifiutato', i motivi e i conteggi. bovini=True: appezzamenti per bovini (art. 2(28): niente obbligo di poligono).
    paese: paese di produzione dichiarato fuori dal file (es. nella DDS), per gli elementi senza ProducerCountry; le
    coordinate lontane dal paese dichiarato sono un avviso in 'avvisi_paese' (originwitness/bilancio/confini.py), mai un rifiuto;
    quelle in una zona senza codice ISO vanno in 'paese_non_controllato'. I difetti di un poligono che comparirebbero
    solo arrotondando a 6 decimali sono un avviso in 'avvisi_arrotondamento', mai un rifiuto. 'avvisi_area': un punto
    senza Area (vale 4 ettari per il sistema), un poligono la cui Area dichiarata dista oltre il 10 % da quella
    calcolata e un poligono uguale a uno già letto (stessi lati).
    'avvisi_sovrapposizione': le coppie di poligoni del file che hanno un'area in comune, con gli ettari, e se la ricerca non
    è stata completa (originwitness/bilancio/sovrapposizioni.py). 'avvisi_posizioni': posizioni con più di tre elementi, bbox malformato o che non contiene le posizioni. Senza un paese il luogo non si controlla, e
    l'esito lo dice in 'paese_non_controllato'; due coordinate scambiate si vedono solo se cadono lontano da ogni
    paese. confronti: un elenco che comincia come [0], lo stesso per più file della stessa dichiarazione, perché il tetto
    MAX_CONFRONTI_FILE e quello delle sovrapposizioni valgano per tutti insieme (bilancio.dds, bilancio.sd). Un paese che non è un codice assegnato, o un file che non è testo né byte, è un errore di chi chiama:
    ValueError."""
    if paese is not None and not (isinstance(paese, str) and paese in PAESI_ISO):
        raise ValueError(f"paese {paese!r}: non è un codice assegnato di ISO 3166-1")
    from . import sovrapposizioni        # qui: importa questo modulo
    confronti = [0] if confronti is None else confronti
    confronti += [[0]] * (len(confronti) == 1)                          # il secondo posto conta il lavoro delle sovrapposizioni
    esito = {"avvisi_decimali": [], "avvisi_arrotondamento": [], "serve_poligono": [], "proprieta_ignorate": [],
             "membri_estranei": [], "avvisi_paese": [], "avvisi_area": [], "avvisi_posizioni": [], "avvisi_sovrapposizione": [],
             "_poligoni": {}, "_anelli": [], "_confronti": confronti, "paese_non_controllato": [], "punti": 0, "poligoni": 0, "ettari_calcolati": 0.0}
    try:
        o = leggi(testo)
        if not isinstance(o, dict) or not isinstance(o.get("type"), str):
            raise Rifiuto("la radice è un oggetto GeoJSON con 'type'")
        if o["type"] != "FeatureCollection":     # «Change Log», versione 8.2.4 (dicembre 2026), EUDR-COMMODITIES-PRODUCER-GEO-INVALID
            raise Rifiuto("$: «GeoJSON must be a FeatureCollection with a list of features» (sistema EUDR)")
        _membri(o, "FeatureCollection", "$", esito)
        fs = o.get("features")
        if not isinstance(fs, list) or not fs:
            raise Rifiuto("$: FeatureCollection senza features")
        tutte = []
        for f, dove in ((f, f"$.features[{i}]") for i, f in enumerate(fs)):
            if not isinstance(f, dict) or f.get("type") != "Feature":
                raise Rifiuto(f"{dove}: ogni elemento di features è un Feature")
            _membri(f, "Feature", dove, esito)
            if "geometry" not in f or f["geometry"] is None:
                raise Rifiuto(f"{dove}: Feature senza geometria")
            props = _proprieta(f.get("properties"), f"{dove}.properties", esito)
            esito["_posizioni"] = []
            prima, punti = esito["ettari_calcolati"], esito["punti"]
            _geometria(f["geometry"], f"{dove}.geometry", esito, props, bovini)
            _riquadro(f["geometry"], f"{dove}.geometry", esito["_posizioni"], esito)
            _riquadro(f, dove, esito["_posizioni"], esito)
            if "bbox" in o:
                tutte += esito["_posizioni"]
            misurati, area = esito["ettari_calcolati"] - prima, props.get("Area")
            if area is not None and esito["punti"] == punti and abs(area.valore - misurati) > SCARTO_AREA * misurati:
                esito["avvisi_area"].append(f"{dove}: Area {area.testo} ha, i poligoni ne misurano {misurati:.4f}")
            codice = props.get("ProducerCountry", paese)
            if codice is not None:
                e, motivo = confini.coerenza(esito["_posizioni"], codice)
                if e != "coerente":
                    if confini.scambiate(esito["_posizioni"], codice):
                        motivo += SCAMBIATE.format(codice)
                    esito["avvisi_paese" if e == "fuori" else "paese_non_controllato"].append(f"{dove}: {motivo}")
            else:
                esito["paese_non_controllato"].append(f"{dove}: nessun paese dichiarato: il luogo non è confrontato con niente")
                if altro := confini.scambiate(esito["_posizioni"]):
                    esito["avvisi_paese"].append(f"{dove}: la prima posizione è lontana da ogni paese" + SCAMBIATE.format(altro))
        _riquadro(o, "$", tutte, esito)
        esito["avvisi_sovrapposizione"] = sovrapposizioni.cerca(esito["_anelli"], confronti[1])
    except Rifiuto as e:
        return {"esito": "rifiutato", "motivo": str(e)}
    del esito["_posizioni"], esito["_poligoni"], esito["_anelli"], esito["_confronti"]
    esito["ettari_calcolati"] = round(esito["ettari_calcolati"], 4)
    esito["esito"] = "non conforme" if esito["serve_poligono"] else "conforme"
    esito["avvertenza"] = AVVERTENZA
    return esito
