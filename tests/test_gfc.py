"""Test di originwitness/bilancio/gfc.py su un COG sintetico (BigTIFF tassellato DEFLATE) costruito qui: nessuna rete."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import hashlib, io, json, os, struct, sys, tempfile, unittest, zlib

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.bilancio import gfc as G  # noqa: E402

X0, Y0, S = 10.0, 50.0, 0.001          # origine e passo del COG di prova
W, H, T = 64, 32, 16


def foresta(col, row):                  # la mappa nota: foresta a sinistra della colonna 40, tranne le righe 0-3
    return 1 if col < 40 and row >= 4 else 0


def cog(valore=foresta, etag='"a"', corta=False, nodata=None):
    across, down = W // T, H // T
    tiles = []
    for tr in range(down):
        for tc in range(across):
            px = bytes(valore(tc * T + c, tr * T + r) for r in range(T) for c in range(T))
            tiles.append(zlib.compress(px[:-1] if corta else px))
    tags = [(256, 4, 1, W), (257, 4, 1, H), (258, 3, 1, 8), (259, 3, 1, 8), (262, 3, 1, 1), (277, 3, 1, 1),
            (284, 3, 1, 1), (317, 3, 1, 1), (322, 3, 1, T), (323, 3, 1, T), (324, 16, len(tiles), None),
            (325, 4, len(tiles), None), (339, 3, 1, 1), (33550, 12, 3, None), (33922, 12, 6, None)]
    if nodata is not None:
        tags.append((42113, 2, len(nodata), nodata))
    ifd = 16
    dati = ifd + 8 + 20 * len(tags) + 8
    scala, tie = struct.pack("<3d", S, S, 0.0), struct.pack("<6d", 0, 0, 0, X0, Y0, 0)
    off_scala, off_tie = dati, dati + len(scala)
    off_off = off_tie + len(tie)
    off_cnt = off_off + 8 * len(tiles)
    inizio_tiles = off_cnt + 4 * len(tiles)
    offs, p = [], inizio_tiles
    for t in tiles:
        offs.append(p)
        p += len(t)
    if nodata is not None and len(nodata) > 8:         # in coda al file, dopo le tessere
        coda, off_nodata = nodata, p
    else:
        coda, off_nodata = b"", 0
    out = bytearray(b"II+\x00" + struct.pack("<HHQ", 8, 0, ifd))
    out += struct.pack("<Q", len(tags))
    for tag, typ, cnt, v in tags:
        if isinstance(v, bytes):
            val = struct.pack("<Q", off_nodata) if off_nodata else v.ljust(8, b"\0")
        elif v is not None:
            val = struct.pack("<" + {3: "H", 4: "I"}[typ], v).ljust(8, b"\0")
        else:
            val = struct.pack("<Q", {324: off_off, 325: off_cnt, 33550: off_scala, 33922: off_tie}[tag])
        out += struct.pack("<HHQ", tag, typ, cnt) + val
    out += struct.pack("<Q", 0)
    out += scala + tie + struct.pack(f"<{len(tiles)}Q", *offs) + struct.pack(f"<{len(tiles)}I", *map(len, tiles))
    for t in tiles:
        out += t
    corpo = bytes(out) + coda

    def prendi(a, b):
        return corpo[a:b + 1], etag
    return prendi, corpo, tiles


def geojson(*geometrie):
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": g} for g in geometrie]}).encode()


def quadrato(lon, lat, lato):
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + lato, lat], [lon + lato, lat - lato],
                                                [lon, lat - lato], [lon, lat]]]}


def atteso(lon, lat, lato):
    n = f = 0
    for row in range(H):
        y = Y0 - (row + 0.5) * S
        for col in range(W):
            x = X0 + (col + 0.5) * S
            if lon < x < lon + lato and lat - lato < y < lat:
                n += 1
                f += foresta(col, row)
    return n, f


class Copertura(unittest.TestCase):
    def test_conteggi_e_impronte(self):
        prendi, _, tiles = cog()
        # a cavallo della colonna 40 e di quattro tessere; il lato basso (49.9748) cade tra il bordo e il centro di una
        # riga: si contano i CENTRI dei pixel
        q = (10.030100, 49.995100, 0.020300)
        r = G.copertura(geojson(quadrato(*q), {"type": "Point", "coordinates": [10.000500, 49.990500]},
                                {"type": "Point", "coordinates": [10.050500, 49.990500]}), prendi,
                        url="https://jeodpp.jrc.ec.europa.eu/x.tif")
        n, f = atteso(*q)
        self.assertEqual([(a["pixel"], a["pixel_foresta"]) for a in r["appezzamenti"]], [(n, f), (1, 1), (1, 0)])
        self.assertTrue(0 < f < n)
        self.assertEqual((r["pixel"], r["pixel_foresta"]), (n + 2, f + 1))
        across = W // T
        for chiave, h in r["tessere"].items():                         # ogni impronta è quella dei byte letti
            tr, tc = map(int, chiave.split(","))
            self.assertEqual(h, hashlib.sha256(tiles[tr * across + tc]).hexdigest())
        self.assertEqual(r["fonte"]["etag"], '"a"')
        self.assertIn("doi:10.2905/JRC.3KATEH8", r["fonte"]["citazione"])

    def test_non_conforme_non_si_perde(self):
        """29/12/2026: per un punto di 500 ettari geo.py dice «non conforme» (serve il poligono) e la copertura lo contava
        come un pixel qualunque, senza dirlo."""
        prendi, _, _ = cog()

        def leggi(area):
            f = json.loads(geojson({"type": "Point", "coordinates": [10.000500, 49.990500]}))
            f["features"][0]["properties"] = {"Area": area}
            testo = json.dumps(f).encode()
            return G.copertura(testo, prendi), G.geo.controlla(testo)
        for area, esito in ((3, "conforme"), (500, "non conforme")):
            r, g = leggi(area)
            self.assertEqual((r["geolocalizzazione"]["esito"], r["pixel"]), (esito, 1))
            for k in g:
                if k.startswith("avvisi_") or k in ("serve_poligono", "paese_non_controllato"):
                    self.assertEqual(r["geolocalizzazione"][k], g[k], k)
        self.assertEqual(len(r["geolocalizzazione"]["serve_poligono"]), 1)

    def test_senza_dato_dichiarato(self):
        q = geojson(quadrato(10.005000, 49.995000, 0.010000))
        for nodata, atteso_ in ((None, None), (b"0\0", "0"), (b"255\0", "255"), (b"-999999\0", "-999999"), (b"-9999999\0", "-9999999"), (b"0." + b"1" * 19 + b"\0", "0." + "1" * 18), (b"-3.4028235e+38\0", "-3.4028235e+38")):
            self.assertEqual(G.copertura(q, cog(nodata=nodata)[0])["fonte"]["senza_dato"], atteso_)
        for nodata in (b"1\0", b"1", b" 1 \0"):
            with self.assertRaisesRegex(G.GfcNonValido, "senza dato"):
                G.copertura(q, cog(nodata=nodata)[0])

    def test_tutto_o_niente(self):
        for v, attesa in ((lambda c, r: 1, 1.0), (lambda c, r: 0, 0.0)):        # controllo positivo e negativo
            prendi, _, _ = cog(v)
            r = G.copertura(geojson(quadrato(10.005000, 49.995000, 0.010000)), prendi)
            self.assertEqual(r["pixel_foresta"] / r["pixel"], attesa)

    def test_rifiuti(self):
        prendi, corpo, tiles = cog()
        q = geojson(quadrato(10.005000, 49.995000, 0.010000))
        conta = [0]

        def etag_che_cambia(a, b):
            conta[0] += 1
            return corpo[a:b + 1], '"a"' if conta[0] < 3 else '"b"'
        casi = [(etag_che_cambia, "cambiato"), (lambda a, b: (corpo[a:b + 1], None), "ETag"),
                (lambda a, b: (corpo[a:b], '"a"'), "intervallo"),
                (lambda a, b: ((b"MM\x00*" + corpo[4:])[a:b + 1], '"a"'), "BigTIFF"),
                (cog(lambda c, r: 2)[0], "valore di pixel 2"), (cog(corta=True)[0], "pixel invece di"),
                (lambda a, b: (corpo[a:b + 1].replace(tiles[0], bytes(len(tiles[0]))), '"a"'), "DEFLATE")]
        for prendi_x, motivo in casi:
            with self.assertRaisesRegex(G.GfcNonValido, motivo, msg=motivo):
                G.copertura(q, prendi_x)
        with self.assertRaisesRegex(G.GfcNonValido, "fuori dalla mappa"):
            G.copertura(geojson({"type": "Point", "coordinates": [9.000000, 49.990000]}), prendi)
        with self.assertRaisesRegex(G.GfcNonValido, "rifiutata"):
            G.copertura(b'{"type": "Point", "coordinates": [1, 2], "x": 1}', prendi)
        for url in ("http://jeodpp.jrc.ec.europa.eu/x.tif", "https://altro.invalid/x.tif",
                    "https://jeodpp.jrc.ec.europa.eu:8443/x.tif"):
            with self.assertRaisesRegex(G.GfcNonValido, "solo https"):
                G.lettore_http(url)
        # 2/12/2026: dopo un rinvio contano host E schema della risposta, non solo l'url chiesto
        from unittest import mock

        class Risposta:
            def __init__(self, url, status=206, intervallo="bytes 0-2/9"):
                self.url, self.status, self.headers = url, status, {"ETag": '"e"', "Content-Range": intervallo}
            def geturl(self):
                return self.url
            def read(self, n):
                return b"x" * 4
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        ok = f"https://{G.HOST}/x.tif"
        for finale, buono in ((ok, True), (f"http://{G.HOST}/x.tif", False), ("https://altro.invalid/x.tif", False),
                              (None, False)):
            r = Risposta(finale or ok, status=206 if finale else 200)
            with mock.patch.object(G.urllib.request, "urlopen", lambda req, timeout: r):
                if buono:
                    self.assertEqual(G.lettore_http(ok)(0, 2), (b"xxxx", '"e"'))
                else:
                    # 29/12/2026: il JRC rinviava a una pagina di sospensione e il motivo era «… (HTTP 206)»
                    with self.assertRaisesRegex(G.GfcNonValido, "intervallo richiesto" if finale is None
                                                else "rinvia altrove.*non raggiungibile"):
                        G.lettore_http(ok)(0, 2)
        for intervallo, buono in (("bytes 0-2/9", True), ("bytes 0-1/2", True), ("bytes 0-2/*", True), ("bytes 1-3/9", False), ("bytes 1-2/9", False),
                                  ("bytes 0-3/9", False), ("bytes */9", False), ("", False), (None, False)):
            with mock.patch.object(G.urllib.request, "urlopen", lambda req, timeout: Risposta(ok, intervallo=intervallo)):
                if buono:
                    self.assertEqual(G.lettore_http(ok)(0, 2)[1], '"e"')
                else:
                    with self.assertRaisesRegex(G.GfcNonValido, "diverso da quello chiesto", msg=intervallo):
                        G.lettore_http(ok)(0, 2)
        chiesti = []
        with mock.patch.object(Risposta, "read", lambda self, n: chiesti.append(n) or b""), mock.patch.object(
                G.urllib.request, "urlopen", lambda req, timeout: Risposta(ok, intervallo="bytes 2-4/9")):
            G.lettore_http(ok)(2, 4)
        self.assertEqual(chiesti, [4])                               # tre byte e uno in più, per vedere una risposta troppo lunga
        vecchio = G.MAX_PIXEL
        G.MAX_PIXEL = 10
        try:
            with self.assertRaisesRegex(G.GfcNonValido, "rettangolo"):
                G.copertura(q, prendi)
        finally:
            G.MAX_PIXEL = vecchio
        vecchio = G.MAX_TESSERE
        G.MAX_TESSERE = 1
        try:
            with self.assertRaisesRegex(G.GfcNonValido, "tessere"):
                G.copertura(geojson(quadrato(10.010000, 49.995000, 0.020000)), prendi)
        finally:
            G.MAX_TESSERE = vecchio

    def test_riga_di_comando(self):
        prendi, _, _ = cog()
        d = tempfile.mkdtemp()
        try:
            f = os.path.join(d, "g.geojson")
            with open(f, "wb") as fh:
                fh.write(geojson(quadrato(10.005000, 49.995000, 0.010000)))
            out = io.StringIO()
            self.assertEqual(G.esegui(["--file", f], prendi, out, io.StringIO()), 0)
            self.assertEqual(json.loads(out.getvalue())["formato"], G.FORMATO)
            self.assertEqual(G.esegui(["--file", os.path.join(d, "manca")], prendi, io.StringIO(), io.StringIO()), 2)
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)



class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026: un appezzamento disegnato tra una fila di centri di pixel e l'altra contava zero
    pixel, e quindi zero foresta, anche in piena foresta."""

    def test_striscia_senza_centri(self):
        prendi, _, _ = cog()
        y, x1, x2 = Y0 - 10 * S, X0 + 5 * S, X0 + 25 * S                  # tra la riga 9 e la 10, colonne 5-24: foresta
        striscia = {"type": "Polygon", "coordinates": [[[x1, y - 0.2 * S], [x2, y - 0.2 * S], [x2, y + 0.2 * S],
                                                        [x1, y + 0.2 * S], [x1, y - 0.2 * S]]]}
        r = G.copertura(geojson(striscia, {"type": "Point", "coordinates": [X0 + 0.5 * S, Y0 - 10.5 * S]}), prendi)
        a = r["appezzamenti"][0]
        self.assertNotIn("pixel_bordo", r["appezzamenti"][1])                           # un punto non ha bordo
        self.assertEqual((a["pixel"], a["pixel_foresta"]), (0, 0))                      # nessun centro dentro
        self.assertEqual((a["pixel_bordo"], a["pixel_bordo_foresta"]), (42, 42))        # prima: niente, cioè «0 foresta»
        self.assertEqual((r["pixel_bordo"], r["pixel_bordo_foresta"]), (42, 42))
        # la stessa striscia fuori dalla foresta (colonne da 40 in su): pixel di bordo, nessuno di foresta
        fuori = {"type": "Polygon", "coordinates": [[[X0 + 45 * S, y - 0.2 * S], [X0 + 60 * S, y - 0.2 * S],
                                                     [X0 + 60 * S, y + 0.2 * S], [X0 + 45 * S, y + 0.2 * S],
                                                     [X0 + 45 * S, y - 0.2 * S]]]}
        b = G.copertura(geojson(fuori), prendi)["appezzamenti"][0]
        self.assertEqual((b["pixel"], b["pixel_bordo_foresta"], b["pixel_bordo"] > 0), (0, 0, True))

    def test_bordo_di_un_quadrato(self):
        prendi, _, _ = cog()
        lon, lat, lato = X0 + 8.3 * S, Y0 - 8.3 * S, 6 * S
        a = G.copertura(geojson(quadrato(lon, lat, lato)), prendi)["appezzamenti"][0]
        self.assertEqual((a["pixel"], a["pixel_foresta"]), atteso(lon, lat, lato))      # i centri: come prima
        # il bordo: i pixel che il perimetro tocca e che hanno il centro fuori (contati qui a parte)
        dentro = {(c, r) for r in range(H) for c in range(W)
                  if lon < X0 + (c + 0.5) * S < lon + lato and lat - lato < Y0 - (r + 0.5) * S < lat}
        toccati = {(c, r) for r in range(H) for c in range(W)
                   if X0 + c * S < lon + lato and X0 + (c + 1) * S > lon and Y0 - r * S > lat - lato and Y0 - (r + 1) * S < lat}
        bordo = toccati - dentro
        self.assertEqual((a["pixel_bordo"], a["pixel_bordo_foresta"]), (len(bordo), sum(foresta(c, r) for c, r in bordo)))

    def test_troppo_lavoro(self):
        prendi, _, _ = cog()
        vecchio = G.MAX_LAVORO
        G.MAX_LAVORO = 100
        try:
            with self.assertRaisesRegex(G.GfcNonValido, "troppi vertici"):
                G.copertura(geojson(quadrato(X0 + 8.3 * S, Y0 - 8.3 * S, 6 * S)), prendi)
        finally:
            G.MAX_LAVORO = vecchio
        y, x1, x2 = Y0 - 10 * S, X0 + 5 * S, X0 + 25 * S      # la striscia: 42 pixel nel rettangolo, 82 mezzi pixel di perimetro
        striscia = {"type": "Polygon", "coordinates": [[[x1, y - 0.2 * S], [x2, y - 0.2 * S], [x2, y + 0.2 * S],
                                                        [x1, y + 0.2 * S], [x1, y - 0.2 * S]]]}
        vecchio = G.MAX_PIXEL
        G.MAX_PIXEL = 50
        try:
            with self.assertRaisesRegex(G.GfcNonValido, "perimetri"):
                G.copertura(geojson(striscia), prendi)
        finally:
            G.MAX_PIXEL = vecchio
        # i tetti sono del file: due volte lo stesso poligono, ognuno sotto il tetto
        from unittest import mock
        q = quadrato(X0 + 8.3 * S, Y0 - 8.3 * S, 6 * S)
        for nome, tetto, geo, motivo in (("MAX_LAVORO", 300, q, "nel file"), ("MAX_PIXEL", 100, striscia, "nel file")):
            with mock.patch.object(G, nome, tetto):
                G.copertura(geojson(geo), prendi)
                with self.assertRaisesRegex(G.GfcNonValido, motivo):
                    G.copertura(geojson(geo, geo), prendi)


if __name__ == "__main__":
    unittest.main()
