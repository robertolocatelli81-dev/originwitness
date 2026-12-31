"""Test di originwitness/bilancio/sovrapposizioni.py. L'area comune attesa la calcola qui sotto un altro metodo, in frazioni
esatte: strisce verticali fra tutti i vertici e tutti gli incroci, e in ogni striscia chi sta dentro a tutti e due."""
# Dati di prova inventati: gli appezzamenti non sono di nessuno.
import json, math, os, random, sys, time, unittest
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from originwitness.bilancio import geo as G, sovrapposizioni as S  # noqa: E402

GIRO = S.GIRO


def raccolta(*anelli):
    """Un file con un appezzamento per anello, coordinate in milionesimi di grado (o testo già scritto)."""
    def n(v):
        return v if isinstance(v, str) else f"{'-' if v < 0 else ''}{abs(v) // 10**6}.{abs(v) % 10**6:06d}"
    fs = ['{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":[[%s]]}}'
          % ",".join(f"[{n(x)},{n(y)}]" for x, y in a) for a in anelli]
    return '{"type":"FeatureCollection","features":[%s]}' % ",".join(fs)


def rett(x, y, dx=10_000, dy=10_000):
    return [(x, y), (x + dx, y), (x + dx, y + dy), (x, y + dy), (x, y)]


def avvisi(*anelli):
    r = G.controlla(raccolta(*anelli))
    assert r["esito"] == "conforme", r
    return r["avvisi_sovrapposizione"]


def ettari(avviso):
    return float(avviso.split(" per ")[1].split(" ha")[0])


def gradi(anello):
    return [(x / 1e6, y / 1e6) for x, y in anello]


def stella(rnd, cx, cy, r, n):
    a = []
    for k in range(n):
        t, q = 2 * math.pi * k / n, r * (0.4 + 0.6 * rnd.random())
        a.append((cx + round(q * math.cos(t)), cy + round(q * math.sin(t))))
    if rnd.random() < 0.5:
        a.reverse()
    return a + a[:1]


def area_comune(p, q):
    """L'altro metodo. p, q: [contorno, buco, ...]."""
    lati = [(a, b, chi) for chi, o in enumerate((p, q)) for an in o for a, b in zip(an, an[1:]) if a[0] != b[0]]

    def alto(lato, x):
        (x0, y0), (x1, y1), _ = lato
        return y0 + Fraction((y1 - y0) * (x - x0), x1 - x0)
    xs = {Fraction(v[0]) for lato in lati for v in lato[:2]}
    for i, u in enumerate(lati):
        for v in lati[i + 1:]:
            m, k = (Fraction(w[1][1] - w[0][1], w[1][0] - w[0][0]) for w in (u, v))
            if m != k:
                xs.add((v[0][1] - k * v[0][0] - u[0][1] + m * u[0][0]) / (m - k))
    xs, tot = sorted(xs), Fraction(0)
    for a, b in zip(xs, xs[1:]):
        m, dentro, sotto = (a + b) / 2, [0, 0], None
        qui = [u for u in lati if min(u[0][0], u[1][0]) <= a and max(u[0][0], u[1][0]) >= b]
        for y, chi in sorted((alto(u, m), u[2]) for u in qui):
            if sotto is not None and all(dentro):
                tot += (y - sotto) * (b - a)
            dentro[chi] ^= 1
            sotto = y
    return tot


class Sovrapposizioni(unittest.TestCase):
    def test_due_rettangoli(self):
        for lon, lat in ((10_000_000, 45_000_000), (-49_000_000, -22_700_000), (-5_000, -5_000), (100_000_000, 88_000_000)):
            [a] = avvisi(rett(lon, lat), rett(lon + 6_000, lat + 7_000))
            self.assertTrue(a.startswith("$.features[0].geometry e $.features[1].geometry: si sovrappongono per "), a)
            atteso = G.area_ettari(gradi(rett(lon + 6_000, lat + 7_000, 4_000, 3_000)))
            self.assertAlmostEqual(ettari(a), atteso, delta=0.0001)

    def test_dentro_uguali_e_tre(self):
        grande, dentro = rett(10_000_000, 45_000_000), rett(10_002_000, 45_002_000, 1_000, 1_000)
        [a] = avvisi(grande, dentro)
        self.assertAlmostEqual(ettari(a), G.area_ettari(gradi(dentro)), delta=0.0001)
        [a] = avvisi(grande, grande)
        self.assertAlmostEqual(ettari(a), G.area_ettari(gradi(grande)), delta=0.0001)
        self.assertEqual([x.split(":")[0] for x in avvisi(grande, dentro, rett(10_009_000, 45_009_000), rett(11_000_000, 45_000_000))],
                         ["$.features[0].geometry e $.features[1].geometry", "$.features[0].geometry e $.features[2].geometry"])

    def test_multipoligono_e_verdetto(self):
        m = {"type": "MultiPolygon", "coordinates": [[gradi(rett(10_000_000, 45_000_000))], [gradi(rett(10_005_000, 45_000_000))]]}
        r = G.controlla(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": m}]}))
        self.assertEqual((r["esito"], len(r["avvisi_sovrapposizione"])), ("conforme", 1))            # avviso, mai rifiuto
        self.assertIn("geometry[0] e $.features[0].geometry[1]", r["avvisi_sovrapposizione"][0])

    def test_bordo_comune(self):
        a = rett(10_000_000, 45_000_000)
        for b in (rett(10_010_000, 45_000_000), rett(10_010_000, 45_003_000), rett(10_010_000, 45_010_000), rett(10_010_001, 45_000_000)):
            self.assertEqual(avvisi(a, b), [], b)
        # confine obliquo: chi ha un vertice in più a metà, troncato, sta un filo di qua o di là
        for k in range(1, 40):
            m = (10_000_000 + 7_001 * k // 40, 45_000_000 + 9_973 * k // 40)
            for sposta in (0, 1):
                p = [(10_000_000, 45_000_000), (10_007_001, 45_009_973), (10_000_000, 45_009_973), (10_000_000, 45_000_000)]
                q = [(10_000_000, 45_000_000), (10_007_001, 45_000_000), (10_007_001, 45_009_973), (m[0], m[1] + sposta), (10_000_000, 45_000_000)]
                self.assertEqual(avvisi(p, q), [], (k, sposta))
                self.assertEqual(avvisi(*([(20_000_000 - x, y) for x, y in a] for a in (p, q))), [], (k, sposta))   # allo specchio
        self.assertEqual(len(avvisi(a, rett(10_009_990, 45_000_000))), 1)                              # controllo: circa 80 cm

    def test_striscia_sul_bordo_di_un_poligono_grande(self):
        """Larga 2 milionesimi e lunga 41 dentro un quadrato da 1000: è una striscia sul bordo, non una sovrapposizione."""
        a = rett(0, 0, 1_000, 1_000)
        self.assertEqual(avvisi(a, rett(959, 100, 1_041, 2)), [])
        self.assertEqual(avvisi(rett(959, 100, 1_041, 2), a), [])                                      # e nell'altro ordine
        for nomi in ("ab", "ba"):                                                                    # chi dei due è «il più piccolo» non dipende dal nome
            self.assertEqual(S.cerca([(nomi[0], [a]), (nomi[1], [rett(959, 100, 1_041, 2)])], [0]), [], nomi)
            self.assertEqual(S.cerca([(nomi[0], [rett(959, 100, 1_041, 2)]), (nomi[1], [a])], [0]), [], nomi)
        self.assertEqual(len(avvisi(a, rett(959, 100, 1_041, 40))), 1)                                 # controllo: larga 40

    def test_bordo_nel_riquadro(self):
        q = rett(0, 0, 100, 60)
        for riquadro, atteso in (((0, 0, 100, 60), 320), ((50, 0, 100, 60), 160), ((90, 50, 200, 200), 20), ((10, 10, 20, 20), 0), ((101, 0, 200, 60), 0)):
            self.assertEqual(S._bordo([min(u, v) + max(u, v) for u, v in zip(q, q[1:])], *riquadro), atteso, riquadro)
        self.assertEqual(S._bordo([(0, 0, 100, 50)], 10, 0, 20, 50), 15)                                # di un lato obliquo solo il pezzo
        # una striscia larga un milionesimo è un bordo; larga cinque no
        self.assertEqual(avvisi(rett(0, 0), rett(9_999, 0)), [])
        self.assertEqual(len(avvisi(rett(0, 0), rett(9_995, 0))), 1)

    def test_punta_dentro_un_confine_lungo(self):
        """Prova planetaria del 30/12/2026: una punta profonda da 5 a 16 metri nel lato obliquo di un terreno grande non era
        segnalata, perché si contava tutto il lato e non il pezzo accanto alla punta."""
        def punta(l, d):
            m, k = l // 2 - d, l // 5
            return [(0, 0), (l, 0), (0, l), (0, 0)], [(m, m), (l, k), (l, l), (k, l), (m, m)]
        for l, d in ((10_000, 40), (30_000, 70), (100_000, 130), (100_000, 20)):
            p, q = punta(l, d)
            for gira in (lambda a: a, lambda a: [(y, x) for x, y in a], lambda a: [(-x, y) for x, y in a]):
                self.assertEqual(len(avvisi(gira(p), gira(q))), 1, (l, d))
        # lungo un meridiano e lungo un parallelo: un dente di 20 x 20 in un confine di 100 000
        for gira in (lambda a: a, lambda a: [(y, x) for x, y in a]):
            p = [(0, 0), (1_000, 0), (1_000, 100_000), (0, 100_000), (0, 0)]
            q = [(1_000, 0), (2_000, 0), (2_000, 100_000), (1_000, 100_000), (1_000, 50_020), (980, 50_020), (980, 50_000), (1_000, 50_000), (1_000, 0)]
            self.assertEqual(len(avvisi(gira(p), gira(q))), 1)

        # un dente di 20 x 200 in un confine quasi lungo un meridiano: si vede solo fra due paralleli
        p = [(0, 0), (5_000, 0), (5_300, 100_000), (0, 100_000), (0, 0)]
        q = [(5_000, 0), (20_000, 0), (20_000, 100_000), (5_300, 100_000), (5_150, 50_200), (5_130, 50_200), (5_130, 50_000), (5_150, 50_000), (5_000, 0)]
        for gira in (lambda a: a, lambda a: [(y, x) for x, y in a]):
            self.assertEqual(len(avvisi(*([(10**7 + x, 45 * 10**6 + y) for x, y in gira(a)] for a in (p, q)))), 1)

    def test_dove_le_coordinate_cambiano_segno(self):
        """Il troncamento va verso lo zero: di qua e di là sposta i due vicini in versi opposti, e la striscia può essere doppia."""
        # larga 2 milionesimi: lontano dallo zero è troppo per un bordo, a cavallo no
        self.assertEqual(len(avvisi(rett(10**7, 45 * 10**6), rett(10**7 + 9_998, 45 * 10**6))), 1)
        self.assertEqual(avvisi(rett(-9_999, 45 * 10**6), rett(-1, 45 * 10**6)), [])
        self.assertEqual(avvisi(rett(10**7, -5_000), rett(10**7 + 9_998, -5_000)), [])
        # lo stesso confine, trovato a caso il 31/12/2026: il secondo vicino ha rilevato tre punti in più
        p = [(0, -14_978), (52_692, 259), (100_000, 18_906), (100_000, 100_000), (0, 100_000), (0, -14_978)]
        q = [(0, -14_978), (23_696, -8_125), (41_327, -3_026), (52_692, 259), (100_000, 18_906), (100_000, -100_000), (0, -100_000), (0, -14_978)]
        self.assertEqual(avvisi(p, q), [])
        # revisione del 31/12/2026: il riquadro comune tocca l'equatore senza passarlo (i vertici di -0,9 sono scritti 0)
        p = [(10_000_000, 0), (10_005_098, -1), (10_007_080, -1), (10_007_984, -1), (10_027_880, -1), (10_059_135, -2), (10_077_549, 0),
             (10_080_467, 0), (10_100_000, 0), (10_100_000, -1_000), (10_000_000, -1_000), (10_000_000, 0)]
        q = [(10_000_000, 0), (10_000_062, 0), (10_002_936, 0), (10_007_984, -1), (10_057_578, -2), (10_059_135, -2), (10_060_707, -2),
             (10_100_000, 0), (10_100_000, 1_000), (10_000_000, 1_000), (10_000_000, 0)]
        self.assertEqual(avvisi(p, q), [])

    def test_il_bordo_appena_fuori_dalla_fetta(self):
        """Lo stesso confine scritto da due vicini, trovato a caso il 31/12/2026: quasi verticale, il lato dell'uno cade nella
        fetta accanto a quella dove cade la striscia."""
        c = [(0, -173), (1, -768), (2, -849), (1_504, -1_030), (1_617, -669), (1_975, -869)]
        d = [(0, -173), (2, -849), (1_504, -1_030), (1_617, -669), (1_820, -783), (1_975, -869)]
        p, q = c + [(5_000, 5_000), (0, 5_000), c[0]], d + [(5_000, -5_000), (0, -5_000), d[0]]
        self.assertEqual(avvisi(*([(10**7 + x, 45 * 10**6 + y) for x, y in a] for a in (p, q))), [])

    def test_dente_accanto_a_un_angolo_rientrante(self):
        """Revisione del 31/12/2026: un terreno a L girato di poco, il vicino nell'incavo con un dente di una decina di metri
        che entra subito sopra l'angolo. Fra due meridiani c'è tutto il lato quasi verticale, fra due paralleli tutto quello
        quasi orizzontale: il dente si vede solo fra due diagonali."""
        def elle(lato, giro, dente, sopra=2):
            c, s = math.cos(giro), math.sin(giro)
            def p(x, y):
                return round(x * c - y * s) + 10**7, round(x * s + y * c) + 45 * 10**6
            l = [p(0, 0), p(2 * lato, 0), p(2 * lato, lato), p(lato, lato), p(lato, 2 * lato), p(0, 2 * lato), p(0, 0)]
            q = [p(lato, lato), p(2 * lato, lato), p(2 * lato, 2 * lato), p(lato, 2 * lato)]
            if dente:
                q += [p(lato, lato + sopra + dente), p(lato - dente, lato + sopra + dente), p(lato - dente, lato + sopra), p(lato, lato + sopra)]
            return l, q + q[:1]
        for lato, giro, dente in ((10_000, .01, 90), (30_000, .005, 150), (100_000, .003, 290), (10_000, math.pi / 2 + .01, 90),
                                  (10_000, math.pi / 4 + .01, 90), (10_000, .01, 20)):
            self.assertEqual(len(avvisi(*elle(lato, giro, dente))), 1, (lato, giro, dente))
            self.assertEqual(avvisi(*elle(lato, giro, 0)), [], (lato, giro))                           # senza dente: un bordo
        # una lingua sottile dell'altro che punta all'angolo, lungo una diagonale: il dente si vede solo fra le diagonali dell'altro
        # verso. Tutto girato di 45 e di 135 gradi: solo fra due paralleli, solo fra due meridiani
        def lingua(specchio, dente, giro, L=10_000, sopra=2):
            c, s = math.cos(giro), math.sin(giro)
            def p(x, y):
                x, y = round(x * c - y * s), round(x * s + y * c)
                return (-x if specchio else x) + 10**7, y + 45 * 10**6
            li = [p(2 * L, 2 * L + sopra + 20), p(L + 300, L + 300 + sopra), p(2 * L, 2 * L + sopra - 20)]
            u = [p(0, 0), p(3 * L, 0), p(3 * L, 3 * L), p(2 * L, 3 * L)] + li + [p(2 * L, L), p(L, L), p(L, 3 * L), p(0, 3 * L), p(0, 0)]
            q = [p(L, L), p(2 * L, L)] + li[::-1] + [p(2 * L, 3 * L), p(L, 3 * L)]
            if dente:
                q += [p(L, L + sopra + dente), p(L - dente, L + sopra + dente), p(L - dente, L + sopra), p(L, L + sopra)]
            return u, q + q[:1]
        for giro in (.01, math.pi / 4 + .01, 3 * math.pi / 4 + .01):
            for specchio in (False, True):
                self.assertEqual((len(avvisi(*lingua(specchio, 90, giro))), avvisi(*lingua(specchio, 0, giro))), (1, []), (giro, specchio))
        # sulle diagonali anche il minimo è il doppio: 7 x 7 milionesimi sono meno di 1 m² in ogni fetta
        i, j = (S._immagini(str(k), [a], k, [0])[0] for k, a in enumerate((rett(0, 0, 100, 100), rett(93, 93, 100, 100))))
        self.assertEqual(S._comune(i, j, [0], a_fondo=True), 0.0)
        i, j = (S._immagini(str(k), [a], k, [0])[0] for k, a in enumerate((rett(0, 0, 100, 100), rett(91, 91, 100, 100))))
        self.assertGreater(S._comune(i, j, [0], a_fondo=True), 0)                                      # 9 x 9: controllo

    def test_confine_sull_antimeridiano(self):
        """Revisione del 31/12/2026: anche a 180 gradi il troncamento sposta i due vicini in versi opposti. Lo stesso confine,
        quasi lungo il meridiano, con un punto in più per ciascuno subito prima e subito dopo: una striscia larga 2."""
        est, ovest = -179_999_999, 179_999_999
        def vicini(punta):
            return ([(ovest, 10_000_000), (est, 10_050_001), (est, 10_100_000), (179_900_000, 10_100_000), (179_900_000, 10_010_000), (ovest, 10_000_000)],
                    [(ovest, 10_000_000), (-179_900_000, 10_000_000), (-179_900_000, 10_090_000), (est, 10_100_000), (punta, 10_049_999), (ovest, 10_000_000)])
        self.assertEqual(avvisi(*vicini(ovest)), [])
        self.assertEqual(len(avvisi(*vicini(ovest - 3))), 1)                                           # larga 5: non è più un bordo
        for w, e in ((GIRO // 2 - 5, GIRO // 2), (GIRO // 2, GIRO // 2 + 5), (-GIRO // 2 - 5, -GIRO // 2), (-GIRO // 2, -GIRO // 2 + 5)):
            self.assertEqual(S._filo(w, 10, e, 20), 2, (w, e))
        self.assertEqual((S._filo(GIRO // 2 - 5, 10, GIRO // 2 - 1, 20), S._filo(-GIRO // 2 + 1, 10, -5, 20)), (1, 1))

    def test_confini_comuni_troncati(self):
        """Lo stesso confine, vero in numeri con la virgola, scritto da due vicini che hanno rilevato punti diversi e troncato: mai
        una sovrapposizione."""
        rnd, strisce = random.Random(20261231), 0
        for giro in range(400):
            lungo = rnd.choice((300, 5_000, 100_000))
            t = sorted(rnd.random() for _ in range(rnd.randint(1, 12)))
            vertici = [(lungo * u, lungo * rnd.uniform(-.3, .3)) for u in [0.0, *t, 1.0]]
            def scrivi():
                fuori = []
                for (x0, y0), (x1, y1) in zip(vertici, vertici[1:]):
                    q = sorted(rnd.random() for _ in range(rnd.randint(0, 4)))
                    fuori += [(x0 + (x1 - x0) * u, y0 + (y1 - y0) * u) for u in [0.0, *q]]
                return [(int(x), int(y)) for x, y in fuori + vertici[-1:]]
            sopra, sotto = scrivi(), scrivi()
            p, q = sopra + [(lungo, lungo), (0, lungo), sopra[0]], sotto + [(lungo, -lungo), (0, -lungo), sotto[0]]
            if giro % 2:
                p, q = ([(y, x) for x, y in a] for a in (p, q))
            strisce += S._piano(S._tratti(S._lati([p]), S._lati([q]), [0])) >= S.MINIMO_PIANO
            self.assertEqual(S.cerca([("p", [p]), ("q", [q])], [0]), [], giro)
        self.assertGreater(strisce, 100)                                                                # controllo: la striscia c'è davvero

    def test_contro_l_altro_metodo(self):
        rnd, trovate, nulle = random.Random(20261230), 0, 0
        scala = G.area_ettari(gradi(rett(0, 0, 1_000, 1_000))) / 1e6
        for _ in range(250):
            r = rnd.choice((60, 900, 4_000))
            p = [stella(rnd, 0, 0, r, rnd.randint(3, 14))]
            cx, cy = rnd.randint(-2 * r, 2 * r), rnd.randint(-2 * r, 2 * r)
            q = [stella(rnd, cx, cy, r, rnd.randint(3, 14))]
            if rnd.random() < 0.5:                       # col buco: la stessa forma, più piccola
                q.append([(cx + (x - cx) // 3, cy + (y - cy) // 3) for x, y in q[0]])
            atteso = area_comune(p, q)
            piano = S._piano(S._tratti(S._lati(p), S._lati(q), [0]))
            self.assertLess(abs(piano - atteso), 1.01, (p, q))
            detto = S.cerca([("p", p), ("q", q)], [0])
            if detto:
                trovate += 1
                self.assertAlmostEqual(ettari(detto[0]), float(atteso) * scala, delta=0.0001 + 1e-5 * float(atteso) * scala)
            else:
                nulle += 1
                self.assertLessEqual(atteso, max(S.MINIMO_PIANO + 2, 8 * r + 2, 0.0001 / scala + 2), (p, q))
            self.assertEqual(S.cerca([("p", q), ("q", p)], [0]), detto)                                # l'ordine non conta
        self.assertGreater(min(trovate, nulle), 40)

    def test_buco(self):
        fuori, buco = rett(0, 0, 9_000, 9_000), rett(3_000, 3_000, 3_000, 3_000)
        for b in (buco, buco[::-1]):                     # il verso del buco non conta
            self.assertEqual(S.cerca([("a", [fuori, b]), ("b", [buco])], [0]), [])
            [a] = S.cerca([("a", [fuori, b]), ("b", [rett(3_000, 3_000, 4_000, 3_000)])], [0])
            self.assertAlmostEqual(ettari(a), G.area_ettari(gradi(rett(6_000, 3_000, 1_000, 3_000))), delta=0.0001)
        # a cavallo dell'antimeridiano, buco scritto da una parte sola
        giro = [((x + 179_995_000 + 180_000_000) % 360_000_000 - 180_000_000, y) for x, y in fuori]
        est = [(x + 179_996_000 - 360_000_000, y) for x, y in rett(5_000, 4_000, 1_000, 1_000)]
        self.assertEqual(S.cerca([("a", [giro, est]), ("b", [est])], [0]), [])
        self.assertEqual(len(S.cerca([("a", [giro]), ("b", [est])], [0])), 1)
        # due buchi: si tolgono tutti e due
        b1, b2, sopra = rett(2_000, 2_000, 2_000, 2_000), rett(6_000, 6_000, 2_000, 2_000), rett(1_000, 1_000, 8_000, 8_000)
        attesi = G.area_ettari(gradi(sopra)) - G.area_ettari(gradi(b1)) - G.area_ettari(gradi(b2))
        for buchi in ([b1, b2], [b2[::-1], b1]):
            [a] = S.cerca([("a", [rett(0, 0, 10_000, 10_000), *buchi]), ("b", [sopra])], [0])
            self.assertAlmostEqual(ettari(a), attesi, delta=0.0001)

    def test_antimeridiano(self):
        a_cavallo = [(179_995_000, 0), (-179_995_000, 0), (-179_995_000, 10_000), (179_995_000, 10_000), (179_995_000, 0)]
        est, ovest = rett(179_990_000, 0), rett(-180_000_000, 0)
        self.assertEqual(avvisi(est, ovest), [])                                                       # diviso bene: un bordo
        for altro, dx in ((est, 5_000), (ovest, 5_000), (rett(-179_998_000, 0, 1_000), 1_000), (a_cavallo, 10_000)):
            for coppia in ((a_cavallo, altro), (altro, a_cavallo)):
                [a] = avvisi(*coppia)
                self.assertAlmostEqual(ettari(a), G.area_ettari(gradi(rett(0, 0, dx))), delta=0.0001)
        self.assertEqual(avvisi(a_cavallo, rett(0, 0)), [])                                            # il giro lungo no
        largo = [(x, y) for y, xs in ((80_000_000, (-170, -50, 70, 175)), (81_000_000, (175, 70, -50, -170))) for x in (k * 10**6 for k in xs)]
        [a] = avvisi(largo + largo[:1], rett(0, 80_500_000))                                           # 345°, ma nessun lato oltre 180°
        self.assertAlmostEqual(ettari(a), G.area_ettari(gradi(rett(0, 80_500_000))), delta=0.001)
        intorno = [(-170_000_000, 80_000_000), (-50_000_000, 80_000_000), (70_000_000, 80_000_000), (175_000_000, 81_000_000),
                   (-170_000_000, 80_000_000)]
        [a] = avvisi(intorno, rett(0, 80_500_000))
        self.assertIn("$.features[0].geometry: letto attraverso l'antimeridiano", a)
        # un lato di 180° esatti non attraversa l'antimeridiano: la regola dice «più di 180°»
        meta = [(-180_000_000, 0), (0, 0), (0, 10_000), (-180_000_000, 10_000), (-180_000_000, 0)]
        for coppia in ((meta, rett(-10_000, 0)), (rett(-10_000, 0), meta)):
            [a] = avvisi(*coppia)
            self.assertAlmostEqual(ettari(a), G.area_ettari(gradi(rett(-10_000, 0))), delta=0.001)

    def test_numeri_estremi(self):
        mondo = [(-90_000_000, -90_000_000), (89_000_000, -90_000_000), (89_000_000, 90_000_000), (-90_000_000, 90_000_000), (-90_000_000, -90_000_000)]
        [a] = avvisi(mondo, rett(0, 0))
        self.assertAlmostEqual(ettari(a), G.area_ettari(gradi(rett(0, 0))), delta=0.001)
        lungo = [("10." + "0" * 29 + "1", "45.0"), ("10.01", "45.0"), ("1001e-2", "45.01"), ("10." + "0" * 29 + "1", "45.01"), ("10." + "0" * 29 + "1", "45.0")]
        self.assertEqual(len(avvisi(lungo, rett(10_000_000, 45_000_000))), 1)
        self.assertEqual(avvisi([(0, 0), (1, 0), (0, 1), (0, 0)], [(0, 0), (1, 0), (1, 1), (0, 0)]), [])      # sotto 1 m²

    def test_tetti(self):
        q = rett(0, 0)
        detto = S.cerca([(str(k), [q]) for k in range(60)], [0])
        self.assertEqual(len(detto), S.MAX_COPPIE + 1)                                                 # 1770 coppie
        self.assertIn(f"non completa (oltre {S.MAX_COPPIE} coppie)", detto[-1])
        self.assertEqual(len(S.cerca([(str(k), [q]) for k in range(45)], [0])), 990)                   # sotto il tetto, tutte
        prima = time.process_time()
        for ostile in ([("a", [[((k % 2) * 10**7, k * 10) for k in range(4_000)]]), ("b", [[((k % 2) * 10**7, k * 10 + 5) for k in range(4_000)]])],
                       [(str(k), [rett(k, k * 20, 10**8, 10)]) for k in range(20_000)]):
            lavoro = [0]
            detto = S.cerca(ostile, lavoro)
            self.assertIn("non completa (oltre", detto[-1])
            self.assertLess(lavoro[0], S.MAX_LAVORO + 20_000)                                          # si ferma al tetto
        self.assertLess(time.process_time() - prima, 120)

    def test_i_numeri_scritti_nel_readme(self):
        """README: «after 3 million comparisons, 3 million more for the pairs…, or 1000 pairs». Il tetto vale dal primo oltre, non da quello uguale."""
        self.assertEqual((S.MAX_LAVORO, S.MAX_COPPIE), (3_000_000, 1000))
        lavoro = [S.MAX_LAVORO - 1]
        S._conta(lavoro, 1)
        with self.assertRaises(S._Tetto):
            S._conta(lavoro, 1)
        detto = S.cerca([(str(k), [rett(k, k, 100_000, 100_000)]) for k in range(46)], [0])           # 1035 coppie
        self.assertEqual((len(detto), "oltre 1000 coppie" in detto[-1]), (1001, True))

    def test_le_coppie_dubbie_hanno_il_loro_conto(self):
        """Una punta in un confine lungo si guarda a fondo dopo le altre: il suo tetto non toglie niente alla prima ricerca."""
        p, q = [(0, 0), (100_000, 0), (0, 100_000), (0, 0)], [(49_980, 49_980), (100_000, 20_000), (100_000, 100_000), (20_000, 100_000), (49_980, 49_980)]
        tre = [("p", [p]), ("q", [q]), ("r", [rett(0, 0)])]
        conto = [0]
        self.assertEqual([a.split(":")[0] for a in S.cerca(tre, conto)], ["p e r", "p e q"])
        self.assertGreater(min(conto[0], conto[1][0]), 0)
        conto = [0]
        self.assertEqual(len(S.cerca([("p", [rett(0, 0)]), ("r", [rett(5_000, 5_000)])], conto)), 1)
        self.assertEqual(conto[1], [0])                                                                # non era dubbia
        detto = S.cerca(tre, [0, [S.MAX_LAVORO]])
        self.assertEqual((len(detto), detto[0].split(":")[0]), (2, "p e r"))
        self.assertIn("non completa (oltre 3000000 confronti)", detto[1])

    def test_un_conto_solo_per_piu_file(self):
        conto, f = [0], raccolta(rett(0, 0), rett(5_000, 0))
        G.controlla(f, confronti=conto)
        uno = conto[1][0]
        G.controlla(f, confronti=conto)
        self.assertEqual((uno > 0, conto[1][0]), (True, 2 * uno))
        conto[1][0] = S.MAX_LAVORO
        r = G.controlla(f, confronti=conto)
        self.assertEqual(r["esito"], "conforme")
        self.assertIn("non completa", r["avvisi_sovrapposizione"][0])


if __name__ == "__main__":
    unittest.main()
