"""Copertura forestale 2020 di un appezzamento secondo la mappa JRC GFC2020 V4, letta a pezzi dal COG globale
(specifica: originwitness/bilancio/GFC.md).

Fonte (letta il 2/12/2026): «Global map of forest cover 2020 - version 4», European Commission, Joint Research Centre,
doi:10.2905/JRC.3KATEH8, emessa il 30/09/2026, licenza EUPL v1.2 nella scheda del catalogo JRC. File:
JRC_GFC2020_V4_COG.tif (40 491 726 377 byte): BigTIFF tassellato 1024×1024, DEFLATE, 8 bit, 4 320 000 × 1 680 000
pixel di 1/12000 di grado, origine (-180, 80), WGS 84. Valori 1 = foresta nel 2020, 0 = non foresta (misurato: solo
0 e 1; significato dal catalogo, DICHIARATO). Per l'EUDR la mappa è una fonte non obbligatoria, non esclusiva e non
giuridicamente vincolante: qui si contano pixel, non si dà un giudizio.

Lettura: solo https verso il server JRC; richieste a intervallo di byte; ogni risposta deve avere lo stesso ETag
(il file non cambia durante una lettura); per ogni tessera usata si tiene la SHA-256 dei byte compressi. Nessun dato
JRC entra nel repository: l'esito porta i conteggi e le impronte."""
import hashlib
import json
import math
import re
import struct
import urllib.request
import zlib
from urllib.parse import urlsplit

from originwitness.base import cli

from . import geo

COG = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/FOREST/GFC2020/LATEST/single-cog/JRC_GFC2020_V4_COG.tif"
HOST = "jeodpp.jrc.ec.europa.eu"
FORMATO = "originwitness-gfc2020/0.2"
CITAZIONE = "European Commission, Joint Research Centre, Global map of forest cover 2020 - version 4, doi:10.2905/JRC.3KATEH8"
MAX_TESSERE = 64
MAX_FILE = 25 * 1024 * 1024    # «Geolocation data size» del sistema EUDR, come originwitness/bilancio/dds.py
MAX_PIXEL = 5_000_000          # circa 43 000 ettari all'equatore (pixel di 1/12000 di grado), meno altrove
MAX_TESSERA = 4 * 1024 * 1024  # byte compressi di una tessera
MAX_LAVORO = 200_000_000       # pixel del rettangolo × vertici, sommati sui poligoni (ogni pixel si prova contro ogni lato)
TEMPO = 60
UA = "originwitness-gfc"


class GfcNonValido(ValueError):
    pass


def lettore_http(url=COG):
    """prendi(inizio, fine) → (byte, etag) con una richiesta a intervallo; solo https verso il server JRC."""
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname != HOST or p.netloc != HOST:
        raise GfcNonValido(f"url: solo https://{HOST}/…")

    def prendi(inizio, fine):
        req = urllib.request.Request(url, headers={"Range": f"bytes={inizio}-{fine}", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=TEMPO) as r:
            arrivo = urlsplit(r.geturl())
            if arrivo.hostname != HOST or arrivo.scheme != "https":    # 29/12/2026: il JRC rinvia a una pagina di
                raise GfcNonValido(                                    # «temporary unavailability» su un altro ospite
                    f"il server JRC rinvia altrove ({arrivo.scheme}://{arrivo.hostname}): mappa non raggiungibile "
                    "ora (servizio sospeso?); nessun esito, riprovare più tardi")
            if r.status != 206:
                raise GfcNonValido(f"il server non ha dato l'intervallo richiesto (HTTP {r.status})")
            m = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/[0-9*]+", r.headers.get("Content-Range") or "")
            if not m or int(m[1]) != inizio or int(m[2]) > fine:       # i byte di un altro intervallo sarebbero altri pixel
                raise GfcNonValido("il server ha risposto con un intervallo di byte diverso da quello chiesto")
            dati = r.read(fine - inizio + 2)  # classe-ok: C190 chi chiama confronta la lunghezza con quella chiesta
            return dati, r.headers.get("ETag")
    return prendi


class Cog:
    """L'intestazione del COG (prima IFD, risoluzione piena) e la lettura delle tessere."""

    def __init__(self, prendi):
        self.prendi, self.etag = prendi, None
        h = self._leggi(0, 65535, esatto=False)       # un file più corto dà meno byte: ammesso solo qui
        if h[:4] != b"II+\x00" or struct.unpack("<HH", h[4:8]) != (8, 0):
            raise GfcNonValido("non è un BigTIFF little-endian")
        off = struct.unpack("<Q", h[8:16])[0]
        if off + 8 > len(h):
            raise GfcNonValido("prima IFD fuori dall'intestazione letta")
        n = struct.unpack("<Q", h[off:off + 8])[0]
        if not 1 <= n <= 100 or off + 8 + n * 20 > len(h):
            raise GfcNonValido("IFD non leggibile")
        t = {}
        for i in range(n):
            q = off + 8 + i * 20
            tag, typ, cnt = struct.unpack("<HHQ", h[q:q + 12])
            t[tag] = (typ, cnt, h[q + 12:q + 20])

        def uno(tag):
            typ, cnt, v = t.get(tag, (0, 0, b""))
            if cnt != 1 or typ not in (3, 4, 16):
                raise GfcNonValido(f"tag {tag} mancante o non scalare")
            return struct.unpack("<" + {3: "H", 4: "I", 16: "Q"}[typ], v[:{3: 2, 4: 4, 16: 8}[typ]])[0]

        def doppi(tag, k):
            typ, cnt, v = t.get(tag, (0, 0, b""))
            o = struct.unpack("<Q", v)[0] if v else 0
            if typ != 12 or cnt != k or o + 8 * k > len(h):
                raise GfcNonValido(f"tag {tag}: {k} double attesi")
            return struct.unpack("<" + "d" * k, h[o:o + 8 * k])
        self.larghezza, self.altezza = uno(256), uno(257)
        if (uno(258), uno(259), uno(277), uno(339)) != (8, 8, 1, 1) or uno(317) != 1 or uno(284) != 1:
            raise GfcNonValido("atteso: 8 bit senza segno, una banda, DEFLATE senza predittore")
        self.senza_dato = None
        if 42113 in t:                                  # GDAL_NODATA: testo; fino a 8 byte sta nella voce stessa
            cnt, v = t[42113][1:]
            o = struct.unpack("<Q", v)[0]
            testo = (v[:cnt] if cnt <= 8 else h[o:o + cnt]).split(b"\0")[0].strip()
            self.senza_dato = testo.decode("ascii", "replace")[:20]
            if self.senza_dato == "1":
                raise GfcNonValido("il file dichiara «senza dato» il valore 1, che qui conta come foresta")
        self.tw, self.th = uno(322), uno(323)
        if not (16 <= self.tw <= 4096 and 16 <= self.th <= 4096):
            raise GfcNonValido("dimensione delle tessere fuori misura")
        sx, sy, _ = doppi(33550, 3)
        tie = doppi(33922, 6)
        if tie[:3] != (0.0, 0.0, 0.0) or not (0 < sx < 1 and 0 < sy < 1):
            raise GfcNonValido("georeferenziazione inattesa")
        self.x0, self.y0, self.sx, self.sy = tie[3], tie[4], sx, sy
        self.across = -(-self.larghezza // self.tw)
        self.down = -(-self.altezza // self.th)
        for tag, tipo in ((324, 16), (325, 4)):
            typ, cnt, _ = t.get(tag, (0, 0, b""))
            if typ != tipo or cnt != self.across * self.down:
                raise GfcNonValido(f"tag {tag}: indice delle tessere inatteso")
        self.off_offsets = struct.unpack("<Q", t[324][2])[0]
        self.off_counts = struct.unpack("<Q", t[325][2])[0]
        self.impronte = {}

    def _leggi(self, inizio, fine, esatto=True):
        dati, etag = self.prendi(inizio, fine)
        if not etag:
            raise GfcNonValido("il server non dà l'ETag: impossibile sapere se il file è lo stesso")
        if self.etag is None:
            self.etag = etag
        elif etag != self.etag:
            raise GfcNonValido("il file è cambiato durante la lettura (ETag diverso)")
        n = fine - inizio + 1
        if len(dati) > n or (esatto and len(dati) != n) or (not esatto and len(dati) < 16):
            raise GfcNonValido("risposta più corta o più lunga dell'intervallo")
        return dati

    def tessera(self, tr, tc):
        """I pixel della tessera (riga, colonna), bytes di tw*th."""
        i = tr * self.across + tc
        o = struct.unpack("<Q", self._leggi(self.off_offsets + 8 * i, self.off_offsets + 8 * i + 7))[0]
        n = struct.unpack("<I", self._leggi(self.off_counts + 4 * i, self.off_counts + 4 * i + 3))[0]
        if not 0 < n <= MAX_TESSERA:
            raise GfcNonValido(f"tessera {tr},{tc}: dimensione {n} fuori misura")
        corpo = self._leggi(o, o + n - 1)
        self.impronte[f"{tr},{tc}"] = hashlib.sha256(corpo).hexdigest()
        d = zlib.decompressobj()
        try:
            px = d.decompress(corpo, self.tw * self.th + 1)
        except zlib.error as e:
            raise GfcNonValido(f"tessera {tr},{tc}: DEFLATE non valido ({e})") from None
        if len(px) != self.tw * self.th or not d.eof:
            raise GfcNonValido(f"tessera {tr},{tc}: {len(px)} pixel invece di {self.tw * self.th}")
        return px


def _geometrie(testo):
    """(poligoni, punti) dal GeoJSON già controllato da originwitness/bilancio/geo.py: anelli come elenchi di (lon, lat)."""
    feats = json.loads(testo)["features"]
    poligoni, punti = [], []

    def g(x):
        t = x["type"]
        if t == "Point":
            punti.append(tuple(x["coordinates"][:2]))
        elif t == "MultiPoint":
            punti.extend(tuple(c[:2]) for c in x["coordinates"])
        elif t == "Polygon":
            poligoni.append([[tuple(p[:2]) for p in a] for a in x["coordinates"]])
        elif t == "MultiPolygon":
            poligoni.extend([[tuple(p[:2]) for p in a] for a in pol] for pol in x["coordinates"])
        elif t == "GeometryCollection":
            for y in x["geometries"]:
                g(y)
    for f in feats:
        g(f["geometry"])
    return poligoni, punti


def _dentro(x, y, anelli):
    d = False
    for a in anelli:
        for (x1, y1), (x2, y2) in zip(a, a[1:]):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                d = not d
    return d


def trovato(e):
    """Ciò che geo.py ha trovato sul file resta nell'esito: un punto di 500 ettari è «non conforme» e si contava in silenzio."""
    return {k: v for k, v in e.items() if k in ("esito", "serve_poligono", "paese_non_controllato") or k.startswith("avvisi_")}


def copertura(testo, prendi=None, url=COG):
    """Conta i pixel di foresta 2020 dentro gli appezzamenti (centri dei pixel nei poligoni; per i punti il pixel che
    li contiene). → dict con formato, conteggi per appezzamento e totali, ETag, impronte delle tessere."""
    e = geo.controlla(testo)
    if e["esito"] == "rifiutato":
        raise GfcNonValido(f"geolocalizzazione rifiutata: {e['motivo']}")
    poligoni, punti = _geometrie(testo)
    cog = Cog(prendi or lettore_http(url))
    tessere = {}

    def px(col, row):
        tr, tc = row // cog.th, col // cog.tw
        if (tr, tc) not in tessere:
            if len(tessere) >= MAX_TESSERE:
                raise GfcNonValido(f"oltre {MAX_TESSERE} tessere: dividere il file")
            tessere[(tr, tc)] = cog.tessera(tr, tc)
        v = tessere[(tr, tc)][(row % cog.th) * cog.tw + col % cog.tw]
        if v not in (0, 1):
            raise GfcNonValido(f"valore di pixel {v} non previsto (attesi 0 e 1)")
        return v

    def cella(lon, lat):
        col, row = math.floor((lon - cog.x0) / cog.sx), math.floor((cog.y0 - lat) / cog.sy)
        if not (0 <= col < cog.larghezza and 0 <= row < cog.altezza):
            raise GfcNonValido(f"({lon}, {lat}) fuori dalla mappa (latitudini da {cog.y0 - cog.altezza * cog.sy:.0f} "
                               f"a {cog.y0:.0f})")
        return col, row
    risultati, totale, lavoro, campioni = [], 0, 0, 0          # le tre somme sono di tutto il file
    for i, anelli in enumerate(poligoni):
        xs = [p[0] for a in anelli for p in a]
        ys = [p[1] for a in anelli for p in a]
        c0, r0 = cella(min(xs), max(ys))
        c1, r1 = cella(max(xs), min(ys))
        if (c1 - c0 + 1) * (r1 - r0 + 1) > MAX_PIXEL:
            raise GfcNonValido(f"poligono {i}: oltre {MAX_PIXEL} pixel nel suo rettangolo")
        lavoro += (c1 - c0 + 1) * (r1 - r0 + 1) * len(xs)
        if lavoro > MAX_LAVORO:
            raise GfcNonValido(f"poligono {i}: troppi vertici per l'estensione (oltre {MAX_LAVORO} prove nel file): dividere il file")
        # i pixel che il perimetro attraversa e il cui centro è fuori: un appezzamento più stretto di un pixel, o
        # disegnato tra una fila di centri e l'altra, altrimenti conta zero pixel anche in piena foresta
        bordo, passo = set(), min(cog.sx, cog.sy) / 2
        for a in anelli:
            for (x1, y1), (x2, y2) in zip(a, a[1:]):
                k = max(1, math.ceil(max(abs(x2 - x1), abs(y2 - y1)) / passo))
                campioni += k
                if campioni > MAX_PIXEL:
                    raise GfcNonValido(f"poligono {i}: perimetri di oltre {MAX_PIXEL} mezzi pixel nel file: dividere il file")
                for j in range(k + 1):
                    bordo.add(cella(x1 + (x2 - x1) * j / k, y1 + (y2 - y1) * j / k))
        bordo = sorted(c for c in bordo if not _dentro(cog.x0 + (c[0] + 0.5) * cog.sx, cog.y0 - (c[1] + 0.5) * cog.sy,
                                                       anelli))
        n = foresta = 0
        for row in range(r0, r1 + 1):
            lat = cog.y0 - (row + 0.5) * cog.sy
            for col in range(c0, c1 + 1):
                if _dentro(cog.x0 + (col + 0.5) * cog.sx, lat, anelli):
                    n += 1
                    foresta += px(col, row)
        totale += n + len(bordo)
        risultati.append({"tipo": "poligono", "pixel": n, "pixel_foresta": foresta, "pixel_bordo": len(bordo),
                          "pixel_bordo_foresta": sum(px(*c) for c in bordo)})
    for lon, lat in punti:
        risultati.append({"tipo": "punto", "pixel": 1, "pixel_foresta": px(*cella(lon, lat))})
    if totale > MAX_PIXEL:
        raise GfcNonValido(f"oltre {MAX_PIXEL} pixel in tutto")
    return {"formato": FORMATO, "geolocalizzazione": trovato(e), "fonte": {"url": url, "etag": cog.etag, "citazione": CITAZIONE, "senza_dato": cog.senza_dato},
            "appezzamenti": risultati,
            "pixel": sum(r["pixel"] for r in risultati), "pixel_foresta": sum(r["pixel_foresta"] for r in risultati),
            "pixel_bordo": sum(r.get("pixel_bordo", 0) for r in risultati),
            "pixel_bordo_foresta": sum(r.get("pixel_bordo_foresta", 0) for r in risultati),
            "tessere": dict(sorted(cog.impronte.items()))}


def esegui(argv, prendi=None, out=None, err=None):
    """python -m originwitness.bilancio.gfc --file geolocalizzazione.geojson → esito JSON. Uscita 0: fatto; 2: file o lettura non
    validi (con il motivo)."""
    import sys
    out, err = out or sys.stdout, err or sys.stderr
    p = cli.Parser(prog="python -m originwitness.bilancio.gfc")
    p.add_argument("--file", required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        r = copertura(cli.leggi("--file", a.file, MAX_FILE), prendi)      # MAX_FILE: il limite del sistema EUDR
    except (OSError, ValueError) as e:                 # GfcNonValido e ArgomentoNonValido sono ValueError
        print(f"errore: {cli.motivo(e)}", file=err)
        return 2
    except Exception as e:                              # rete, TLS, HTTP: lettura non riuscita
        print(f"errore: lettura del COG non riuscita ({type(e).__name__})", file=err)
        return 2
    print(json.dumps(r, sort_keys=True), file=out)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(esegui(sys.argv[1:]))
