"""originwitness/bilancio/confini.py: coerenza tra coordinate e paese dichiarato, con casi reali e il legame allo stato accettato.
Le misure del 30/11 e dell'1/12/2026 (50 appezzamenti reali e 6000 punti contro Natural Earth a piena risoluzione
con GEOS; 172 125 località di GeoNames) non sono rifatte qui; qui restano i casi che fanno scattare
l'avviso e quelli che non devono."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import json, math, os, random, sys, unittest

QUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, QUI)
from originwitness.bilancio import confini as K, geo as G  # noqa: E402


def leggi(*p):
    with open(os.path.join(QUI, *p), encoding="utf-8") as fh:
        return json.load(fh)


class TestDati(unittest.TestCase):
    def test_legato_allo_stato_accettato(self):
        # quando la fonte ne_admin0 cambia e viene accettata, questo test fallisce finché aggiorna_confini.py non gira
        self.assertEqual(leggi("originwitness", "base", "confini_paesi.json")["sha256_fonte"], leggi("norme", "stato.json")["ne_admin0"]["sha256"])

    def test_ogni_codice_iso_ha_un_confine(self):
        d = leggi("originwitness", "base", "confini_paesi.json")
        iso = set(leggi("originwitness", "base", "paesi_iso3166.json")["codici"])
        self.assertEqual(set(d["paesi"]), iso)
        self.assertEqual(len(d["ritagli"]), 11)                # codici che Natural Earth disegna dentro un altro paese
        self.assertEqual(d["contese"], {"EH": "MA", "UA": "RU"})
        self.assertLessEqual(set(d["ritagli"]) | set(d["ritagli"].values()), iso)
        self.assertEqual(len(d["senza_codice"]), 14)           # zone di Natural Earth senza codice ISO, contate il 30/11/2026
        for z in d["senza_codice"]:
            self.assertLessEqual(set(z["vicini"]), iso, z["nome"])
            self.assertTrue(z["anelli"], z["nome"])

    def test_l_indice_chiude_ogni_anello_e_copre_ogni_fascia(self):
        # ogni vertice apre un lato (anche l'ultimo, verso il primo) e un lato sta in tutte le fasce che attraversa
        d = leggi("originwitness", "base", "confini_paesi.json")
        paesi = K._carica()[0]
        for c in ("VA", "LS", "CA", "FJ"):
            lati = {s for f in paesi[c][4].values() for s in f}
            self.assertEqual(len(lati), sum(len(a) // 2 for a in d["paesi"][c]), c)
            for k, f in paesi[c][4].items():
                for x1, y1, x2, y2 in f:
                    self.assertLessEqual(math.floor(min(y1, y2) / K.FASCIA), k)
                    self.assertLessEqual(k, math.floor(max(y1, y2) / K.FASCIA))
            for x1, y1, x2, y2 in lati:
                for k in range(math.floor(min(y1, y2) / K.FASCIA), math.floor(max(y1, y2) / K.FASCIA) + 1):
                    self.assertIn((x1, y1, x2, y2), paesi[c][4][k])


class TestCoerenza(unittest.TestCase):
    def test_casi_veri(self):
        for codice, x, y in [("IT", 12.4964, 41.9028), ("SM", 12.4578, 43.9424), ("LS", 28.2336, -29.3142),
                             ("ZA", 25.0, -29.0), ("CF", 16.3524, 3.1747), ("BR", -46.6333, -23.5505),
                             ("FI", 25.7482, 61.9241), ("ID", 101.4478, 0.5071), ("CI", -5.5471, 7.5400)]:
            self.assertEqual(K.coerenza([(x, y)], codice), ("coerente", ""), codice)

    def test_territori_dentro_un_altro_paese(self):
        self.assertEqual(K.coerenza([(-52.33, 4.94)], "GF")[0], "coerente")      # Cayenne, nella Francia di NE
        self.assertEqual(K.coerenza([(-52.33, 4.94)], "FR")[0], "coerente")
        # il territorio ha la sua parte di geometria: Parigi non è Guyana, Cayenne non è Riunione
        for codice, x, y in [("GF", 2.35, 48.85), ("RE", -52.33, 4.94), ("SJ", 10.75, 59.91), ("BQ", 4.90, 52.37),
                             ("CX", 151.21, -33.87), ("TK", 174.78, -41.29)]:
            self.assertEqual(K.coerenza([(x, y)], codice)[0], "fuori", codice)
        # il capoluogo di ognuno degli 11 codici è coerente con il suo codice
        for codice, x, y in [("GF", -52.33, 4.94), ("GP", -61.73, 16.00), ("MQ", -61.07, 14.60), ("RE", 55.45, -20.88),
                             ("YT", 45.23, -12.78), ("SJ", 15.63, 78.22), ("SJ", -8.30, 71.00), ("BV", 3.38, -54.42),
                             ("BQ", -68.27, 12.15), ("BQ", -63.23, 17.63), ("BQ", -62.98, 17.49), ("CC", 96.83, -12.19),
                             ("CX", 105.68, -10.49), ("TK", -172.50, -8.55)]:
            self.assertEqual(K.coerenza([(x, y)], codice), ("coerente", ""), codice)

    def test_zone_contese_e_senza_codice(self):
        # linea dell'Unione (decisione dell'autore, 01/12/2026): la Crimea, disegnata da Natural Earth nella Russia, vale per UA; il
        # Sahara occidentale disegnato nel Marocco vale per EH. RU e MA lì ricevono l'avviso, con il motivo
        for nome, (x, y), giusto, sbagliato, fonte in [("Simferopoli", (34.10, 44.95), "UA", "RU", "692/2014"),
                                                       ("Sebastopoli", (33.52, 44.60), "UA", "RU", "692/2014"),
                                                       ("Laayoune", (-13.20, 27.15), "EH", "MA", "C-399/22")]:
            self.assertEqual(K.coerenza([(x, y)], giusto)[0], "coerente", nome)
            e, motivo = K.coerenza([(x, y)], sbagliato)
            self.assertEqual(e, "fuori", nome)
            self.assertIn(fonte, motivo)
            self.assertIn(f"attribuisce a {giusto}", motivo)
        # la Russia oltre lo stretto di Kerch (penisola di Taman, nel riquadro della Crimea) resta Russia
        self.assertEqual(K.paese_di(36.65, 45.15), "RU")
        self.assertEqual(K.coerenza([(36.65, 45.15)], "RU")[0], "coerente")
        self.assertEqual(K.paese_di(-12.92, 27.94), "MA")                                        # Tarfaya, a nord di 27°40'
        self.assertNotIn("attribuisce", K.coerenza([(37.62, 55.75)], "UA")[1])                  # Mosca: avviso semplice
        self.assertEqual(K.coerenza([(37.62, 55.75)], "UA")[0], "fuori")                       # Mosca non è Ucraina
        self.assertEqual(K.coerenza([(-7.99, 31.63)], "EH")[0], "fuori")                       # Marrakech non è EH
        # zone che Natural Earth lascia senza codice ISO: non controllabile per i paesi vicini, fuori per gli altri
        for codice, x, y in [("CY", 33.32, 35.34), ("SO", 44.06, 9.56), ("RS", 21.17, 42.66), ("IN", 77.10, 35.40)]:
            e, motivo = K.coerenza([(x, y)], codice)
            self.assertEqual(e, "non controllabile", codice)
            self.assertIn("senza codice ISO", motivo)
        e, motivo = K.coerenza([(33.32, 35.34)], "BR")                                         # Kyrenia dichiarata BR
        self.assertEqual(e, "fuori")
        self.assertIn("zona senza codice ISO", motivo)
        self.assertEqual(K.coerenza([(0.0, 0.0), (33.32, 35.34)], "CY")[0], "non controllabile")   # basta una posizione
        # in Macedonia del Nord a 2 km dal Kosovo e a 12,6 km dalla Serbia (misurato), dichiarata RS: dentro un altro
        # paese la vicinanza alla zona non conta
        e, motivo = K.coerenza([(21.4286, 42.1946)], "RS")
        self.assertEqual(e, "fuori")
        self.assertIn("cade in MK", motivo)
        # una zona senza paesi vicini (isole Spratly) non si può controllare con nessun codice
        spratly = next(z for z in leggi("originwitness", "base", "confini_paesi.json")["senza_codice"] if z["nome"] == "Spratly Islands")
        self.assertEqual(spratly["vicini"], [])
        x, y = spratly["anelli"][0][0] / 1e4, spratly["anelli"][0][1] / 1e4
        for codice in ("PH", "VN", "BR"):
            self.assertEqual(K.coerenza([(x, y)], codice)[0], "non controllabile", codice)

    def test_isola_non_disegnata(self):
        # Capri non è in Natural Earth 1:10m (8,2 km dalla terraferma, misurato a piena risoluzione): non si può controllare, non è «fuori»
        e, motivo = K.coerenza([(14.243, 40.551)], "IT")
        self.assertEqual(e, "non controllabile")
        self.assertIn("in mare", motivo)
        self.assertEqual(K.coerenza([(14.243, 40.551)], "BR")[0], "fuori")
        # una posizione in mare e una dentro un altro paese: l'avviso resta
        self.assertEqual(K.coerenza([(14.243, 40.551), (2.35, 48.85)], "IT")[0], "fuori")
        self.assertEqual(K.coerenza([(2.35, 48.85), (14.243, 40.551)], "IT")[0], "fuori")
        self.assertEqual(K.coerenza([(14.243, 40.551), (2.35, 48.85), (14.243, 40.551)], "IT")[0], "fuori")
        # in mare 20 km a sud di Lampedusa, fuori dal riquadro dell'Italia: entro MARE_KM, non controllabile
        self.assertEqual(K.coerenza([(12.60, 35.31)], "IT")[0], "non controllabile")
        # oltre MARE_KM dal paese dichiarato resta «fuori»: a sud di Capri, 87 km dall'Italia (misurato)
        self.assertEqual(K.coerenza([(14.243, 39.65)], "IT")[0], "fuori")

    def test_antimeridiano(self):
        # la stessa posizione scritta con longitudine 180 e -180 (a 2,6 km da Taveuni, Figi, misurato a piena risoluzione)
        for x in (180.0, -180.0):
            self.assertEqual(K.coerenza([(x, -17.0)], "FJ")[0], "coerente", x)
            self.assertEqual(K.paese_di(x, 66.0), "RU", x)
            self.assertEqual(K.coerenza([(x, 0.0)], "FJ")[0], "fuori", x)

    def test_paese_sbagliato_avvisa_e_dice_dove(self):
        e, motivo = K.coerenza([(16.3524, 3.1747), (16.36, 3.18)], "BR")
        self.assertEqual(e, "fuori")
        self.assertIn("cade in CF", motivo)
        e, motivo = K.coerenza([(0.0, 0.0)], "IT")                                # golfo di Guinea
        self.assertEqual(e, "fuori")
        self.assertIn("mare", motivo)

    def test_tolleranza_al_confine(self):
        # un punto di Como, in Italia a 0,8 km dalla Svizzera (misurato su Natural Earth a piena risoluzione):
        # entro la tolleranza il paese vicino non fa scattare l'avviso
        self.assertEqual(K.coerenza([(9.0320, 45.8350)], "IT")[0], "coerente")
        self.assertEqual(K.coerenza([(9.0320, 45.8350)], "CH")[0], "coerente")
        self.assertEqual(K.coerenza([(9.0, 45.5)], "CH")[0], "fuori")             # a ovest di Milano, 35,7 km dalla Svizzera (misurato)
        # i due lati della tolleranza, distanze misurate su Natural Earth a piena risoluzione (GEOS):
        # confine lungo il 49° parallelo, punti in Canada a 2,0 e 4,5 km dagli Stati Uniti
        self.assertEqual(K.coerenza([(-110.0, 49.0107)], "US")[0], "coerente")
        self.assertEqual(K.coerenza([(-110.0, 49.0331)], "US")[0], "fuori")
        # confine lungo il meridiano 141° O a 65° N, punti in Alaska a 1,8 e 4,8 km dal Canada: la distanza in
        # longitudine va scalata con il coseno della latitudine, anche nel riquadro del paese
        self.assertEqual(K.coerenza([(-141.0425, 65.0)], "CA")[0], "coerente")
        self.assertEqual(K.coerenza([(-141.1063, 65.0)], "CA")[0], "fuori")
        # la distanza è dal lato, non dalla retta che lo prolunga: Atlantico, sul prolungamento del 49° parallelo
        self.assertEqual(K.coerenza([(-40.0, 49.01)], "US")[0], "fuori")

    def test_una_posizione_vicina_basta(self):
        self.assertEqual(K.coerenza([(0.0, 0.0), (12.4964, 41.9028)], "IT")[0], "coerente")
        self.assertEqual(K.coerenza([(12.4964, 41.9028), (0.0, 0.0)], "IT")[0], "coerente")
        self.assertEqual(K.coerenza([(0.0, 0.0), (12.4964, 41.9028), (0.0, 0.0)], "IT")[0], "coerente")
        self.assertIn("la prima cade in mare", K.coerenza([(0.0, 0.0), (16.3524, 3.1747)], "BR")[1])
        self.assertIn("la prima cade in CF", K.coerenza([(16.3524, 3.1747), (0.0, 0.0)], "BR")[1])

    def test_ingressi_fuori_grammatica(self):
        self.assertEqual(K.coerenza([], "IT")[0], "non controllabile")
        self.assertEqual(K.coerenza(iter([(12.4964, 41.9028)]), "IT")[0], "coerente")
        for codice in (None, 5, ["IT"], {"IT": 1}, "it", "ITA", ""):
            self.assertEqual(K.coerenza([(12.4964, 41.9028)], codice)[0], "non controllabile", repr(codice))

    def test_generativo_dentro_vuol_dire_coerente(self):
        # per punti a caso: il paese che contiene il punto è coerente con il punto, anche scritto a ±360°, e l'esito
        # è sempre uno dei tre; l'antipodo dichiarato con lo stesso paese non è mai coerente
        rnd = random.Random(20261201)
        codici = sorted(K._carica()[0])
        dentro = 0
        for _ in range(3000):
            x, y = rnd.uniform(-180, 180), rnd.uniform(-90, 90)
            c = K.paese_di(x, y)
            self.assertIn(K.coerenza([(x, y)], rnd.choice(codici))[0], ("coerente", "fuori", "non controllabile"))
            if c:
                dentro += 1
                for xx in (x, x - 360.0, x + 360.0):
                    self.assertEqual(K.coerenza([(xx, y)], c), ("coerente", ""), (xx, y, c))
                if c != "AQ":
                    self.assertNotEqual(K.coerenza([(x + 180.0 if x < 0 else x - 180.0, -y)], c)[0], "coerente", (x, y, c))
        self.assertGreater(dentro, 500)

    def test_codice_senza_confini(self):
        self.assertEqual(K.coerenza([(0.0, 0.0)], "QQ")[0], "non controllabile")


def raccolta(*elementi):
    return json.dumps({"type": "FeatureCollection", "features": elementi})


class TestNelControllo(unittest.TestCase):
    def poligono(self, props=None):
        a = [[16.352436, 3.174700], [16.362436, 3.174700], [16.362436, 3.184700], [16.352436, 3.184700],
             [16.352436, 3.174700]]
        return raccolta({"type": "Feature", "properties": props or {}, "geometry": {"type": "Polygon", "coordinates": [a]}})

    def test_avviso_non_rifiuto(self):
        e = G.controlla(self.poligono({"ProducerCountry": "BR"}))
        self.assertEqual(e["esito"], "conforme")
        self.assertEqual(len(e["avvisi_paese"]), 1)
        self.assertNotIn("_posizioni", e)
        self.assertEqual(G.controlla(self.poligono({"ProducerCountry": "CF"}))["avvisi_paese"], [])

    def test_paese_dall_esterno_e_quello_del_file_vince(self):
        self.assertEqual(len(G.controlla(self.poligono(), paese="BR")["avvisi_paese"]), 1)
        self.assertEqual(G.controlla(self.poligono({"ProducerCountry": "CF"}), paese="BR")["avvisi_paese"], [])
        for paese in ("XX", "it", "", 5, ["IT"], {"IT": 1}, b"IT"):
            with self.assertRaises(ValueError, msg=repr(paese)):
                G.controlla(self.poligono(), paese=paese)

    def test_ogni_elemento_con_le_sue_posizioni(self):
        # tre elementi: il primo a Roma dichiarato IT, gli altri due in Centrafrica dichiarati IT. Le posizioni del
        # primo non valgono per gli altri: due avvisi, ognuno con il suo percorso
        punto = lambda x, y, c: {"type": "Feature", "properties": {"ProducerCountry": c},
                                 "geometry": {"type": "Point", "coordinates": [x, y]}}
        fc = {"type": "FeatureCollection", "features": [punto(12.496400, 41.902800, "IT"), punto(16.352436, 3.174700, "IT"),
                                                        punto(16.362436, 3.184700, "IT")]}
        e = G.controlla(json.dumps(fc))
        self.assertEqual(e["esito"], "conforme")
        self.assertEqual([a.split(":")[0] for a in e["avvisi_paese"]], ["$.features[1]", "$.features[2]"])
        self.assertEqual(e["paese_non_controllato"], [])
        # tutte le posizioni di un elemento contano, non solo l'ultima: Roma e Centrafrica dichiarate IT, nessun avviso
        e = G.controlla(raccolta({"type": "Feature", "properties": {"ProducerCountry": "IT"}, "geometry": {
            "type": "MultiPoint", "coordinates": [[12.496400, 41.902800], [16.352436, 3.174700]]}}))
        self.assertEqual((e["esito"], e["avvisi_paese"], e["punti"]), ("conforme", [], 2))

    def test_zona_senza_codice_nel_rapporto(self):
        # Kyrenia (Cipro nord, senza codice ISO in Natural Earth) dichiarata CY: né avviso né silenzio
        e = G.controlla(raccolta({"type": "Feature", "properties": {"ProducerCountry": "CY"},
                                    "geometry": {"type": "Point", "coordinates": [33.320000, 35.340000]}}))
        self.assertEqual((e["esito"], e["avvisi_paese"]), ("conforme", []))
        self.assertEqual(len(e["paese_non_controllato"]), 1)
        self.assertTrue(e["paese_non_controllato"][0].startswith("$.features[0]: "))

    def test_vicino_come_su_tutti_i_lati(self):
        """Lo scarto in longitudine è solo una scorciatoia: stesso esito del conto su ogni lato, anche a 70° di latitudine."""
        import random
        r, visti = random.Random(29), {True: 0, False: 0}
        for codice in ("NO", "IS", "IT", "EC"):
            fasce = K._carica()[0][codice][4]
            lati = sorted({s for v in fasce.values() for s in v})
            for _ in range(60):
                x1, y1, _, _ = r.choice(lati)
                x, y = x1 + r.uniform(-0.12, 0.12), y1 + r.uniform(-0.04, 0.04)
                k, minimo = math.cos(math.radians(y)), 9e9
                for a, b, c, d in lati:
                    ax, ay, dx, dy = (a - x) * k, b - y, (c - a) * k, d - b
                    u = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy or 1)))
                    minimo = min(minimo, math.hypot(ax + u * dx, ay + u * dy))
                atteso = minimo * K.KM_GRADO <= 3.0
                visti[atteso] += 1
                self.assertEqual(K._vicino(x, y, fasce, 3.0), atteso, (codice, x, y))
        self.assertGreater(min(visti.values()), 20, visti)


if __name__ == "__main__":
    unittest.main()
