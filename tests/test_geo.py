"""Test di originwitness/bilancio/geo.py. Aree attese: GeographicLib 2.1 (MIT), Geodesic.WGS84.Polygon sugli stessi lati di
RFC 7946 §3.1.1 (rettilinei in lon/lat, passati come 400 punti per lato), misurate il 29/11/2026; il codice sotto test
non la usa."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import json, os, random, subprocess, sys, unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from originwitness.bilancio import geo as G  # noqa: E402

# quadrati di 0,01° × 0,01° a 10°E: area geodetica WGS 84 (GeographicLib 2.1)
QUADRATI = {0: 123.090720, 22.7: 113.778577, 45: 87.616345, 60: 62.158724}
FORME = {   # forme irregolari: lati non allineati agli assi
    "triangolo": ([(10.0, 45.0), (10.02, 45.003), (10.005, 45.017), (10.0, 45.0)], 142.372474),
    "trapezio": ([(-49.0, -22.7), (-48.98, -22.705), (-48.985, -22.69), (-48.999, -22.688), (-49.0, -22.7)], 253.173285),
    "allungato_nord": ([(30.0, 59.9), (30.003, 59.9), (30.004, 60.05), (30.0005, 60.049), (30.0, 59.9)], 302.037430)}


def quadrato(lat, lato=0.01, lon=10.0):
    f = lambda x: round(x, 6)
    return [[f(lon), f(lat)], [f(lon + lato), f(lat)], [f(lon + lato), f(lat + lato)], [f(lon), f(lat + lato)],
            [f(lon), f(lat)]]


def poligono(anello, props=None):
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": props or {}, "geometry": {"type": "Polygon", "coordinates": [anello]}}]})


def punto(lon="10.123456", lat="45.123456", props=None):
    p = json.dumps(props or {})
    return '{"type":"FeatureCollection","features":[{"type":"Feature","properties":%s,' \
           '"geometry":{"type":"Point","coordinates":[%s,%s]}}]}' % (p, lon, lat)


def controlla(testo, **k):
    """G.controlla; un Feature o una geometria da soli vanno prima in una raccolta, che è ciò che il sistema vuole."""
    try:
        o = json.loads(testo)
    except (ValueError, RecursionError):
        o = None
    if isinstance(o, dict) and ("coordinates" in o or "geometries" in o) and "features" not in o:
        testo, o = '{"type":"Feature","properties":null,"geometry":%s}' % testo, {"type": "Feature"}
    if isinstance(o, dict) and o.get("type") == "Feature":
        testo = '{"type":"FeatureCollection","features":[%s]}' % testo
    return G.controlla(testo, **k)


class TestArea(unittest.TestCase):
    def test_area_contro_geographiclib(self):
        for lat, atteso in QUADRATI.items():
            a = G.area_ettari([tuple(p) for p in quadrato(lat)])
            self.assertLess(abs(a - atteso) / atteso, 1e-7, (lat, a, atteso))
        for nome, (anello, atteso) in FORME.items():
            a = G.area_ettari(anello)
            self.assertLess(abs(a - atteso) / atteso, 1e-7, (nome, a, atteso))

    def test_costanti_wgs84_dalla_definizione(self):
        # WGS 84 (NGA.STND.0036): a = 6378137 m, f = 1/298.257223563; e² = f(2 - f)
        f = 1 / 298.257223563
        self.assertEqual(G.A_WGS84, 6378137.0)
        self.assertAlmostEqual(G.E2_WGS84, f * (2 - f), places=14)

    def test_area_nel_rapporto(self):
        r = controlla(poligono(quadrato(45)))
        self.assertEqual((r["esito"], r["poligoni"]), ("conforme", 1))
        self.assertAlmostEqual(r["ettari_calcolati"], 87.6163, places=2)


class TestLegge(unittest.TestCase):
    def test_punto_oltre_4_ettari_chiede_un_poligono(self):
        self.assertEqual(controlla(punto(props={"Area": 4.5}))["esito"], "non conforme")
        self.assertEqual(controlla(punto(props={"Area": 4}))["esito"], "conforme")
        self.assertEqual(controlla(punto())["esito"], "conforme")            # senza Area: 4 ettari (TRACES)

    def test_avvisi_area(self):
        def avvisi(testo, **k):
            r = controlla(testo, **k)
            self.assertEqual(r["esito"], "conforme", r)
            return r["avvisi_area"]
        q = quadrato(45)                                     # 87,616345 ha
        for area, quanti in ((None, 0), (87.6, 0), (80, 0), (96, 0), (3.9, 1), (78, 1), (97, 1)):
            with self.subTest(area=area):
                self.assertEqual(len(avvisi(poligono(q, None if area is None else {"Area": area}))), quanti)
        self.assertIn("punto senza Area", avvisi(punto())[0])
        self.assertEqual(avvisi(punto(props={"Area": 3})), [])
        self.assertEqual(avvisi(punto(), bovini=True), [])
        # l'Area e' dell'elemento intero: due poligoni insieme, e con un punto accanto non si confronta
        due = {"type": "Feature", "properties": {"Area": 175.2}, "geometry": {"type": "MultiPolygon", "coordinates": [
            [q], [quadrato(45, lon=11.0)]]}}
        self.assertEqual(avvisi(json.dumps(due)), [])
        due["geometry"]["coordinates"].pop()
        self.assertEqual(len(avvisi(json.dumps(due))), 1)

    def test_bovini_niente_obbligo_di_poligono(self):
        self.assertEqual(controlla(punto(props={"Area": 50}), bovini=True)["esito"], "conforme")

    def test_decimali_sono_un_avviso(self):
        r = controlla(punto(lon="10.12345", lat="45.1"))
        self.assertEqual(r["esito"], "conforme")
        self.assertEqual(len(r["avvisi_decimali"]), 2)
        self.assertEqual(controlla(punto())["avvisi_decimali"], [])
        self.assertEqual(len(controlla(punto(lon="1.0123456e1"))["avvisi_decimali"]), 1)   # esponente: non leggibile

    def test_proprieta_non_previste_segnalate_non_rifiutate(self):
        r = controlla(punto(props={"Colore": "rosso", "ProductionPlace": "X"}))
        self.assertEqual(r["esito"], "conforme")
        self.assertEqual(len(r["proprieta_ignorate"]), 1)


class TestRifiuti(unittest.TestCase):
    def rif(self, testo, *parole):
        r = controlla(testo)
        self.assertEqual(r["esito"], "rifiutato", testo[:120])
        for w in parole:
            self.assertIn(w, r["motivo"])

    def test_geometrie_non_ammesse(self):
        self.rif('{"type":"LineString","coordinates":[[10.000001,45.000001],[10.000002,45.000002]]}',
                 "LineString non descrive")
        self.rif('{"type":"MultiLineString","coordinates":[]}', "MultiLineString non descrive")
        self.rif('{"type":"Triangle","coordinates":[]}', "sconosciuto")
        buco = quadrato(45)
        self.rif(json.dumps({"type": "Polygon", "coordinates": [buco, quadrato(45.002, 0.001)]}), "buchi")
        farfalla = [[10.0, 45.0], [10.01, 45.01], [10.01, 45.0], [10.0, 45.01], [10.0, 45.0]]
        self.rif(json.dumps({"type": "Polygon", "coordinates": [farfalla]}), "incrociano")
        self.rif(json.dumps({"type": "Polygon", "coordinates": [quadrato(45)[:-1]]}), "non chiuso")
        self.rif(json.dumps({"type": "Polygon", "coordinates": [[[10.0, 45.0], [10.1, 45.0], [10.0, 45.0]]]}), "quattro")
        self.rif(json.dumps({"type": "Polygon", "coordinates": [[[10.0, 45.0], [10.1, 45.0], [10.2, 45.0], [10.0, 45.0]]]}),
                 "retta")

    def test_coordinate(self):
        self.rif(punto(lon="190.000000"), "WGS 84")
        self.rif(punto(lat="-91.000000"), "WGS 84")
        self.rif('{"type":"Point","coordinates":[[10.123456,45.123456]]}', "posizione")    # come l'esempio TRACES
        self.rif('{"type":"Point","coordinates":["10.123456","45.123456"]}', "posizione")
        self.rif('{"type":"Point","coordinates":[10.123456]}', "posizione")

    def test_json_stretto(self):
        self.rif('{"type":"Point","type":"Polygon","coordinates":[1,2]}', "doppia")
        self.rif('{"type":"Point","coordinates":[NaN,45.0]}', "NaN")
        self.rif("\ufeff" + punto(), "BOM")
        self.rif(punto().encode("utf-16"), "UTF-8")
        self.rif("[" * 100000, "JSON")
        G.leggi("[" * 64 + "]" * 64)                      # il tetto è 64 livelli su ogni Python
        with self.assertRaises(G.Rifiuto):
            G.leggi("[" * 65 + "]" * 65)
        self.rif("", "JSON")

    def test_proprieta_di_tipo_sbagliato(self):
        self.rif(punto(props={"Area": -1}), "Area")
        self.rif(punto(props={"Area": 0}), "Area")
        self.rif(punto(props={"Area": 0.00009}), "Area")
        self.assertEqual(controlla(punto(props={"Area": 0.0001}))["esito"], "conforme")
        self.rif(punto(props={"Area": "4"}), "Area")
        self.rif(punto(props={"ProducerCountry": "ita"}), "ISO")
        self.rif(punto(props={"ProductionPlace": 3}), "stringa")

    def test_paese_deve_essere_un_codice_assegnato(self):
        # lo schema XSD della DDS V4 chiede solo [a-zA-Z]{2}; la DDS chiede il paese di produzione: un codice non
        # assegnato (XX, riservati UK ed EU) non è un paese
        for c in ("XX", "UK", "EU", "ZZ"):
            self.rif(punto(props={"ProducerCountry": c}), "non è un codice assegnato")
        for c in ("IT", "GB", "CF", "BR", "CI"):
            self.assertEqual(controlla(punto(props={"ProducerCountry": c}))["esito"], "conforme", c)

    def test_elenco_dei_paesi_legato_allo_stato_accettato(self):
        # quando la fonte iso3166_1 cambia e viene accettata, questo test fallisce finché aggiorna_paesi.py non gira
        qui = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        elenco = json.load(open(os.path.join(qui, "originwitness", "base", "paesi_iso3166.json"), encoding="utf-8"))
        stato = json.load(open(os.path.join(qui, "norme", "stato.json"), encoding="utf-8"))
        self.assertEqual(elenco["sha256_fonte"], stato["iso3166_1"]["sha256"])
        self.assertEqual(elenco["codici"], sorted(set(elenco["codici"])))
        self.assertEqual(len(elenco["codici"]), 249)                      # iso-codes v4.20.1, contati il 30/11/2026
        self.assertEqual(frozenset(elenco["codici"]), G.PAESI_ISO)

    def test_generativo_chiavi_nuove_a_ogni_livello(self):
        base = json.loads(poligono(quadrato(45)))
        livelli = [lambda o: o, lambda o: o["features"][0], lambda o: o["features"][0]["geometry"]]
        rnd = random.Random(20261129)
        n = 0
        for _ in range(300):
            for liv in livelli:
                o = json.loads(json.dumps(base))
                k = "".join(rnd.choice("abcdefghijklmnopqrstuvwxyzXYZ_") for _ in range(rnd.randint(1, 8)))
                if k in liv(o):
                    continue
                liv(o)[k] = rnd.choice([1, "x", None, [], {}])
                r = controlla(json.dumps(o))
                if k.lower() in G.MEMBRI_DEFINITI | G.PROPRIETA_ERRATE | {"crs"}:
                    self.assertEqual(r["esito"], "rifiutato", k)
                else:                                   # RFC 7946 §6.1: ammesso, ma mai in silenzio
                    self.assertEqual((r["esito"], len(r["membri_estranei"])), ("conforme", 1), k)
                n += 1
        self.assertGreater(n, 800)

    def test_membri_estranei_e_fuori_posto(self):
        """Un file scritto da GDAL o QGIS ha «name» e a volte «crs»: prima era rifiutato."""
        def con(k, v, liv=0):
            o = json.loads(poligono(quadrato(45)))
            (o, o["features"][0], o["features"][0]["geometry"])[liv][k] = v
            return controlla(json.dumps(o))
        crs = lambda n: {"type": "name", "properties": {"name": n}}  # noqa: E731
        self.assertEqual(con("name", "campi")["membri_estranei"][0][:9], "$: 'name'")
        self.assertEqual(con("crs", crs("urn:ogc:def:crs:OGC:1.3:CRS84"))["esito"], "conforme")
        self.assertIn("WGS 84", con("CRS", crs("urn:ogc:def:crs:EPSG::3857"))["motivo"])     # anche scritto maiuscolo
        for v in (crs("urn:ogc:def:crs:EPSG::3857"), crs(None), crs(["EPSG:4326"]), None, "EPSG:4326", {"properties": 1}):
            self.assertIn("WGS 84", con("crs", v)["motivo"], v)
        for liv, k in ((0, "coordinates"), (0, "geometry"), (0, "Features"), (1, "features"), (1, "Area"), (1, "coordinates"),
                       (1, "producercountry"), (2, "geometries"), (2, "properties"), (2, "ProductionPlace")):
            self.assertIn("non previsto", con(k, 1, liv)["motivo"], (liv, k))

    def test_la_radice_e_una_raccolta(self):
        """Sistema EUDR, versione 8.2.4 (dicembre 2026): «GeoJSON must be a FeatureCollection with a list of features».
        Prima un Feature o una geometria da soli erano «conforme», e la DDS «pronta»."""
        f = json.loads(poligono(quadrato(45)))["features"][0]
        for o in (f, f["geometry"], {"type": "Boh"}):
            self.assertIn("must be a FeatureCollection", G.controlla(json.dumps(o))["motivo"])

    def test_generativo_tipi_sbagliati(self):
        valori = [None, True, 0, -1.5, "x", [], {}, [[]], [1], [1, 2, 3, 4]]
        n = 0
        for v in valori:
            for campo in ("type", "features", "geometry", "coordinates", "properties"):
                o = json.loads(poligono(quadrato(45)))
                bersaglio = o if campo in ("type", "features") else o["features"][0]
                if campo == "coordinates":
                    bersaglio = o["features"][0]["geometry"]
                if campo == "properties" and (v is None or v == {}):
                    continue                      # null e {} sono proprietà valide
                bersaglio[campo] = v
                self.assertEqual(controlla(json.dumps(o))["esito"], "rifiutato", (campo, v))
                n += 1
        self.assertGreater(n, 40)



class TestSabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026: il controllo degli incroci provava tutte le coppie di lati (un file di 100 000 vertici
    lo teneva occupato per più di un'ora); ora solo quelle con longitudini sovrapposte, con lo stesso esito."""

    @staticmethod
    def si_toccano(p, p2, q, q2):
        """Due segmenti chiusi hanno un punto in comune: forma parametrica in Fraction, scritta a parte dal codice
        sotto test (fino al 14/12 l'oracolo chiamava G._incrociano: un guasto lì dentro non si vedeva)."""
        def x(a, b):
            return a[0] * b[1] - a[1] * b[0]
        r, s, qp = (p2[0] - p[0], p2[1] - p[1]), (q2[0] - q[0], q2[1] - q[1]), (q[0] - p[0], q[1] - p[1])
        if x(r, s) != 0:
            return 0 <= x(qp, s) / x(r, s) <= 1 and 0 <= x(qp, r) / x(r, s) <= 1
        if x(qp, r) != 0:
            return False                  # paralleli su rette diverse
        rr = r[0] * r[0] + r[1] * r[1]    # stessa retta: gli intervalli lungo r si sovrappongono?
        if rr == 0:                       # il primo segmento è un punto
            return p == q if s == (0, 0) else TestSabotaggio.si_toccano(q, q2, p, p2)
        t0 = (qp[0] * r[0] + qp[1] * r[1]) / rr
        t1 = t0 + (s[0] * r[0] + s[1] * r[1]) / rr
        return max(min(t0, t1), 0) <= min(max(t0, t1), 1)

    @classmethod
    def tutte_le_coppie(cls, pos):
        lati = list(zip(pos, pos[1:]))
        for i in range(len(lati)):
            for j in range(i + 1, len(lati)):
                if j == i + 1 or (i == 0 and j == len(lati) - 1):
                    continue
                if cls.si_toccano(*lati[i], *lati[j]):
                    return True
        return False

    def test_stesso_esito_di_tutte_le_coppie(self):
        rnd = random.Random(20261202)
        visti = {True: 0, False: 0}
        for _ in range(600):
            n = rnd.randint(3, 9)
            if rnd.random() < 0.5:        # punti a caso su una griglia: molti incroci, lati allineati e sovrapposti
                pos = [(10 + rnd.randint(0, 6) / 1000, 45 + rnd.randint(0, 6) / 1000) for _ in range(n)]
            else:                         # a stella intorno a un centro: quasi sempre semplice
                ang = sorted(rnd.uniform(0, 6.283) for _ in range(n))
                pos = [(10 + 0.01 * rnd.uniform(0.3, 1) * __import__("math").cos(a),
                        45 + 0.01 * rnd.uniform(0.3, 1) * __import__("math").sin(a)) for a in ang]
            pos.append(pos[0])
            anello = [[f"{x:.6f}", f"{y:.6f}"] for x, y in pos]
            testo = '{"type":"Polygon","coordinates":[[' + ",".join(f"[{x},{y}]" for x, y in anello) + "]]}"
            e = controlla(testo)
            atteso = self.tutte_le_coppie([(Fraction(x), Fraction(y)) for x, y in anello])
            incrocia = e["esito"] == "rifiutato" and "incrociano" in e["motivo"]
            if e["esito"] == "rifiutato" and not incrocia:
                continue                  # retta, posizioni doppie e simili: un altro rifiuto
            self.assertEqual(incrocia, atteso, testo)
            visti[atteso] += 1
        self.assertGreater(min(visti.values()), 50, visti)                              # il banco ha visto entrambi i casi

    def test_molti_vertici_in_poco_tempo_e_tetto(self):
        import math, time
        n = 20000
        pts = [[f"{10 + 0.01 * math.cos(2 * math.pi * i / n):.9f}", f"{45 + 0.01 * math.sin(2 * math.pi * i / n):.9f}"]
               for i in range(n)]
        pts.append(pts[0])
        testo = '{"type":"Polygon","coordinates":[[' + ",".join(f"[{x},{y}]" for x, y in pts) + "]]}"
        t = time.time()
        self.assertEqual(controlla(testo)["esito"], "conforme")
        self.assertLess(time.time() - t, 60)                                            # tutte le coppie sarebbero 2·10^8: la scansione ne prova poche
        vecchio = G.MAX_CONFRONTI
        G.MAX_CONFRONTI = 100
        try:              # un pettine di lati verticali con la stessa longitudine: tutte le coppie si sovrappongono
            e = controlla(testo)
            self.assertEqual((e["esito"], "troppo intricato" in e["motivo"]), ("rifiutato", True))
        finally:
            G.MAX_CONFRONTI = vecchio


class TestTetti(unittest.TestCase):
    """Il costo dipende da quanti dati ci sono, non dai loro valori, e la somma sul file ha un tetto (29/12/2026: l'area
    divideva ogni lato in tratti da 0,0005°, e 551 byte costavano 7 s; il tetto alle coppie valeva per poligono)."""

    def test_area_di_lati_lunghi(self):
        import math, time
        n = 20000                                                 # una serpentina fra i poli, senza incroci
        p = [[f"{-170 + i * 340 / n:.6f}", "-88.000001" if i % 2 == 0 else "88.000001"] for i in range(n)]
        p += [["171.000001", "89.000001"], ["-171.000001", "89.000001"], p[0]]
        t = time.time()
        r = controlla('{"type":"Polygon","coordinates":[[' + ",".join(f"[{x},{y}]" for x, y in p) + "]]}")
        self.assertEqual(r["esito"], "conforme")
        self.assertLess(time.time() - t, 60)                      # a tratti: 7 miliardi di passi, circa due ore
        # e il valore è giusto anche lì: tutto l'ellissoide, e un lato lungo contro la somma dei suoi pezzi
        terra = G.area_ettari([(-180, -90), (180, -90), (180, 90), (-180, 90), (-180, -90)]) / 100
        self.assertAlmostEqual(terra, 510_065_621.724, places=2)               # superficie di WGS 84, km²
        lungo, corto = [(0, -60), (100, -10), (30, 80), (0, -60)], []
        for (a, b), (c, d) in zip(lungo, lungo[1:]):
            corto += [(a + (c - a) * k / 5000, b + (d - b) * k / 5000) for k in range(5000)]
        self.assertTrue(math.isclose(G.area_ettari(lungo), G.area_ettari(corto + corto[:1]), rel_tol=1e-10))

    def test_bordi_esatti(self):
        for lon in ("-180.000000", "180.000000"):
            for lat in ("-90.000000", "90.000000"):
                self.assertNotEqual(G.controlla(punto(lon, lat))["esito"], "rifiutato", (lon, lat))
        for lon, lat in (("-180.000001", "0.000000"), ("180.0000000000000001", "0.000000"), ("0.000000", "-90.0000000000000001"),
                         ("0.000000", "90.000001")):
            self.assertEqual(G.controlla(punto(lon, lat))["esito"], "rifiutato", (lon, lat))
        self.assertEqual(G.Numero("1" * G.MAX_CARATTERI).esatto(), int("1" * G.MAX_CARATTERI))
        with self.assertRaises(G.Rifiuto):
            G.Numero("1" * (G.MAX_CARATTERI + 1)).esatto()

    def test_coppie_sommate_sul_file(self):
        from unittest import mock

        def pettine(y0, n=40):                                    # tutti i lati hanno le stesse longitudini
            p = [[f"{10 + i % 2}.000001", f"{y0 + i * 1e-5 + 1e-6:.6f}"] for i in range(n)]
            p += [["12.000001", f"{y0 + 0.001001:.6f}"], ["12.000001", f"{y0 - 0.000999:.6f}"], p[0]]
            return '{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":[[%s]]}}' % ",".join(f"[{x},{y}]" for x, y in p)

        def file(k):
            return '{"type":"FeatureCollection","features":[%s]}' % ",".join(pettine(i) for i in range(k))
        with mock.patch.object(G, "MAX_CONFRONTI_FILE", 2000):
            self.assertEqual(G.controlla(file(2))["esito"], "conforme")          # ognuno circa 860 coppie
            r = G.controlla(file(3))
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("dividere il file", r["motivo"])
        conto = [0]                                                             # il tetto esatto passa, uno di meno no
        G.controlla(file(2), confronti=conto)
        for tetto, esito in ((conto[0], "conforme"), (conto[0] - 1, "rifiutato")):
            with mock.patch.object(G, "MAX_CONFRONTI_FILE", tetto):
                self.assertEqual(G.controlla(file(2))["esito"], esito)
        self.assertEqual(G.controlla(file(3))["esito"], "conforme")

    def test_file_grande_e_vero_passa(self):
        """Mille appezzamenti frastagliati di 100 vertici, in 2 MB: lontani dal tetto anche portati a 25 MB."""
        import math, random
        r, voci = random.Random(1), []
        for k in range(1000):
            q, p = 0.0, []
            for i in range(100):
                q = 0.9 * q + r.gauss(0, 0.02)
                a = 2 * math.pi * i / 100
                p.append(f"[{-60 + k % 30 + 0.004 * (1 + q) * math.cos(a):.6f},{-10 + k // 30 * 0.3 + 0.004 * (1 + q) * math.sin(a):.6f}]")
            voci.append('{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":[[%s]]}}' % ",".join(p + p[:1]))
        testo = '{"type":"FeatureCollection","features":[%s]}' % ",".join(voci)
        from unittest import mock
        with mock.patch.object(G, "MAX_CONFRONTI_FILE", G.MAX_CONFRONTI_FILE * len(testo) // (25 * 1024 * 1024)):
            e = G.controlla(testo)
        self.assertEqual((e["esito"], e["poligoni"]), ("conforme", 1000))


class TestErroriComuni(unittest.TestCase):
    """«Common GeoJSON file errors» 6, 7 e 9 della GeoJSON File Description (17/08/2026, riletta il 14/12/2026): il
    sistema tronca a 6 decimali prima di salvare. Prima del 14/12 tutti e tre davano «conforme»."""
    def esito(self, anello, props=None):
        return controlla(json.dumps({"type": "Feature", "properties": props or {},
                                       "geometry": {"type": "Polygon", "coordinates": [anello]}}))

    def rif(self, anello, parola, props=None):
        r = self.esito(anello, props)
        self.assertEqual(r["esito"], "rifiutato", anello)
        self.assertIn(parola, r["motivo"])

    def test_n7_esempio_ufficiale_doppio_dopo_il_troncamento(self):
        a = [[144.2567071234, -5.8227391234], [144.2567074567, -5.8227394567], [144.266, -5.82], [144.26, -5.81],
             [144.2567071234, -5.8227391234]]
        self.rif(a, "n. 7")
        self.rif(a, "troncamento")        # uguali nei due modi: il motivo nomina il troncamento, che è ciò che dice la nota
        self.assertEqual(self.esito([a[0]] + a[2:])["esito"], "conforme")      # tolto il doppio: passa
        # uguali solo se si tronca (…0 e …0; arrotondati …0 e …1)
        self.rif([[10.0, 45.0], [10.0010004, 45.001], [10.0010006, 45.001], [10.0, 45.002], [10.0, 45.0]],
                 "posizioni 1 e 2 uguali dopo il troncamento")

    def test_n7_doppio_non_consecutivo_e_scritto_uguale(self):
        q = quadrato(45)
        self.rif(q[:2] + [q[2], q[1]] + q[3:], "n. 7")

    def test_n6_retta_nell_originale_e_dopo_il_troncamento(self):
        self.rif([[10.0, 45.0], [10.001, 45.001], [10.002, 45.002], [10.0, 45.0]], "n. 6")
        # quattro punti su una retta: i lati 0 e 2 si sovrappongono, ma il motivo è la retta
        self.rif([[10.0, 45.0], [10.003, 45.003], [10.001, 45.001], [10.002, 45.002], [10.0, 45.0]], "n. 6")
        # non su una retta come scritto, su una retta dopo il troncamento (il terzo punto scende di 4e-7)
        r = self.esito([[10.0, 45.0], [10.001, 45.001], [10.0020004, 45.002], [10.0, 45.0]])
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("troncamento", r["motivo"])
        self.assertEqual(self.esito([[10.0, 45.0], [10.001, 45.001], [10.002, 45.0021], [10.0, 45.0]])["esito"],
                         "conforme")
        # su una retta come scritto (esatto), non più dopo il troncamento: rifiutato lo stesso (n. 6 parla delle coordinate)
        r = controlla('{"type":"Polygon","coordinates":[[[10.0,45.0],[10.0010005,45.0020010],[10.002001,45.004002],'
                        '[10.0,45.0]]]}')
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("n. 6", r["motivo"])
        self.assertNotIn("troncamento", r["motivo"])

    def test_vertice_sul_lato_esatto(self):
        # (10.005, 45.004) sta sul lato da (10.006, 45.002) a (10.004, 45.006): in float il vecchio controllo non lo vedeva
        a = [["10.004000", "45.006000"], ["10.003000", "45.006000"], ["10.005000", "45.004000"],
             ["10.006000", "45.002000"], ["10.004000", "45.006000"]]
        r = controlla('{"type":"Polygon","coordinates":[[' + ",".join(f"[{x},{y}]" for x, y in a) + "]]}")
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("incrociano", r["motivo"])

    def test_incrocio_solo_come_scritto(self):
        # trovato con una ricerca casuale (seme 1): i lati 1 e 3 si incrociano come scritti, non dopo il troncamento.
        # Il file non è un poligono semplice (errore comune n. 1, RFC 7946): rifiutato
        t = ('{"type":"Polygon","coordinates":[[[10.0000187,45.0000116],[10.0000163,45.0000140],[10.0000140,45.0000141],'
             '[10.0000129,45.0000147],[10.0000187,45.0000116]]]}')
        r = controlla(t)
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("incrociano (1 e 3)", r["motivo"])
        self.assertNotIn("troncamento", r["motivo"])

    def test_incrocio_che_nasce_dal_troncamento(self):
        # un vertice a 4e-7 dal lato opposto: semplice come scritto, tocca il lato dopo il troncamento
        a = [[10.0, 45.0], [10.004, 45.0], [10.004, 45.004], [10.002, 45.0000004], [10.0, 45.004], [10.0, 45.0]]
        r = self.esito(a)
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("dopo il troncamento", r["motivo"])

    def test_troncamento_esatto_a_16_decimali(self):
        n = G.Numero("10.1234569999999999")                    # float o arrotondamento darebbero 10.123457
        self.assertEqual(G._micro(n), 10123456)
        self.assertEqual(G._micro(G.Numero("-5.8227394567")), -5822739)          # verso lo zero, come l'esempio
        self.assertEqual(G._micro(G.Numero("1.5e-3")), 1500)
        x = "10." + "0" * 30 + "1"                                              # 31 decimali: oltre il tetto
        r = controlla('{"type":"Polygon","coordinates":[[[' + x + ',45.0],[10.1,45.0],[10.1,45.1],[' + x + ',45.0]]]}')
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("decimali", r["motivo"])

    @staticmethod
    def con(x, altitudine=""):
        return controlla('{"type":"Polygon","coordinates":[[[' + x + ',45.0' + altitudine + '],[10.1,45.0],[10.1,45.1],['
                           + x + ',45.0]]]}')

    def test_senza_libmpdec_gli_stessi_esiti(self):
        # CI del 30/12/2026: il Python 3.15 dei runner Linux aveva solo la Decimal scritta in Python, che legge ogni
        # esponente. 160 numeri scritti, due letture ciascuno; su un Python a 32 bit «com'è» è la libreria in C con
        # la soglia a 425000000
        codice = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                  "if sys.argv[2] == 'senza': sys.modules['_decimal'] = None\n"
                  "import decimal; import %s as G\n"
                  "if sys.argv[2] == 'senza': assert '_pydecimal' in sys.modules\n"
                  "for m in ('0', '1', '-1.5', '99.' + '9' * 20):\n"
                  "    for s in ('e', 'E+', 'e-', 'e-000'):\n"
                  "        for n in (1, 2, 7, 8, 9, 10, 12, 17, 19, 25):\n"
                  "            for f in (G._cifre, lambda x: str(x.esatto())):\n"
                  "                try: r = f(G.Numero(m + s + '9' * n))\n"
                  "                except G.Rifiuto as e: r = str(e)\n"
                  "                print(m, s, n, r)\n") % G.__name__
        radice = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        esiti = [subprocess.run([sys.executable, "-c", codice, radice, come], capture_output=True, text=True, timeout=60)
                 for come in ("com'è", "senza")]
        self.assertEqual([e.returncode for e in esiti], [0, 0], esiti[1].stderr[-400:])
        self.assertEqual(esiti[0].stdout.count("\n"), 320)
        self.assertEqual(esiti[0].stdout, esiti[1].stdout)

    def test_esponente_fino_a_otto_cifre(self):
        # il confine, dai due lati, con gli zeri davanti che non contano: sotto passa, sopra è un rifiuto col motivo
        for x, atteso in (("0e" + "9" * 8, (1, 0, 0)), ("0E+" + "0" * 40 + "9" * 8, (1, 0, 0)), ("15e-00000007", (1, 15, -7)),
                          ("0.000000015e+00000008", (1, 15, -1)), ("-1.5e1", (-1, 15, 0))):
            self.assertEqual(G._cifre(G.Numero(x)), atteso, x)
            self.assertEqual(G.Numero(x).esatto(), __import__("decimal").Decimal(x), x)
        self.assertEqual(G.Numero("1e-" + "9" * 8).esatto().as_tuple().exponent, -99999999)
        for x in ("0e" + "9" * 9, "0e1" + "0" * 8, "0E+0001" + "0" * 8, "1e-1" + "0" * 8, "1.5E-" + "9" * 9, "0e425000001"):
            for f in (G._cifre, lambda n: n.esatto()):
                with self.assertRaisesRegex(G.Rifiuto, "esponente fuori misura", msg=x):
                    f(G.Numero(x))

    def test_cifre_non_ascii_non_sono_numeri(self):
        # float() e Decimal() le leggono; il lettore JSON scritto in Python le passava fino a Python 3.11 (PyPy 3.10,
        # 30/12/2026): lo stesso file era «conforme» lì e «non è JSON» con il modulo in C
        for x in ("1\uff16", "1.\uff15", "1e\uff15", "\u0661", "1_0", " 1", "1 ", "+1", "01", "1.", ".5", "0x10", "1e", "inf", "nan", ""):
            with self.assertRaisesRegex(G.Rifiuto, "non è JSON", msg=ascii(x)):
                G.Numero(x)
        for x in ("0", "-0", "10", "-1.50", "1e5", "1E+5", "0.1e-05", "0e0"):
            self.assertEqual(G.Numero(x).testo, x)
        codice = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                  "if sys.argv[2] == 'senza': sys.modules['_json'] = None\n"
                  "import json.scanner; import %s as G\n"
                  "if sys.argv[2] == 'senza': assert json.scanner.c_make_scanner is None\n"
                  "for x in ('10.12345\\uff16', '1\\uff10.123456', '10.123456e\\uff10', '10.123456'):\n"
                  "    r = G.controlla('{\"type\":\"FeatureCollection\",\"features\":[{\"type\":\"Feature\",\"properties\":"
                  "{\"ProducerCountry\":\"IT\"},\"geometry\":{\"type\":\"Point\",\"coordinates\":[' + x + ',45.123456]}}]}')\n"
                  "    print(ascii(x), r['esito'], r.get('motivo'))\n") % G.__name__
        radice = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        esiti = [subprocess.run([sys.executable, "-c", codice, radice, come], capture_output=True, text=True, timeout=60)
                 for come in ("com'è", "senza")]
        self.assertEqual([e.returncode for e in esiti], [0, 0], esiti[1].stderr[-400:])
        self.assertEqual(esiti[0].stdout.split("\n")[:3], ["'10.12345\\uff16' rifiutato non è JSON: JSONDecodeError",
                                                           "'1\\uff10.123456' rifiutato non è JSON: JSONDecodeError",
                                                           "'10.123456e\\uff10' rifiutato non è JSON: JSONDecodeError"])
        self.assertTrue(esiti[0].stdout.split("\n")[3].startswith("'10.123456' conforme"), esiti[0].stdout)
        self.assertEqual(esiti[0].stdout, esiti[1].stdout)

    def test_numeri_che_farebbero_interi_enormi(self):
        # revisione del 14/12/2026: 0e9999999 (9 caratteri) teneva il controllo 35 s, 0e99999999 oltre un minuto;
        # una mantissa di 5000 cifre e un esponente di 25 cifre uscivano come ValueError e decimal.InvalidOperation.
        # Prima _cifre da sola, senza fare potenze: se torna a lasciar passare questi numeri il test si ferma qui,
        # e non arriva a controlla(), che con essi chiederebbe 10**(10**12)
        self.assertEqual(G._cifre(G.Numero("0e99999999")), (1, 0, 0))                   # è zero, comunque scritto
        self.assertEqual(G._cifre(G.Numero("-0.0e+99999999")), (1, 0, 0))
        self.assertEqual(G._cifre(G.Numero("-1800e-1")), (-1, 1800, -1))
        casi = (("1e-99999999", "30 decimali"), ("0e-99999999", "30 decimali"),
                ("0e999999999999", "esponente"), ("1e-999999999999", "esponente"), ("0e999999999", "esponente"),
                ("0e" + "9" * 25, "esponente"), ("1e-" + "9" * 25, "esponente"),
                ("0e" + "9" * 18, "esponente"), ("1e-" + "9" * 18, "esponente"), ("0E+1" + "0" * 17, "esponente"),
                ("10." + "1" * 5000, "64 caratteri"), ("0." + "0" * 5000, "64 caratteri"),
                ("0e" + "9" * 5000, "64 caratteri"), ("10.5e+" + "0" * 59, "64 caratteri"))
        for x, parola in casi:
            with self.assertRaises(G.Rifiuto, msg=x[:30]) as c:
                G._cifre(G.Numero(x))
            self.assertIn(parola, str(c.exception))
        self.assertEqual(G._cifre(G.Numero("10.5e+" + "0" * 58)), (1, 105, -1))         # 64 caratteri: passa
        self.assertEqual(self.con("0e99999999")["esito"], "conforme")
        self.assertEqual(self.con("-0.0e+99999999")["esito"], "conforme")
        for x, parola in casi:
            r = self.con(x)
            self.assertEqual(r["esito"], "rifiutato", x[:30])
            self.assertRegex(r["motivo"], r"^\$\.features\[0\]\.geometry(\[0\])?: coordinata")
            self.assertIn("più dei 30" if x.startswith(("10." + "1" * 9, "0." + "0" * 9)) else parola, r["motivo"])
            self.assertLess(len(r["motivo"]), 200)

    def test_tetto_dei_decimali_al_confine(self):
        # il limite di 16 del servizio di prova (28/12/2026) non è più pubblicato dal 30/12/2026: resta quello dei nostri conti
        for n in (16, 17, 30):
            self.assertEqual(self.con("10." + "1" * n)["esito"], "conforme")
            self.assertEqual(self.con("10" + "1" * n + f"e-{n}")["esito"], "conforme")  # gli stessi, con l'esponente
        self.assertIn("più dei 30", self.con("10." + "1" * 31)["motivo"])
        self.assertIn("30 decimali", self.con("10" + "1" * 31 + "e-31")["motivo"])
        # il residuo di un conto in virgola mobile vicino al meridiano zero ha 32 decimali: rifiutato, col rimedio
        r = self.con("-1.1102230246251565e-16")
        self.assertTrue(r["motivo"].endswith("riscriverla con 6"), r["motivo"])
        self.assertEqual(self.con("10.000000", ",12." + "3" * 40)["esito"], "conforme")  # l'altitudine non entra nei conti
        for n, atteso in ((17, "conforme"), (30, "conforme"), (31, "rifiutato")):                         # anche per i punti
            self.assertEqual(controlla('{"type":"Point","coordinates":[10.' + "1" * n + ',45.000000]}')["esito"], atteso)

    def test_n7_doppio_solo_arrotondando_e_avviso(self):
        # la pagina dice «truncate» nella nota e «rounding» nel n. 7: 10.000131 e 10.0001309 restano diversi se si
        # tronca (…131 e …130) e diventano uguali se si arrotonda. La regola del sistema è il troncamento (il
        # regolamento chiede solo «at least six decimal digits»): conforme, con l'avviso
        a = [[10.0, 45.0], [10.000131, 45.000987], [10.0001309, 45.000987], [10.0003, 45.002], [10.0, 45.0]]
        r = self.esito(a)
        self.assertEqual(r["esito"], "conforme")
        [avviso] = r["avvisi_arrotondamento"]
        self.assertIn("posizioni 1 e 2 uguali dopo l'arrotondamento", avviso)
        self.assertIn("n. 7", avviso)
        self.assertIn("avviso, non rifiuto", avviso)
        r = self.esito(a[:2] + a[3:])
        self.assertEqual((r["esito"], r["avvisi_arrotondamento"]), ("conforme", []))
        # uguali troncando (…1309 e …1301 → …130): rifiutato, e il motivo nomina il troncamento
        r = self.esito([[10.0, 45.0], [10.0001309, 45.000987], [10.0001301, 45.000987], [10.0003, 45.002], [10.0, 45.0]])
        self.assertIn("posizioni 1 e 2 uguali dopo il troncamento", r["motivo"])
        for testo, atteso in (("0.0000005", 1), ("-0.0000005", -1), ("0.00000049999", 0), ("-0.00000049999", 0),
                              ("10.1234565", 10123457), ("-10.1234565", -10123457), ("10.12345649", 10123456),
                              ("1.5e-6", 2), ("-0.0", 0), ("179.9999995", 180000000)):
            self.assertEqual(G._arrotondato(G.Numero(testo)), atteso, testo)

    def test_retta_e_incrocio_solo_arrotondando_e_avviso(self):
        r = controlla('{"type":"Polygon","coordinates":[[[179.9999974,89.99999749],[179.99999651,89.9999995000000],'
                        '[179.9999970000001,89.99999551],[179.9999974,89.99999749]]]}')
        self.assertEqual(r["esito"], "conforme")
        self.assertIn("retta dopo l'arrotondamento", r["avvisi_arrotondamento"][0])
        r = controlla('{"type":"Polygon","coordinates":[[[-0.00000250,0.00000849],[0.00000251,0.0000040],'
                        '[0.0000015,0.0000045000000],[-0.00000149,0.000005999],[-0.0000025,0.000005999],'
                        '[-0.00000250,0.00000849]]]}')
        self.assertEqual(r["esito"], "conforme")
        [avviso] = r["avvisi_arrotondamento"]
        self.assertIn("incrociano", avviso)
        self.assertIn("dopo l'arrotondamento", avviso)

    def test_avviso_di_arrotondamento_ordine_tetto_e_altre_eccezioni(self):
        from unittest import mock
        # triangolo: arrotondando due posizioni coincidono, e le due rimaste sono anche una retta: il motivo è il n. 7
        [avviso] = self.esito([[10.0, 45.0], [10.000131, 45.000987], [10.0001309, 45.000987], [10.0, 45.0]]
                              )["avvisi_arrotondamento"]
        self.assertIn("n. 7", avviso)
        self.assertNotIn("n. 6", avviso)
        # un lato che finisce a 9.9999996: scritto e troncato sta a ovest dei 40 lati a zig-zag (822 coppie con
        # longitudini sovrapposte), arrotondato li tocca in longitudine (861). Col tetto fra i due la sola lettura
        # arrotondata non si può controllare: avviso che la nomina, non rifiuto
        p = [[f"10.{0 if k % 2 == 0 else 900:06d}", f"45.{k * 3:06d}"] for k in range(40)]
        p += [["9.9999996", "45.000300"], ["9.990000", "44.999000"], p[0]]
        testo = '{"type":"Polygon","coordinates":[[' + ",".join(f"[{x},{y}]" for x, y in p) + "]]}"
        for tetto, intricato in ((861, False), (860, True), (822, True)):
            with mock.patch.object(G, "MAX_CONFRONTI", tetto):
                r = controlla(testo)
            self.assertEqual(r["esito"], "conforme", tetto)
            self.assertEqual(["troppo intricato per controllare gli incroci dopo l'arrotondamento" in x
                              for x in r["avvisi_arrotondamento"]], [True] * intricato, tetto)
        with mock.patch.object(G, "MAX_CONFRONTI", 821):
            r = controlla(testo)
        self.assertEqual(r["esito"], "rifiutato")
        self.assertIn("troppo intricato per controllare gli incroci (oltre 821", r["motivo"])
        # solo un Rifiuto diventa avviso: ogni altra eccezione della lettura arrotondata esce com'è
        tre = '{"type":"Polygon","coordinates":[[[10.0000004,45.0],[10.0100016,45.0],[10.01,45.01],[10.0000004,45.0]]]}'
        with mock.patch.object(G, "_retta", side_effect=[None, None, RuntimeError("x")]) as m:
            self.assertRaises(RuntimeError, controlla, tre)
            self.assertEqual(m.call_count, 3)

    def test_passate_degli_incroci(self):
        # fino a 6 decimali scritti le tre letture sono gli stessi interi: una passata sola, non tre
        from unittest import mock
        with mock.patch.object(G, "_incroci", wraps=G._incroci) as m:
            self.assertEqual(self.esito(quadrato(45))["esito"], "conforme")
            self.assertEqual(m.call_count, 1)
            self.assertEqual(self.esito([[10.0, 45.0], [10.01, 45.0], [10.01, 45.01], [10.0, 45.0]])["esito"], "conforme")
            self.assertEqual(m.call_count, 2)
            # 7 decimali: come scritto, troncato (…0 e …1), arrotondato (…1 e …2): tre passate
            self.assertEqual(self.esito([[10.0000004, 45.0], [10.0100016, 45.0], [10.01, 45.01], [10.0000004, 45.0]])
                             ["esito"], "conforme")
            self.assertEqual(m.call_count, 5)

    def test_n2_lati_sovrapposti_non_vicini(self):
        # errore comune n. 2: il lato 3 torna sopra il lato 0; poi ogni caso di _incrociano, nei quattro versi
        a = [[10.0, 45.0], [10.004, 45.0], [10.004, 45.001], [10.003, 45.0], [10.001, 45.0], [10.0, 45.001], [10.0, 45.0]]
        self.rif(a, "incrociano")
        for s1, s2, atteso in ((((0, 0), (4, 0)), ((1, 0), (3, 0)), True), (((1, 0), (3, 0)), ((0, 0), (4, 0)), True),
                               (((0, 0), (2, 0)), ((3, 0), (5, 0)), False), (((0, 0), (2, 0)), ((2, 0), (5, 0)), True),
                               (((0, 0), (4, 0)), ((2, 0), (2, 3)), True), (((0, 0), (4, 0)), ((2, -3), (2, 0)), True),
                               (((2, 0), (2, 3)), ((0, 0), (4, 0)), True), (((2, -3), (2, 0)), ((0, 0), (4, 0)), True),
                               (((0, 0), (4, 0)), ((5, 0), (5, 3)), False), (((0, 0), (4, 0)), ((2, 1), (2, 3)), False),
                               (((0, 0), (4, 4)), ((0, 4), (4, 0)), True), (((0, 0), (4, 0)), ((0, 1), (4, 1)), False),
                               (((0, 0), (0, 4)), ((0, 1), (0, 3)), True), (((0, 0), (0, 2)), ((0, 3), (0, 5)), False),
                               (((0, 0), (4, 0)), ((4, 0), (4, 3)), True), (((0, 0), (4, 0)), ((6, -1), (5, 1)), False)):
            for a_, b_ in ((s1, s2), (s2, s1), (s1[::-1], s2), (s1, s2[::-1])):
                self.assertEqual(G._incrociano(*a_, *b_), atteso, (a_, b_))
                self.assertEqual(TestSabotaggio.si_toccano(*[tuple(map(Fraction, q)) for q in a_ + b_]), atteso, (a_, b_))

    def test_n9_nomi_di_proprieta(self):
        q = quadrato(45)
        for k in ("productionplace", "PRODUCERCOUNTRY", "area", "Producername", "geometry", "Geometry"):
            self.rif(q, "n. 9", {k: "x"})
        r = self.esito(q, {"Note": "x", "ProductionPlace": "Lotto 1"})             # sconosciuta: ignorata, segnalata
        self.assertEqual(r["esito"], "conforme")
        self.assertTrue(any("Note" in x for x in r["proprieta_ignorate"]))


class TestRevisione20261229(unittest.TestCase):
    def test_anello_chiuso_per_valore(self):
        # la stessa posizione scritta con uno zero in più era «anello non chiuso»: un rifiuto falso
        t = poligono(quadrato(45)).replace("[10.0, 45]]]", "[10.000000, 45.0000000]]]")
        self.assertIn("10.000000, 45.0000000", t)
        self.assertEqual(G.controlla(t)["esito"], "conforme")
        aperto = poligono(quadrato(45)).replace("[10.0, 45]]]", "[10.0, 45.0000001]]]")
        self.assertIn("non chiuso", G.controlla(aperto)["motivo"])
        # uguali come float, diverse come scritte: resta aperto (il confronto è esatto, non in virgola mobile)
        quasi = poligono(quadrato(45)).replace("[10.0, 45]]]", "[10.0, 45.0000000000000001]]]")
        self.assertEqual(float("45.0000000000000001"), 45.0)
        self.assertIn("non chiuso", G.controlla(quasi)["motivo"])

    def test_antimeridiano_avvisato(self):
        a = [[179.9, -16.0], [-179.9, -16.0], [-179.9, -16.1], [179.9, -16.1], [179.9, -16.0]]
        r = G.controlla(poligono(a))
        self.assertEqual(r["esito"], "conforme")
        self.assertTrue(any("antimeridiano" in x for x in r["avvisi_area"]), r)
        self.assertEqual(G.controlla(poligono(quadrato(45)))["avvisi_area"], [])
        largo = [[0.0, 10.0], [180.0, 10.0], [180.0, 10.1], [0.0, 10.1], [0.0, 10.0]]       # 180° giusti: nessun avviso
        self.assertFalse(any("antimeridiano" in x for x in G.controlla(poligono(largo))["avvisi_area"]))

    def test_avvertenza_e_servizio_nei_motivi(self):
        r = G.controlla(poligono(quadrato(45)))
        self.assertEqual(r["avvertenza"], G.AVVERTENZA)
        self.assertIn("non dice", G.AVVERTENZA)
        self.assertIn("8.2.4.1", G.TRONCATE)

    def test_ordine_lon_lat_senza_paese(self):
        """Scambiate, le coordinate restano dentro WGS 84: senza un paese dichiarato l'esito deve dirlo."""
        giusto = [[-61.8, -2.0], [-61.798, -2.0], [-61.798, -1.998], [-61.8, -1.998], [-61.8, -2.0]]      # Brasile
        scambiato = [[y, x] for x, y in giusto]                                   # nell'Atlantico meridionale
        for a, avviso in ((giusto, False), (scambiato, True)):
            r = G.controlla(poligono(a))
            self.assertEqual(r["esito"], "conforme")
            self.assertEqual([x for x in r["avvisi_paese"] if "scambiat" in x] != [], avviso, r["avvisi_paese"])
            self.assertIn("nessun paese dichiarato", r["paese_non_controllato"][0])
        self.assertIn("BR", " ".join(G.controlla(poligono(scambiato))["avvisi_paese"]))
        # col paese dichiarato: il motivo dice che scambiandole tornerebbero al loro posto
        r = G.controlla(poligono(scambiato), paese="BR")
        self.assertIn("scambiat", r["avvisi_paese"][0])
        self.assertNotIn("scambiat", " ".join(G.controlla(poligono(quadrato(45)), paese="BR")["avvisi_paese"]))
        self.assertEqual(G.controlla(poligono(giusto), paese="BR")["paese_non_controllato"], [])
        # in mare in tutti e due i sensi; una longitudine che non può essere una latitudine; in mare a meno di 50 km da un
        # paese (scambiata: UA); in una zona senza codice ISO (scambiata: IT): nessuna ipotesi
        for lon, lat in (("-30.000001", "-40.000001"), ("-140.000001", "-40.000001"), ("51.600001", "25.600001"),
                         ("45.100001", "10.000001")):
            self.assertEqual(G.controlla(punto(lon, lat))["avvisi_paese"], [], (lon, lat))

    def test_posizioni_con_piu_di_tre_elementi(self):
        """RFC 7946 §3.1.1: oltre tre SHOULD NOT, chi legge MAY ignorarli; il sistema EUDR: «may be more»."""
        for coda, avvisi in (("", 0), (",12.5", 0), (",12.5,7", 1), (",1,2,3,4", 1)):
            r = G.controlla(punto("10.123456", "45.123456" + coda))
            self.assertEqual((r["esito"], len(r["avvisi_posizioni"])), ("conforme", avvisi), coda)
        for coda in (',1,"x"', ",1,null", ",1,[2]", ",1,true"):
            self.assertEqual(G.controlla(punto("10.123456", "45.123456" + coda))["esito"], "rifiutato", coda)
        a = [p + [1, 2] for p in quadrato(45)]
        self.assertEqual(G.controlla(poligono(a))["ettari_calcolati"], G.controlla(poligono(quadrato(45)))["ettari_calcolati"])

    def test_bbox(self):
        """RFC 7946 §5: il 29/12/2026 un bbox di un altro continente passava senza una parola."""
        q = quadrato(45)
        giusti = ([10, 45, 10.01, 45.01], [10, 45, 0, 10.01, 45.01, 900], [170, 45, 20, 46], [-180, -90, 180, 90], [170, 45, 10.01, 46], [10, 45, -170, 46])
        storti = ([10, 45, 10.009, 45.01], [10, 45.001, 10.01, 45.01], [10, 45, 10.01, 45.009], [10.001, 45, 10.01, 45.01],
                  [20, 45, 5, 46], [10, 45, 10, 45.01], [45, 10, 45.01, 10.01], [], [10, 45], [1, 2, 3, 4, 5], "x", None, [10, 45, "x", 46], {}, 7)

        def file(dove, b):
            g = {"type": "Polygon", "coordinates": [q]}
            if dove == "geometria nella raccolta":
                g = {"type": "GeometryCollection", "geometries": [dict(g, bbox=b), {"type": "Point", "coordinates": [50, 50]}]}
            f = {"type": "Feature", "properties": {}, "geometry": dict(g, bbox=b) if dove == "geometria" else g}
            o = {"type": "FeatureCollection", "features": [dict(f, bbox=b) if dove == "elemento" else f]}
            return json.dumps(dict(o, bbox=b) if dove == "file" else o)
        for dove in ("geometria", "elemento", "file", "geometria nella raccolta"):
            for b, avvisi in [(b, 0) for b in giusti] + [(b, 1) for b in storti]:
                r = G.controlla(file(dove, b))
                self.assertEqual((r["esito"], sum("bbox" in x for x in r["avvisi_posizioni"])), ("conforme", avvisi), (dove, b))

    def test_poligoni_doppi_avvisati(self):
        def file(*anelli):
            return json.dumps({"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [a]}} for a in anelli]})
        q = quadrato(45)
        ruotato = q[2:-1] + q[:3]
        for altro, doppio in ((q, True), (q[::-1], True), (ruotato, True), ([p + [5.0] for p in q], True),
                              (quadrato(45.02), False), (quadrato(45, lon=10.005), False)):
            r = G.controlla(file(q, altro))
            self.assertEqual(r["esito"], "conforme")
            self.assertEqual(any("uguale a" in x for x in r["avvisi_area"]), doppio, altro)
        r = G.controlla(file(q, quadrato(46), q, q))
        self.assertEqual(sum("uguale a $.features[0].geometry" in x for x in r["avvisi_area"]), 2)
        m = json.dumps({"type": "MultiPolygon", "coordinates": [[q], [q]]})
        self.assertIn("uguale a $.features[0].geometry[0]", " ".join(controlla(m)["avvisi_area"]))

    def test_ingresso_che_non_e_un_testo(self):
        for v in (None, 1, {}, [], bytearray(b"{}")):
            with self.assertRaisesRegex(ValueError, "testo o byte"):
                G.controlla(v)


class TestSoglieEsatte(unittest.TestCase):
    """29/12/2026: le soglie si confrontavano in virgola mobile, dove 4.0000000000000001 è 4 e 90.0000000000000001 è 90."""

    def test_valori_scritti_oltre_la_soglia(self):
        def con_area(a):
            return punto().replace('"properties":{}', '"properties":{"Area":%s}' % a)
        self.assertEqual(controlla(con_area("4.0000000000000001"))["esito"], "non conforme")   # «oltre 4 ettari»: art. 2(28)
        self.assertEqual(controlla(con_area("4.0"))["esito"], "conforme")
        for lon, lat in (("10.000000", "90.0000000000000001"), ("180.0000000000000001", "45.000000"),
                         ("-180.0000000000000001", "45.000000"), ("10.000000", "-90.0000000000000001")):
            r = controlla(punto(lon, lat))
            self.assertEqual((r["esito"], "fuori da WGS 84" in r.get("motivo", "")), ("rifiutato", True), (lon, lat))
        self.assertEqual(controlla(punto("180.000000", "90.000000"))["esito"], "conforme")
        r = controlla(con_area("0.00009999999999999999999"))
        self.assertEqual((r["esito"], "non minore di" in r.get("motivo", "")), ("rifiutato", True))
        self.assertEqual(controlla(con_area("0.0001"))["esito"], "conforme")

    def test_punto_in_notazione_esponenziale(self):
        # i poligoni lo rifiutavano già (_cifre); un punto con 32 decimali passava
        r = controlla(punto("1.23456789012345678e-15", "45.000000"))
        self.assertEqual((r["esito"], "30 decimali" in r["motivo"]), ("rifiutato", True))
        self.assertEqual(controlla(punto("1.0123456e1", "45.000000"))["esito"], "conforme")
        r = controlla('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{},"geometry":'
                      '{"type":"Point","coordinates":[10.000000,45.000000,1e400]}}]}')
        self.assertEqual((r["esito"], "doppia precisione" in r["motivo"]), ("rifiutato", True))


if __name__ == "__main__":
    unittest.main()
