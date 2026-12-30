"""Test di originwitness/bilancio/dds.py. La validazione sull'XSD ufficiale gira se ORIGINWITNESS_XSD_DDS_V4 indica la cartella scaricata con
norme/scarica_xsd.py traces_dds_v4 <cartella> e lxml è installato; altrimenti quei test si saltano con il motivo."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import base64, copy, json, os, random, sys, unittest
import xml.etree.ElementTree as ET

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.bilancio import dds as D  # noqa: E402

GEO = ('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"ProductionPlace":"Lotto 1",'
       '"ProducerCountry":"FR"},"geometry":{"type":"Polygon","coordinates":[[[2.350000,48.850000],[2.351000,48.850000],'
       '[2.351000,48.851000],[2.350000,48.851000],[2.350000,48.850000]]]}}]}')
BASE = {"versione": "0.1", "ruolo_operatore": "OPERATOR", "attivita": "IMPORT", "operatore_ue": True,
        "eori": "IT12345678901", "paese_attivita": "BE", "paese_frontiera": "BE", "geolocalizzazione_riservata": False,
        "merci": [{"materia_prima": "legno", "descrizione": "Pannelli di legno", "codice_hs": "4410",
                   "massa_netta_kg": "200", "unita_supplementare": "20", "qualificatore_unita": "MTQ",
                   "specie": [{"nome_scientifico": "Quercus robur", "nome_comune": "farnia"}],
                   "produttori": [{"paese": "FR", "nome": "Produttore", "geojson": GEO}]}]}


def costruisci(o):
    return D.controlla_e_costruisci(json.dumps(o))


def senza(o, *percorso):
    o = copy.deepcopy(o)
    x = o
    for k in percorso[:-1]:
        x = x[k]
    del x[percorso[-1]]
    return o


def con(o, valore, *percorso):
    o = copy.deepcopy(o)
    x = o
    for k in percorso[:-1]:
        x = x[k]
    x[percorso[-1]] = valore
    return o


class TestRegole(unittest.TestCase):
    def test_base_pronta_e_base64_rigoroso(self):
        xml, r = costruisci(BASE)
        self.assertEqual(r["esito"], "pronta", r)
        g = [e.text for e in ET.fromstring(xml).iter(f"{{{D.NS_DDS}}}geometryGeojson")]
        self.assertEqual(base64.b64decode(g[0], validate=True).decode(), GEO)
        self.assertIn("da_verificare_nel_sistema", r)

    def test_regole_del_sistema(self):
        casi = [
            (con(BASE, False, "operatore_ue") | {"attivita": "EXPORT"}, "IMPORT"),
            (senza(BASE, "eori"), "EORI"),
            (senza(BASE, "merci", 0, "massa_netta_kg"), "massa netta"),
            (senza(senza(BASE, "merci", 0, "massa_netta_kg"), "merci", 0, "unita_supplementare") , "quantità"),
            (senza(BASE, "merci", 0, "qualificatore_unita"), "tipo"),
            (con(BASE, [], "merci", 0, "specie"), "nome scientifico"),
            (con(BASE, [], "merci", 0, "produttori"), "DDS citata"),
        ]
        for o, parola in casi:
            xml, r = costruisci(o)
            self.assertEqual((xml, r["esito"]), (None, "non conforme"), parola)
            self.assertTrue(any(parola in m for m in r["motivi"]), (parola, r["motivi"]))

    def test_paese_del_produttore(self):
        # due lettere maiuscole non bastano: il paese di produzione è un codice assegnato di ISO 3166-1
        for c in ("XX", "UK", "EU"):
            xml, r = costruisci(con(BASE, c, "merci", 0, "produttori", 0, "paese"))
            self.assertEqual((xml, r["esito"]), (None, "rifiutata"), c)
            self.assertIn("non è un codice assegnato", r["motivi"][0])
        # coordinate a Parigi, paese del produttore BR e GeoJSON senza ProducerCountry: avviso nel rapporto, DDS pronta
        geo_senza = GEO.replace(',"ProducerCountry":"FR"', "")
        o = con(con(BASE, "BR", "merci", 0, "produttori", 0, "paese"), geo_senza, "merci", 0, "produttori", 0, "geojson")
        xml, r = costruisci(o)
        self.assertEqual(r["esito"], "pronta")
        self.assertEqual(len(r["geolocalizzazione"][0]["avvisi_paese"]), 1)
        self.assertIn("cade in FR", r["geolocalizzazione"][0]["avvisi_paese"][0])
        self.assertEqual(costruisci(BASE)[1]["geolocalizzazione"][0]["avvisi_paese"], [])

    def test_geolocalizzazione_riservata(self):
        for v, atteso in ((True, "true"), (False, "false")):
            xml, _ = costruisci(con(BASE, v, "geolocalizzazione_riservata"))
            self.assertEqual(ET.fromstring(xml).find(f".//{{{D.NS_DDS}}}geoLocationConfidential").text, atteso)
            # xsd=4 di TRACES (acceptance, letto il 14/12/2026): geometryGeojson va per ogni produttore anche con
            # geoLocationConfidential true; mancante o vuoto = EUDR-COMMODITIES-PRODUCER-GEO-EMPTY
            g = [e.text for e in ET.fromstring(xml).iter(f"{{{D.NS_DDS}}}geometryGeojson")]
            self.assertEqual(len(g), len(BASE["merci"][0]["produttori"]))
            self.assertTrue(all(g))
            for vuoto in ("", " "):
                r = costruisci(con(con(BASE, v, "geolocalizzazione_riservata"), vuoto,
                                   "merci", 0, "produttori", 0, "geojson"))[1]
                self.assertNotEqual(r["esito"], "pronta", vuoto)

    def test_limiti_esatti(self):
        merce = BASE["merci"][0]
        self.assertEqual(costruisci(con(BASE, [merce] * 200, "merci"))[1]["esito"], "pronta")
        self.assertEqual(costruisci(con(BASE, [merce] * 201, "merci"))[1]["esito"], "rifiutata")
        prod = merce["produttori"][0]
        self.assertEqual(costruisci(con(BASE, [prod] * 1000, "merci", 0, "produttori"))[1]["esito"], "pronta")
        self.assertEqual(costruisci(con(BASE, [prod] * 1001, "merci", 0, "produttori"))[1]["esito"], "rifiutata")

    def test_limiti_della_dds(self):
        merce = con(BASE["merci"][0], [BASE["merci"][0]["produttori"][0]] * 1000, "produttori")
        xml, r = costruisci(con(BASE, [merce] * 11, "merci"))                   # 11 000 produttori
        self.assertTrue(any("10000 produttori" in m for m in r["motivi"]), r["motivi"][:3])
        grande = GEO.replace('"Lotto 1"', '"' + "x" * (26 * 1024 * 1024) + '"')
        xml, r = costruisci(con(BASE, grande, "merci", 0, "produttori", 0, "geojson"))
        self.assertTrue(any("25 MB" in m for m in r["motivi"]), r["motivi"][:3])

    def test_autocontrollo_del_base64(self):
        from unittest import mock
        vero = D._costruisci

        def rotto(d):
            return vero(d).replace(b"<dds:geometryGeojson>", b"<dds:geometryGeojson>QQ==", 1)
        with mock.patch.object(D, "_costruisci", rotto):
            with self.assertRaises(AssertionError):
                costruisci(BASE)
        altro = base64.b64encode(GEO.replace("Lotto 1", "Lotto 2").encode()).decode()

        def diverso(d):                       # base64 valido, ma di un altro GeoJSON
            x = vero(d)
            return x.replace(base64.b64encode(GEO.encode()), altro.encode(), 1)
        with mock.patch.object(D, "_costruisci", diverso):
            with self.assertRaises(AssertionError):
                costruisci(BASE)

    def test_dds_citata_rende_facoltativi_i_produttori(self):
        o = con(con(BASE, [], "merci", 0, "produttori"), [{"numero_riferimento": "26ITABC1234567"}], "dds_citate")
        self.assertEqual(costruisci(o)[1]["esito"], "pronta")

    def test_geolocalizzazione_passa_da_geo(self):
        punto = '{"type":"Point","coordinates":[2.350000,48.850000]}'
        p = '{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"Area":10},"geometry":%s}]}' % punto
        xml, r = costruisci(con(BASE, p, "merci", 0, "produttori", 0, "geojson"))
        self.assertEqual(r["esito"], "non conforme")
        bovini = con(con(con(BASE, p, "merci", 0, "produttori", 0, "geojson"), "bovini", "merci", 0, "materia_prima"),
                     "0201", "merci", 0, "codice_hs")
        self.assertEqual(costruisci(bovini)[1]["esito"], "pronta")
        xml, r = costruisci(con(BASE, '{"type":"LineString","coordinates":[]}', "merci", 0, "produttori", 0, "geojson"))
        self.assertEqual(r["esito"], "non conforme")
        self.assertTrue(any("rifiutata" in m for m in r["motivi"]))


# numero inventato: il SIREN 999999999 non passa il controllo di Luhn, quindi non è di nessuna impresa (29/12/2026: qui
# c'era un numero con la chiave giusta, e VIES lo dava valido)
RAPPR = {"nome": "Bosco SARL", "indirizzo": {"paese": "FR", "via": "Rue Haute 1", "cap": "21000", "citta": "Dijon"},
         "identificativi": [{"tipo": "eori", "valore": "FR00999999999"}]}


class TestRappresentante(unittest.TestCase):
    """29/12/2026: con REPRESENTATIVE_OPERATOR e nessun operatore rappresentato l'esito era «pronta» e il corpo valeva
    sull'XSD (lo schema lo dichiara facoltativo e scrive «Required when operatorRole is REPRESENTATIVE_OPERATOR»)."""

    def test_senza_rappresentato_non_e_pronta(self):
        o = senza(con(BASE, "REPRESENTATIVE_OPERATOR", "ruolo_operatore"), "eori")
        xml, r = costruisci(o)
        self.assertIsNone(xml)
        self.assertEqual(r["esito"], "non conforme")
        self.assertTrue(any("serve l'operatore rappresentato" in m for m in r["motivi"]), r)

    def test_con_rappresentato(self):
        o = con(senza(con(BASE, "REPRESENTATIVE_OPERATOR", "ruolo_operatore"), "eori"), RAPPR, "operatore_rappresentato")
        xml, r = costruisci(o)
        self.assertEqual(r["esito"], "pronta", r)
        self.assertEqual(r["avvertenza"], D.AVVERTENZA)             # in ogni «pronta»: non è una dichiarazione presentata
        figli = [e.tag.split("}")[1] for e in ET.fromstring(xml).iter() if e.tag.endswith("}statement")
                 for e in e]
        self.assertEqual(figli[figli.index("activityType") + 1], "representedOperator")      # l'ordine dell'XSD
        self.assertIn(b":identifierType>eori</", xml)
        self.assertIn(b"Bosco SARL", xml)

    def test_rifiuti(self):
        o = con(senza(con(BASE, "REPRESENTATIVE_OPERATOR", "ruolo_operatore"), "eori"), RAPPR, "operatore_rappresentato")
        vat = [{"tipo": "vat", "valore": "FR00999999999"}]
        for nome, caso, esito in (
                ("rappresentato senza il ruolo", con(BASE, RAPPR, "operatore_rappresentato"), "rifiutata"),
                ("EORI in radice col rappresentante", con(o, "IT123", "eori"), "rifiutata"),
                ("nessun identificativo", con(o, [], "operatore_rappresentato", "identificativi"), "rifiutata"),
                ("tipo ignoto", con(o, [{"tipo": "x", "valore": "1"}], "operatore_rappresentato", "identificativi"),
                 "rifiutata"),
                ("chiave ignota", con(o, 1, "operatore_rappresentato", "altro"), "rifiutata"),
                ("paese minuscolo", con(o, "fr", "operatore_rappresentato", "indirizzo", "paese"), "rifiutata"),
                ("IMPORT senza EORI del rappresentato", con(o, vat, "operatore_rappresentato", "identificativi"),
                 "non conforme"),
                ("DOMESTIC senza EORI", con(con(o, vat, "operatore_rappresentato", "identificativi"), "DOMESTIC",
                                            "attivita"), "pronta")):
            with self.subTest(nome):
                self.assertEqual(costruisci(caso)[1]["esito"], esito)


class TestAllegatoI(unittest.TestCase):
    """Codice HS e materia prima contro l'allegato I consolidato del 18/09/2026 (prima: solo «da 2 a 10 cifre»)."""

    def esito(self, materia, codice, giorno="2026-12-14"):
        o = con(con(BASE, materia, "merci", 0, "materia_prima"), codice, "merci", 0, "codice_hs")
        return D.controlla_e_costruisci(json.dumps(o), giorno)[1]

    def test_codice_di_altra_materia_non_conforme(self):
        r = self.esito("bovini", "4410")       # sul codice di prima era «pronta»
        self.assertEqual(r["esito"], "non conforme")
        self.assertIn("non è tra i prodotti interessati per bovini", r["motivi"][0])

    def test_voce_e_sottovoci(self):
        for codice in ("4410", "441011", "4410110010"):
            r = self.esito("legno", codice)
            self.assertEqual((r["esito"], r["allegato_I"]), ("pronta", [{"dove": "$.merci[0]", "voce": "4410",
                                                                          "ex": True}]), codice)
        self.assertEqual(self.esito("cacao", "1801")["allegato_I"][0]["ex"], False)

    def test_codice_piu_generico_della_voce(self):
        for materia, codice in (("legno", "44"), ("palma", "291619"), ("bovini", "0206")):
            r = self.esito(materia, codice)
            self.assertEqual(r["esito"], "non conforme", codice)
            self.assertIn("più generico", r["motivi"][0])

    def test_voci_tolte_dal_regolamento_delegato(self):
        for codice in ("4101", "4104", "4107"):           # cuoio e pelli: tolti dal reg. delegato (UE) 2026/2102
            self.assertEqual(self.esito("bovini", codice)["esito"], "non conforme", codice)

    def test_voci_dal_30_dicembre_2027(self):
        for materia, codice in (("caffe", "21011100"), ("bovini", "02062100"), ("palma", "34011100")):
            r = self.esito(materia, codice, "2027-12-29")
            self.assertEqual(r["esito"], "non conforme", codice)
            self.assertIn("si applica dal 2027-12-30", r["motivi"][0])
            self.assertEqual(self.esito(materia, codice, "2027-12-30")["esito"], "pronta", codice)

    def test_giorno_chiuso(self):
        for g in ("14/12/2026", "2026-1-1", 20261214, b"2026-12-14", "2026-13-45", "2027-02-30", "2026-12-14\n"):
            with self.assertRaises(ValueError):
                D.controlla_e_costruisci(json.dumps(BASE), g)

    def test_ritorno_carrello_rifiutato(self):
        # un lettore XML cambia U+000D in U+000A (XML 1.0 §2.11): il valore non arriverebbe com'è dichiarato
        self.assertEqual(costruisci(con(BASE, "Tavole\rdi quercia", "merci", 0, "descrizione"))[1]["esito"], "rifiutata")
        self.assertEqual(costruisci(con(BASE, "Tavole\ndi quercia", "merci", 0, "descrizione"))[1]["esito"], "pronta")

    def test_sei_cifre_valgono_la_voce_di_otto_con_00(self):
        # reg. (CEE) n. 2658/87, art. 3(1)(b): «00» alla settima e ottava cifra = sottovoce SA non suddivisa
        self.assertEqual(D.voce_allegato_I("caffe", "210111", "2027-12-30")[0]["codice"], "21011100")
        self.assertIn("si applica dal 2027-12-30", D.voce_allegato_I("caffe", "210111", "2027-12-29")[1])
        self.assertEqual(D.voce_allegato_I("palma", "120710", "2026-12-14")[0]["codice"], "12071000")
        for materia, codice in (("caffe", "2101"), ("caffe", "21011"), ("palma", "291619"), ("gomma", "401290"),
                                ("caffe", "2101110"), ("palma", "1518")):
            self.assertIn("più generico", D.voce_allegato_I(materia, codice, "2028-01-01")[1], codice)

    def test_tabella(self):
        with open(os.path.join(QUI, "..", "originwitness", "base", "allegato1_eudr.json"), encoding="utf-8") as fh:
            t = json.load(fh)
        v = t["voci"]
        self.assertEqual((len(v), sum(1 for x in v if x["dal"])), (93, 18))
        self.assertEqual({x["materia"] for x in v}, D.MATERIE)
        self.assertEqual(len({(x["materia"], x["codice"]) for x in v}), len(v))
        for x in v:
            self.assertEqual(set(x), {"materia", "codice", "ex", "dal"})
            self.assertRegex(x["codice"], r"^(?:[0-9]{2}){1,4}$")
            self.assertIn(x["dal"], (None, "2027-12-30"))
        self.assertEqual(t["atti_integrati"], ["32024R3234", "32025R2650", "32026R2102"])


class TestChiuso(unittest.TestCase):
    def test_chiavi_nuove_a_ogni_livello_rifiutate(self):
        livelli = [(), ("merci", 0), ("merci", 0, "specie", 0), ("merci", 0, "produttori", 0)]
        rnd = random.Random(20261129)
        n = 0
        for _ in range(150):
            for liv in livelli:
                o = copy.deepcopy(BASE)
                x = o
                for k in liv:
                    x = x[k]
                k = "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz_") for _ in range(rnd.randint(1, 10)))
                if k in x:
                    continue
                x[k] = rnd.choice([1, "x", None, [], {}])
                self.assertEqual(costruisci(o)[1]["esito"], "rifiutata", (liv, k))
                n += 1
        self.assertGreater(n, 550)

    def test_valori_sbagliati_rifiutati(self):
        casi = [("versione", "0.2"), ("ruolo_operatore", "BOSS"), ("attivita", "TRANSIT"), ("operatore_ue", "si"),
                ("paese_attivita", "US"), ("riferimento_interno", "x" * 51), ("merci", []),
                ("dds_citate", [{"numero_riferimento": "x" * 15}])]
        for k, v in casi:
            self.assertEqual(costruisci(con(BASE, v, k))[1]["esito"], "rifiutata", k)
        casi_merce = [("materia_prima", "tabacco"), ("descrizione", "x" * 151), ("descrizione", "\x01"),
                      ("codice_hs", "44a0"), ("codice_hs", "4"), ("massa_netta_kg", 200), ("massa_netta_kg", "-1"),
                      ("massa_netta_kg", "0"), ("massa_netta_kg", "1.1234567"), ("qualificatore_unita", "M")]
        for k, v in casi_merce:
            self.assertEqual(costruisci(con(BASE, v, "merci", 0, k))[1]["esito"], "rifiutata", k)
        for k, v in (("paese", "fr"), ("geojson", {"type": "Point"}), ("nome", 3)):
            self.assertEqual(costruisci(con(BASE, v, "merci", 0, "produttori", 0, k))[1]["esito"], "rifiutata", k)

    def test_contenitori_al_posto_di_ogni_valore(self):
        # lista, oggetto, lista di oggetti al posto di ogni valore, a ogni livello: sempre «rifiutata» o un esito,
        # mai un'eccezione diversa da Rifiuto (prima della correzione: TypeError su paese_attivita e materia_prima)
        def percorsi(o, p=()):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield p + (k,)
                    yield from percorsi(v, p + (k,))
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    yield p + (i,)
                    yield from percorsi(v, p + (i,))
        visti = 0
        for per in percorsi(BASE):
            for v in ([], {}, [{}], ["x"], {"a": []}):
                try:
                    esito = costruisci(con(BASE, v, *per))[1]["esito"]
                except D.Rifiuto:
                    esito = "rifiutata"
                self.assertIn(esito, ("rifiutata", "non conforme", "pronta"), (per, v))
                visti += 1
        self.assertGreater(visti, 100)

    def test_chiave_doppia_in_una_dichiarazione_completa(self):
        t = json.dumps(BASE)
        self.assertEqual(D.controlla_e_costruisci(t)[1]["esito"], "pronta")
        doppia = t.replace('"attivita": "IMPORT"', '"attivita": "IMPORT", "attivita": "IMPORT"', 1)
        self.assertNotEqual(doppia, t)
        self.assertEqual(D.controlla_e_costruisci(doppia)[1]["esito"], "rifiutata")

    def test_json_stretto(self):
        for t in ('{"versione":"0.1","versione":"0.1"}', '{"x":NaN}', "", "[", b"\xff\xfe"):
            self.assertEqual(D.controlla_e_costruisci(t)[1]["esito"], "rifiutata", t)
        D.leggi("[" * 64 + "]" * 64)                      # il tetto è 64 livelli su ogni Python
        with self.assertRaisesRegex(D.Rifiuto, "too_deep"):
            D.leggi("[" * 65 + "]" * 65)


@unittest.skipUnless(os.environ.get("ORIGINWITNESS_XSD_DDS_V4"), "ORIGINWITNESS_XSD_DDS_V4 non impostata: XSD ufficiali non scaricati")
class TestXSD(unittest.TestCase):
    def setUp(self):
        try:
            import lxml  # noqa: F401
        except ImportError:
            self.skipTest("lxml non installato")
        self.cartella = os.environ["ORIGINWITNESS_XSD_DDS_V4"]
        self.impronte = json.load(open(os.path.join(QUI, "..", "norme", "stato.json")))["traces_dds_v4"]

    def test_valida_sull_xsd_ufficiale(self):
        for o in (BASE, con(con(BASE, [], "merci", 0, "produttori"), [{"numero_riferimento": "26ITABC1234567"}],
                                "dds_citate"), senza(senza(BASE, "paese_attivita"), "paese_frontiera")):
            xml, r = costruisci(o)
            self.assertEqual(D.valida_xsd(xml, self.cartella, self.impronte)["esito"], "valida", r)

    def test_due_validazioni_insieme(self):
        """gli schemi riscritti per la lettura stavano in una cartella comune: due processi insieme ne leggevano uno a metà"""
        import shutil
        import tempfile
        xml, _ = costruisci(BASE)
        with tempfile.TemporaryDirectory() as d:
            for n in self.impronte:
                if n.startswith("xsd="):
                    shutil.copy(os.path.join(self.cartella, n + ".xsd"), d)
            prima = sorted(os.listdir(d))
            self.assertEqual(D.valida_xsd(xml, d, self.impronte)["esito"], "valida")
            self.assertEqual(sorted(os.listdir(d)), prima)

    def test_rappresentante_valido_sull_xsd(self):
        xml, r = costruisci(con(senza(con(BASE, "REPRESENTATIVE_OPERATOR", "ruolo_operatore"), "eori"), RAPPR,
                                "operatore_rappresentato"))
        self.assertEqual(r["esito"], "pronta", r)
        self.assertEqual(D.valida_xsd(xml, self.cartella, self.impronte)["esito"], "valida")

    def test_controllo_positivo_xml_rotto_non_valido(self):
        xml, _ = costruisci(BASE)
        rotto = xml.replace(b"<dds:activityType>IMPORT</dds:activityType>", b"")
        self.assertNotEqual(rotto, xml)
        self.assertEqual(D.valida_xsd(rotto, self.cartella, self.impronte)["esito"], "non valida")

    def test_generativo_pronta_vuol_dire_valida(self):
        """Ogni dichiarazione che il costruttore dice «pronta» vale sull'XSD ufficiale; e di ogni documento valido, un
        elemento tolto, rinominato, doppio o in piu' e' giudicato dall'XSD, con i rifiuti contati."""
        rnd, pronte, tolti, rifiutati = random.Random(29), 0, 0, 0
        for _ in range(400):
            o = copy.deepcopy(BASE)
            for _ in range(rnd.randint(1, 3)):
                nodi = []

                def giro(x):
                    for k in (list(x) if isinstance(x, dict) else range(len(x)) if isinstance(x, list) else ()):
                        nodi.append((x, k))
                        giro(x[k])
                giro(o)
                x, k = rnd.choice(nodi)
                come = rnd.randrange(4)
                if come == 0:
                    del x[k]
                elif come == 1 and isinstance(x, list):
                    x.append(copy.deepcopy(x[k]))
                else:
                    x[k] = rnd.choice(["", "0", "1", "FR", "DE", "legno", "x" * 300, "\u00e9 & <a>", "4407", "12.5",
                                       "1e3", True, None, 3, [], {}])
            xml, r = costruisci(o)
            if r["esito"] == "pronta":
                pronte += 1
                self.assertEqual(D.valida_xsd(xml, self.cartella, self.impronte)["esito"], "valida", (o, r))
        self.assertGreater(pronte, 20)
        xml, _ = costruisci(con(BASE, "10", "merci", 0, "percentuale_stima"))
        self.assertEqual(D.valida_xsd(xml, self.cartella, self.impronte)["esito"], "valida")
        quanti = len(list(ET.fromstring(xml).iter()))
        for i in range(1, quanti):
            for come in ("tolto", "rinominato", "estraneo"):
                radice = ET.fromstring(xml)
                e = list(radice.iter())[i]
                if come == "tolto":
                    next(p for p in radice.iter() if e in list(p)).remove(e)
                elif come == "rinominato":
                    e.tag += "X"
                else:
                    ET.SubElement(e, "{urn:x}estraneo").text = "1"
                buono = D.valida_xsd(ET.tostring(radice), self.cartella, self.impronte)["esito"] == "valida"
                if come != "tolto":
                    self.assertFalse(buono, (come, e.tag))
                tolti += come == "tolto"
                rifiutati += come == "tolto" and not buono
        self.assertGreater(rifiutati, tolti // 3)             # gli altri sono elementi facoltativi dell'XSD

    def test_impronta_diversa_ferma(self):
        xml, _ = costruisci(BASE)
        imp = dict(self.impronte, **{"xsd=4": "0" * 64})
        self.assertEqual(D.valida_xsd(xml, self.cartella, imp)["esito"], "fermata")

    def test_geojson_grande_e_xml_malformato(self):
        # 14/12/2026: un GeoJSON di 8 MB (sotto il tetto di 25 MB) è un nodo di testo oltre i 10 MB di libxml2:
        # valida_xsd usciva con XMLSyntaxError invece dell'esito
        grande = GEO.replace("Lotto 1", "L" * (8 * 1024 * 1024))
        xml, r = costruisci(con(BASE, grande, "merci", 0, "produttori", 0, "geojson"))
        self.assertEqual(r["esito"], "pronta", r["motivi"])
        self.assertEqual(D.valida_xsd(xml, self.cartella, self.impronte)["esito"], "valida")
        for rotto in (b"<a>", b"", b"non xml", xml[:-5]):
            self.assertEqual(D.valida_xsd(rotto, self.cartella, self.impronte)["esito"], "non valida", rotto[:10])
        bomba = (b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "' + b"y" * 1000 + b'">]><a>&x;</a>')
        self.assertEqual(D.valida_xsd(bomba, self.cartella, self.impronte)["esito"], "non valida")



class TestSabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026."""

    def test_paese_della_dds_e_paese_del_file(self):
        # la DDS dice un paese, il GeoJSON un altro (e le coordinate sono coerenti con quello del file): prima «pronta»
        o = con(BASE, "BE", "merci", 0, "produttori", 0, "paese")
        xml, rap = costruisci(o)
        self.assertEqual((xml, rap["esito"]), (None, "non conforme"))
        self.assertIn("ProducerCountry ['FR']", rap["motivi"][0])
        self.assertEqual(costruisci(BASE)[1]["esito"], "pronta")                       # stesso paese
        senza_paese = GEO.replace(',"ProducerCountry":"FR"', "")
        self.assertEqual(costruisci(con(BASE, senza_paese, "merci", 0, "produttori", 0, "geojson"))[1]["esito"], "pronta")

    def test_eori_controllato_anche_quando_non_serve(self):
        dom = dict(BASE, attivita="DOMESTIC")
        for v in ([1, 2], 12345, "it123", "", None, {"x": 1}):                         # prima: «pronta»
            self.assertEqual(costruisci(dict(dom, eori=v))[1]["esito"], "rifiutata", repr(v))
        self.assertEqual(costruisci(dom)[1]["esito"], "pronta")
        self.assertEqual(costruisci({k: v for k, v in BASE.items() if k != "eori"})[1]["esito"], "non conforme")

    def test_percentuale_di_stima(self):
        """Allegato II, punto 2: fuori da import ed export la massa netta vuole la stima percentuale, o volume o unità."""
        dom = con(dict(BASE, attivita="DOMESTIC"), "10", "merci", 0, "percentuale_stima")
        xml, rap = costruisci(dom)
        self.assertEqual(rap["esito"], "pronta", rap)
        self.assertIn(b"goodsMeasure><eudrCommon:percentageEstimationOrDeviation>10</eudrCommon:percentageEstimationOrDeviation>"
                      b"<eudrCommon:netWeight>", xml)
        solo_kg = senza(senza(dict(BASE, attivita="DOMESTIC"), "merci", 0, "unita_supplementare"),
                        "merci", 0, "qualificatore_unita")
        rap = costruisci(solo_kg)[1]
        self.assertEqual((rap["esito"], len(rap["motivi"])), ("non conforme", 1))                         # prima: «pronta»
        self.assertIn("allegato II, punto 2", rap["motivi"][0])
        self.assertEqual(costruisci(con(solo_kg, "0.5", "merci", 0, "percentuale_stima"))[1]["esito"], "pronta")
        self.assertEqual(costruisci(dict(solo_kg, attivita="IMPORT"))[1]["esito"], "pronta")              # non la chiede
        for v in ("100.001", "1.2345", "-1", "", 10, None):
            self.assertEqual(costruisci(con(dom, v, "merci", 0, "percentuale_stima"))[1]["esito"], "rifiutata", repr(v))
        imp = costruisci(con(BASE, "10", "merci", 0, "percentuale_stima"))[1]
        self.assertEqual(imp["esito"], "pronta")
        self.assertIn("percentuale di stima con IMPORT", imp["da_verificare_nel_sistema"][-1])

    def test_caratteri_che_xml_non_ammette(self):
        for c in ("\ufffe", "\uffff"):                                                 # prima: ParseError non gestito
            xml, rap = costruisci(dict(BASE, commento=f"a{c}b"))
            self.assertEqual((xml, rap["esito"]), (None, "rifiutata"), repr(c))
        self.assertEqual(costruisci(dict(BASE, commento="a\ufffdb"))[1]["esito"], "pronta")
        for c, esito in (("\ud800", "rifiutata"), ("\udfff", "rifiutata"), ("\ud7ff", "pronta"), ("\ue000", "pronta")):
            self.assertEqual(costruisci(dict(BASE, commento=f"a{c}b"))[1]["esito"], esito, repr(c))   # i bordi dei surrogati


class TestNormaInVigore(unittest.TestCase):
    """Tre casi che il 29/12/2026 davano «pronta» senza dire niente. Norma letta quel giorno: reg. (UE) 2023/1115, testo
    consolidato del 18/09/2026 (art. 38, allegato II); reg. di esecuzione (UE) 2015/2447, allegato 12-01 (EORI)."""

    def test_eori_di_uno_stato_membro(self):
        for v in ("ZZ12345678901", "GB123456789000", "EL123456789", "US1", "XK1"):      # mai assegnati dall'Unione
            r = costruisci(con(BASE, v, "eori"))[1]
            self.assertEqual((r["esito"], "Stato membro" in r["motivi"][0]), ("rifiutata", True), v)
        for v in ("IT12345678901", "GR123456789", "XI123456789000", "FR1"):
            self.assertEqual(costruisci(con(BASE, v, "eori"))[1]["esito"], "pronta", v)
        o = con(senza(con(BASE, "REPRESENTATIVE_OPERATOR", "ruolo_operatore"), "eori"), RAPPR, "operatore_rappresentato")
        self.assertEqual(costruisci(o)[1]["esito"], "pronta")
        r = costruisci(con(o, [{"tipo": "eori", "valore": "ZZ1"}], "operatore_rappresentato", "identificativi"))[1]
        self.assertEqual((r["esito"], "Stato membro" in r["motivi"][0]), ("rifiutata", True))

    def test_percentuale_senza_massa_netta(self):
        dom = con(senza(BASE, "eori"), "DOMESTIC", "attivita")
        muta = costruisci(senza(dom, "merci", 0, "massa_netta_kg"))[1]                 # né l'una né l'altra: niente da dire
        self.assertFalse([a for a in muta["avvisi"] if "percentuale" in a])
        o = con(senza(dom, "merci", 0, "massa_netta_kg"), "10", "merci", 0, "percentuale_stima")
        xml, r = D.controlla_e_costruisci(json.dumps(o), giorno="2027-01-15")   # l'XSD la ammette: non è un rifiuto, ma si dice
        self.assertEqual((r["esito"], len(r["avvisi"])), ("pronta", 1), r)
        self.assertIn("percentuale di stima senza massa netta", r["avvisi"][0])
        self.assertIn(b"percentageEstimationOrDeviation>10<", xml)
        con_massa = json.dumps(con(dom, "10", "merci", 0, "percentuale_stima"))
        self.assertEqual(D.controlla_e_costruisci(con_massa, giorno="2027-01-15")[1]["avvisi"], [])     # con la massa: niente

    def test_giorno(self):
        t = json.dumps(BASE)
        for g in ("2026-09-17", "2025-12-30", "2024-01-01"):        # l'allegato I di quel giorno era un altro
            with self.assertRaisesRegex(ValueError, "2026-09-18"):
                D.controlla_e_costruisci(t, giorno=g)
        for g in ("2026-09-18", "2026-12-29"):                      # si può preparare, ma non è ancora un obbligo
            r = D.controlla_e_costruisci(t, giorno=g)[1]
            self.assertEqual((r["esito"], len(r["avvisi"])), ("pronta", 1), g)
            self.assertIn("art. 38", r["avvisi"][0])
        for g in ("2026-12-30", "2027-07-01"):
            self.assertEqual(D.controlla_e_costruisci(t, giorno=g)[1]["avvisi"], [], g)

    def test_tetti_della_dichiarazione_prima_del_lavoro(self):
        from unittest import mock
        prod = BASE["merci"][0]["produttori"][0]
        o = con(BASE, [prod] * 3, "merci", 0, "produttori")
        chiamate = []
        vero = D.geo.controlla
        with mock.patch.object(D.geo, "controlla", lambda *a, **k: chiamate.append(k) or vero(*a, **k)):
            self.assertEqual(costruisci(o)[1]["esito"], "pronta")
            self.assertEqual(len(chiamate), 3)
            self.assertTrue(all(k["confronti"] is chiamate[0]["confronti"] for k in chiamate))    # un conto solo
            self.assertGreater(chiamate[0]["confronti"][0], 0)
            del chiamate[:]
            with mock.patch.object(D, "MAX_PRODUTTORI_DDS", 2):
                r = costruisci(o)[1]
            self.assertEqual((r["esito"], len(chiamate)), ("non conforme", 0), r["motivi"])      # oltre il tetto non si analizza
            del chiamate[:]
            with mock.patch.object(D, "MAX_GEO_BYTE", len(GEO) + 1):
                r = costruisci(o)[1]
            self.assertEqual((r["esito"], len(chiamate)), ("non conforme", 1), r["motivi"])
            for tetto, valore in (("MAX_PRODUTTORI_DDS", 3), ("MAX_GEO_BYTE", 3 * len(GEO.encode()))):          # il tetto esatto passa
                with mock.patch.object(D, tetto, valore):
                    self.assertEqual(costruisci(o)[1]["esito"], "pronta", tetto)
        # le coppie di lati si sommano su tutti i file della dichiarazione
        pettine = [[f"{10 + i % 2}.000001", f"{48 + i * 1e-5 + 1e-6:.6f}"] for i in range(40)]
        pettine += [["12.000001", "48.001001"], ["12.000001", "47.999001"], pettine[0]]
        g = ('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{},"geometry":{"type":"Polygon",'
             '"coordinates":[[%s]]}}]}' % ",".join(f"[{x},{y}]" for x, y in pettine))
        o = con(BASE, [dict(prod, geojson=g)] * 3, "merci", 0, "produttori")
        with mock.patch.object(D.geo, "MAX_CONFRONTI_FILE", 2000):                 # ognuno circa 860 coppie
            r = costruisci(o)[1]
            self.assertEqual(r["esito"], "non conforme")
            self.assertEqual([x["esito"] for x in r["geolocalizzazione"]], ["conforme", "conforme", "rifiutato"])
            self.assertIn("in tutto", r["motivi"][0])
            self.assertEqual(costruisci(con(BASE, [dict(prod, geojson=g)] * 2, "merci", 0, "produttori"))[1]["esito"], "pronta")
        conto = [0]
        D.geo.controlla(g, paese=prod["paese"], confronti=conto)
        for tetto, esito in ((conto[0], "pronta"), (conto[0] - 1, "non conforme")):
            with mock.patch.object(D.geo, "MAX_CONFRONTI_FILE", tetto):
                self.assertEqual(costruisci(con(BASE, [dict(prod, geojson=g)], "merci", 0, "produttori"))[1]["esito"], esito)


if __name__ == "__main__":
    unittest.main()
