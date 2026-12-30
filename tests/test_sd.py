"""Test di originwitness/bilancio/sd.py. La validazione sull'XSD ufficiale gira se ORIGINWITNESS_XSD_SD_V4 indica la cartella
scaricata con norme/scarica_xsd.py traces_sd_v4 <cartella> e lxml è installato; altrimenti quei test si saltano."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import base64, copy, json, os, random, sys, unittest
import xml.etree.ElementTree as ET

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.bilancio import sd as SD  # noqa: E402

GEO = ('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"ProductionPlace":"Lotto 1",'
       '"ProducerCountry":"FR"},"geometry":{"type":"Polygon","coordinates":[[[2.350000,48.850000],[2.351000,48.850000],'
       '[2.351000,48.851000],[2.350000,48.851000],[2.350000,48.850000]]]}}]}')
BASE = {"versione": "0.1", "ruolo_operatore": "MICRO_OPERATOR", "attivita": "DOMESTIC",
        "geolocalizzazione_riservata": False, "paese_attivita": "FR",
        "merci": [{"descrizione": "Tavole di quercia", "codice_hs": "4407", "massa_netta_kg": "12000",
                   "percentuale_stima": "10",
                   "produttori": [{"paese": "FR", "nome": "Bosco", "geojson": GEO},
                                  {"paese": "FR", "indirizzi": [{"via": "Rue de l'Église 4", "cap": "21000",
                                                                 "citta": "Dijon"}]},
                                  {"paese": "FR", "catastali": ["21231000AB0012"]}]}]}
# numero inventato: il SIREN 999999999 non passa il controllo di Luhn, quindi non è di nessuna impresa (29/12/2026: qui
# c'era un numero con la chiave giusta, e VIES lo dava valido)
RAPPR = {"nome": "Bosco SARL", "indirizzo": {"paese": "FR", "via": "Rue Haute 1", "cap": "21000", "citta": "Dijon"},
         "identificativi": [{"tipo": "vat", "valore": "FR00999999999"}]}


def costruisci(o, giorno="2026-12-14"):
    return SD.controlla_e_costruisci(json.dumps(o), giorno)


def con(o, valore, *percorso):
    o = copy.deepcopy(o)
    x = o
    for k in percorso[:-1]:
        x = x[k]
    x[percorso[-1]] = valore
    return o


def senza(o, *percorso):
    o = copy.deepcopy(o)
    x = o
    for k in percorso[:-1]:
        x = x[k]
    del x[percorso[-1]]
    return o


class TestRegole(unittest.TestCase):
    def test_pronta_con_le_tre_localizzazioni(self):
        xml, r = costruisci(BASE)
        self.assertEqual(r["esito"], "pronta", r["motivi"])
        self.assertEqual(r["allegato_I"], [{"dove": "$.merci[0]", "materia": "legno", "voce": "4407", "ex": True}])
        t = ET.fromstring(xml)
        n = {"sd": SD.NS_SD, "c": SD.NS_COM}
        self.assertEqual(t.find("sd:statement/sd:internalReferenceNumber", n).text, None)    # obbligatorio, vuoto
        luoghi = [list(p)[0].tag.split("}")[1] for p in t.iterfind(".//sd:producerLocation", n)]
        self.assertEqual(luoghi, ["geometryGeojson", "postalAddress", "cadastralIdentifier"])
        self.assertEqual(base64.b64decode(t.find(".//sd:geometryGeojson", n).text).decode(), GEO)

    def test_paese_non_a_basso_rischio(self):
        o = con(senza(BASE, "merci", 0, "produttori", 0), "IT", "merci", 0, "produttori", 0, "paese")
        o = con(o, "IT", "merci", 0, "produttori", 1, "paese")
        self.assertEqual(costruisci(o)[1]["esito"], "pronta")              # IT è a basso rischio
        o = con(o, "BR", "merci", 0, "produttori", 0, "paese")
        r = costruisci(o)[1]
        self.assertEqual(r["esito"], "non conforme")
        self.assertTrue(any("BR: non è a basso rischio" in m for m in r["motivi"]))
        self.assertTrue(any("produce nel solo paese" in m for m in r["motivi"]))

    def test_codice_hs_contro_allegato_I(self):
        for codice, atteso in (("4407", "pronta"), ("44", "non conforme"), ("9999", "non conforme"),
                               ("4101", "non conforme")):
            self.assertEqual(costruisci(con(BASE, codice, "merci", 0, "codice_hs"))[1]["esito"], atteso, codice)
        o = con(con(BASE, "21011100", "merci", 0, "codice_hs"), [{"paese": "FR", "catastali": ["X1"]}],
                "merci", 0, "produttori")
        self.assertIn("si applica dal 2027-12-30", costruisci(o, "2027-12-29")[1]["motivi"][0])
        r = costruisci(o, "2027-12-30")[1]
        self.assertEqual((r["esito"], r["allegato_I"][0]["materia"]), ("pronta", "caffe"))

    def test_codice_in_due_materie_non_conforme(self):
        # oggi nessuna voce dell'allegato I sta sotto un'altra materia; una tabella futura potrebbe averne
        from unittest import mock
        from originwitness.bilancio import dds
        dds.voce_allegato_I("legno", "4407", "2026-12-14")                 # carica la tabella vera
        doppia = dds._ALLEGATO + [{"materia": "palma", "codice": "4407", "ex": True, "dal": None}]
        with mock.patch.object(dds, "_ALLEGATO", doppia):
            r = costruisci(BASE)[1]
        self.assertEqual(r["esito"], "non conforme")
        self.assertIn("più materie prime ['legno', 'palma']", r["motivi"][0])

    def test_import_vuole_eori_e_massa(self):
        o = con(BASE, "IMPORT", "attivita")
        self.assertTrue(any("EORI" in m for m in costruisci(o)[1]["motivi"]))
        o = con(senza(con(o, "FR123", "eori"), "merci", 0, "massa_netta_kg"), "5", "merci", 0, "unita_supplementare")
        o = con(o, "MTQ", "merci", 0, "qualificatore_unita")
        r = costruisci(o)[1]
        self.assertEqual(r["esito"], "non conforme")
        self.assertTrue(any("massa netta" in m for m in r["motivi"]))

    def test_rappresentante(self):
        o = con(BASE, "REPRESENTATIVE_MSPO", "ruolo_operatore")
        self.assertTrue(any("operatore rappresentato" in m for m in costruisci(o)[1]["motivi"]))
        xml, r = costruisci(con(o, RAPPR, "operatore_rappresentato"))
        self.assertEqual(r["esito"], "pronta", r["motivi"])
        self.assertIn(b"<eudrCommon:operatorName>Bosco SARL</eudrCommon:operatorName>", xml)
        self.assertEqual(costruisci(con(BASE, RAPPR, "operatore_rappresentato"))[1]["esito"], "rifiutata")
        self.assertEqual(costruisci(con(o, con(RAPPR, [], "identificativi"), "operatore_rappresentato"))[1]["esito"],
                         "rifiutata")

    def test_citate_senza_produttori(self):
        o = senza(BASE, "merci", 0, "produttori")
        self.assertEqual(costruisci(o)[1]["esito"], "non conforme")
        self.assertEqual(costruisci(con(o, [{"numero_riferimento": "S26BECB39D2GRX"}], "sd_citate"))[1]["esito"],
                         "pronta")
        # l'esempio ufficiale «S26BELSCV861ZVV» ha 15 caratteri: ReferenceNumberType ne ammette 14
        self.assertEqual(costruisci(con(o, [{"numero_riferimento": "S26BELSCV861ZVV"}], "sd_citate"))[1]["esito"],
                         "rifiutata")

    def test_bovini_senza_poligono(self):
        punto = ('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"Area":10},'
                 '"geometry":{"type":"Point","coordinates":[2.35,48.85]}}]}')
        o = con(BASE, [{"paese": "FR", "geojson": punto}], "merci", 0, "produttori")
        self.assertEqual(costruisci(o)[1]["esito"], "non conforme")                       # legno: oltre 4 ha
        self.assertEqual(costruisci(con(o, "0201", "merci", 0, "codice_hs"))[1]["esito"], "pronta")  # bovini

    def test_giorno_chiuso(self):
        for g in ("14/12/2026", 20261214, None.__class__, "2026-13-45", "2027-02-30", "2026-12-14\n"):
            with self.assertRaises(ValueError):
                SD.controlla_e_costruisci(json.dumps(BASE), g)

    def test_eori_del_rappresentato(self):
        # 14/12/2026: «eori» in radice non entra nell'XML; con il rappresentante l'EORI è un suo identificativo
        o = con(con(con(BASE, "REPRESENTATIVE_MSPO", "ruolo_operatore"), RAPPR, "operatore_rappresentato"),
                "EXPORT", "attivita")
        r = costruisci(o)[1]
        self.assertEqual(r["esito"], "non conforme")
        self.assertTrue(any("identificativi dell'operatore rappresentato serve un EORI" in m for m in r["motivi"]))
        self.assertEqual(costruisci(con(o, "FR123", "eori"))[1]["esito"], "rifiutata")
        ids = RAPPR["identificativi"] + [{"tipo": "eori", "valore": "FR123"}]
        xml, r = costruisci(con(o, ids, "operatore_rappresentato", "identificativi"))
        self.assertEqual(r["esito"], "pronta", r["motivi"])
        self.assertIn(b"<eudrCommon:identifierType>eori</eudrCommon:identifierType><eudrCommon:identifierValue>FR123<",
                      xml)
        for v in ("fr123", "FR", "FR" + "1" * 16, "non un eori"):
            ids = [{"tipo": "eori", "valore": v}]
            self.assertEqual(costruisci(con(o, ids, "operatore_rappresentato", "identificativi"))[1]["esito"],
                             "rifiutata", v)
        self.assertEqual(costruisci(con(o, "DOMESTIC", "attivita"))[1]["esito"], "pronta")       # senza EORI
        self.assertTrue(any("serve un EORI" in m for m in costruisci(con(o, "IMPORT", "attivita"))[1]["motivi"]))
        for att in ("IMPORT", "EXPORT"):                # MICRO_OPERATOR: l'EORI dichiarato in radice, per entrambe
            m = con(BASE, att, "attivita")
            self.assertTrue(any("serve un EORI" in x for x in costruisci(m)[1]["motivi"]), att)
            self.assertEqual(costruisci(con(m, "FR123", "eori"))[1]["esito"], "pronta", att)
            self.assertTrue(any("massa netta" in x for x in costruisci(senza(con(con(con(
                m, "FR123", "eori"), "5", "merci", 0, "unita_supplementare"), "MTQ", "merci", 0,
                "qualificatore_unita"), "merci", 0, "massa_netta_kg"))[1]["motivi"]), att)

    def test_sede_del_rappresentato(self):
        o = con(con(BASE, "REPRESENTATIVE_MSPO", "ruolo_operatore"), RAPPR, "operatore_rappresentato")
        r = costruisci(con(o, "IT", "operatore_rappresentato", "indirizzo", "paese"))[1]       # produce in FR
        self.assertEqual(r["esito"], "non conforme")
        self.assertTrue(any("stabilito in IT, produzione in ['FR']" in m for m in r["motivi"]))
        solo = con(senza(o, "merci", 0, "produttori"), [{"numero_riferimento": "S1"}], "sd_citate")
        self.assertEqual(costruisci(solo)[1]["esito"], "pronta")
        r = costruisci(con(solo, "BR", "operatore_rappresentato", "indirizzo", "paese"))[1]
        self.assertTrue(any("stabilito in BR: non è un paese a basso rischio" in m for m in r["motivi"]))
        self.assertEqual(costruisci(con(solo, "XX", "operatore_rappresentato", "indirizzo", "paese"))[1]["esito"],
                         "rifiutata")

    def test_quantita(self):
        senza_massa = senza(BASE, "merci", 0, "massa_netta_kg")
        self.assertTrue(any("almeno una quantità" in m for m in costruisci(senza_massa)[1]["motivi"]))
        solo_unita = con(senza_massa, "5", "merci", 0, "unita_supplementare")
        self.assertTrue(any("vanno insieme" in m for m in costruisci(solo_unita)[1]["motivi"]))
        self.assertTrue(any("vanno insieme" in m for m in costruisci(con(BASE, "MTQ", "merci", 0,
                                                                         "qualificatore_unita"))[1]["motivi"]))
        xml, r = costruisci(con(solo_unita, "MTQ", "merci", 0, "qualificatore_unita"))
        self.assertEqual(r["esito"], "pronta", r["motivi"])
        self.assertIn(b"<eudrCommon:goodsMeasure><eudrCommon:percentageEstimationOrDeviation>10</eudrCommon:"
                      b"percentageEstimationOrDeviation><eudrCommon:supplementaryUnit>5</eudrCommon:supplementaryUnit>"
                      b"<eudrCommon:supplementaryUnitQualifier>MTQ</eudrCommon:supplementaryUnitQualifier>", xml)

    def test_corpo_scritto(self):
        o = con(BASE, [BASE["merci"][0], dict(BASE["merci"][0], descrizione="Seconda")], "merci")
        for riservata in (True, False):
            t = ET.fromstring(costruisci(con(o, riservata, "geolocalizzazione_riservata"))[0])
            n = {"sd": SD.NS_SD}
            self.assertEqual(t.find("sd:statement/sd:geoLocationConfidential", n).text, str(riservata).lower())
            self.assertEqual([e.text for e in t.iterfind(".//sd:commodities/sd:position", n)], ["1", "2"])
            self.assertEqual([e.text for e in t.iterfind(".//sd:producerPosition", n)], ["1", "2", "3"] * 2)

    def test_paese_del_geojson_diverso(self):
        o = con(BASE, GEO.replace('"FR"', '"DE"'), "merci", 0, "produttori", 0, "geojson")
        r = costruisci(o)[1]
        self.assertEqual(r["esito"], "non conforme")
        self.assertTrue(any("ProducerCountry ['DE']" in m for m in r["motivi"]), r["motivi"])

    def test_limiti_dell_xsd(self):
        """Ogni lunghezza e ogni numero di elementi: il massimo passa, uno in più è rifiutato."""
        rap = con(con(BASE, "REPRESENTATIVE_MSPO", "ruolo_operatore"), RAPPR, "operatore_rappresentato")
        ind = ("merci", 0, "produttori", 1, "indirizzi", 0)
        testi = [(BASE, ("merci", 0, "descrizione"), 150), (BASE, ("merci", 0, "produttori", 0, "nome"), 500),
                 (BASE, ind + ("via",), 300), (BASE, ind + ("cap",), 80), (BASE, ind + ("citta",), 200),
                 (BASE, ("merci", 0, "produttori", 2, "catastali", 0), 80), (BASE, ("commento",), 2000),
                 (BASE, ("riferimento_interno",), 50), (rap, ("operatore_rappresentato", "nome"), 200),
                 (rap, ("operatore_rappresentato", "identificativi", 0, "valore"), 80),
                 (rap, ("operatore_rappresentato", "indirizzo", "via"), 300),
                 (rap, ("operatore_rappresentato", "indirizzo", "cap"), 80),
                 (rap, ("operatore_rappresentato", "indirizzo", "citta"), 200)]
        for o, dove, n in testi:
            self.assertEqual(costruisci(con(o, "x" * n, *dove))[1]["esito"], "pronta", dove)
            self.assertEqual(costruisci(con(o, "x" * (n + 1), *dove))[1]["esito"], "rifiutata", dove)
        cat = {"paese": "FR", "catastali": ["A"]}
        elenchi = [(BASE, ("merci",), BASE["merci"][0], 200), (BASE, ("merci", 0, "produttori"), cat, 1000),
                   (BASE, ("merci", 0, "produttori", 2, "catastali"), "A", 100),
                   (BASE, ind[:-1], BASE["merci"][0]["produttori"][1]["indirizzi"][0], 100),
                   (BASE, ("sd_citate",), {"numero_riferimento": "S1"}, 2000),
                   (rap, ("operatore_rappresentato", "identificativi"), RAPPR["identificativi"][0], 12)]
        for o, dove, x, n in elenchi:
            self.assertEqual(costruisci(con(o, [x] * n, *dove))[1]["esito"], "pronta", dove)
            self.assertEqual(costruisci(con(o, [x] * (n + 1), *dove))[1]["esito"], "rifiutata", dove)
        cit = lambda v: costruisci(con(BASE, [{"numero_riferimento": v}], "sd_citate"))[1]["esito"]   # noqa: E731
        self.assertEqual((cit("x" * 14), cit("x" * 15)), ("pronta", "rifiutata"))
        forme = [(("eori",), "FR" + "1" * 15, "FR" + "1" * 16), (("merci", 0, "percentuale_stima"), "99.999", "9.9999"),
                 (("merci", 0, "percentuale_stima"), "100.000", "100.001")]
        for dove, buono, cattivo in forme:
            self.assertEqual(costruisci(con(BASE, buono, *dove))[1]["esito"], "pronta", dove)
            self.assertEqual(costruisci(con(BASE, cattivo, *dove))[1]["esito"], "rifiutata", dove)
        u = con(BASE, "5", "merci", 0, "unita_supplementare")
        for q, atteso in (("MTQ", "pronta"), ("1234", "pronta"), ("AB", "rifiutata"), ("ABCDE", "rifiutata")):
            self.assertEqual(costruisci(con(u, q, "merci", 0, "qualificatore_unita"))[1]["esito"], atteso, q)
        self.assertEqual(costruisci(con(rap, "EORI", "operatore_rappresentato", "identificativi", 0, "tipo"))[1][
            "esito"], "rifiutata")

    def test_ritorno_carrello_rifiutato(self):
        # un lettore XML cambia U+000D in U+000A (XML 1.0 §2.11): il valore non arriverebbe com'è dichiarato
        self.assertEqual(costruisci(con(BASE, "Rue\r4", "merci", 0, "produttori", 1, "indirizzi", 0, "via"))[1][
            "esito"], "rifiutata")
        xml, r = costruisci(con(BASE, "Rue\n4", "merci", 0, "produttori", 1, "indirizzi", 0, "via"))
        self.assertEqual(ET.fromstring(xml).find(f".//{{{SD.NS_SD}}}producerStreet").text, "Rue\n4")

    def test_da_verificare_dice_i_tetti_non_applicati(self):
        r = costruisci(BASE)[1]
        self.assertTrue(any("10 000 produttori e 25 MB" in x for x in r["da_verificare_nel_sistema"]))
        self.assertTrue(any("lunghezza minima" in x for x in r["da_verificare_nel_sistema"]))


class TestChiuso(unittest.TestCase):
    def test_valori_sbagliati_rifiutati(self):
        casi = [("ruolo_operatore", "OPERATOR"), ("ruolo_operatore", "MEMBER_STATE"), ("attivita", "TRADE"),
                ("geolocalizzazione_riservata", "no"), ("eori", "it123"), ("paese_attivita", "CH"),
                ("riferimento_interno", "x" * 51), ("commento", "a\x01"), ("merci", []), ("versione", "0.2")]
        for k, v in casi:
            self.assertEqual(costruisci(con(BASE, v, k))[1]["esito"], "rifiutata", (k, v))
        merce = [("codice_hs", "44a0"), ("codice_hs", "4"), ("massa_netta_kg", 12), ("percentuale_stima", "100.5"),
                 ("percentuale_stima", "1.2345"), ("qualificatore_unita", "m3"), ("descrizione", "x" * 151)]
        for k, v in merce:
            self.assertEqual(costruisci(con(BASE, v, "merci", 0, k))[1]["esito"], "rifiutata", (k, v))
        prod = [("paese", "fr"), ("paese", "XX"), ("indirizzi", []), ("catastali", ["x" * 81]),
                ("nome", "x" * 501)]
        for k, v in prod:
            self.assertEqual(costruisci(con(BASE, v, "merci", 0, "produttori", 1, k))[1]["esito"], "rifiutata",
                             (k, v))

    def test_due_localizzazioni_o_nessuna(self):
        p = BASE["merci"][0]["produttori"]
        self.assertEqual(costruisci(con(BASE, dict(p[1], catastali=["A"]), "merci", 0, "produttori", 1))[1]["esito"],
                         "rifiutata")
        self.assertEqual(costruisci(con(BASE, {"paese": "FR"}, "merci", 0, "produttori", 1))[1]["esito"], "rifiutata")

    def test_chiavi_nuove_a_ogni_livello(self):
        o = con(con(BASE, "REPRESENTATIVE_MSPO", "ruolo_operatore"), RAPPR, "operatore_rappresentato")
        o = con(o, [{"numero_riferimento": "S1"}], "sd_citate")
        self.assertEqual(costruisci(o)[1]["esito"], "pronta")
        livelli = [(), ("merci", 0), ("merci", 0, "produttori", 0), ("merci", 0, "produttori", 1, "indirizzi", 0),
                   ("operatore_rappresentato",), ("operatore_rappresentato", "indirizzo"),
                   ("operatore_rappresentato", "identificativi", 0), ("sd_citate", 0)]
        for lv in livelli:
            self.assertEqual(costruisci(con(o, 1, *lv, "chiave_nuova"))[1]["esito"], "rifiutata", lv)

    def test_coppie_di_lati_al_tetto_esatto(self):
        from unittest import mock
        conto = [0]
        SD.geo.controlla(GEO, paese="FR", confronti=conto)
        self.assertGreater(conto[0], 0)
        for tetto, uguale in ((conto[0], True), (conto[0] - 1, False)):
            with mock.patch.object(SD.geo, "MAX_CONFRONTI_FILE", tetto):
                self.assertIs(costruisci(BASE)[1]["esito"] == costruisci(BASE)[1]["esito"] == "pronta", uguale, tetto)

    def test_generativo_mai_eccezioni(self):
        rnd = random.Random(1214)
        valori = [None, True, 0, -1, 1.5, "", "x", [], {}, [1], {"a": 1}, "\ud800", "9" * 300]
        chiavi = [(), ("merci", 0), ("merci", 0, "produttori", 0), ("merci", 0, "produttori", 1, "indirizzi", 0)]
        for _ in range(600):
            lv = rnd.choice(chiavi)
            x = BASE
            for k in lv:
                x = x[k]
            k = rnd.choice(sorted(x) + ["nuova"])
            xml, r = costruisci(con(BASE, rnd.choice(valori), *lv, k))
            self.assertIn(r["esito"], ("pronta", "non conforme", "rifiutata"))
            self.assertEqual(xml is None, r["esito"] != "pronta")

    def test_json_rotto(self):
        for t in ('{"a":1,"a":2}', "[", "NaN", b"\xff"):
            self.assertEqual(SD.controlla_e_costruisci(t, "2026-12-14")[1]["esito"], "rifiutata", t)


@unittest.skipUnless(os.environ.get("ORIGINWITNESS_XSD_SD_V4"), "ORIGINWITNESS_XSD_SD_V4 non impostata: XSD ufficiali non scaricati")
class TestXSD(unittest.TestCase):
    def setUp(self):
        try:
            import lxml  # noqa: F401
        except ImportError:
            self.skipTest("lxml non installato")
        self.cartella = os.environ["ORIGINWITNESS_XSD_SD_V4"]
        with open(os.path.join(QUI, "..", "norme", "stato.json"), encoding="utf-8") as fh:
            self.impronte = json.load(fh)["traces_sd_v4"]

    def test_valida_sull_xsd_ufficiale(self):
        rappr = con(con(con(BASE, "REPRESENTATIVE_MSPO", "ruolo_operatore"), RAPPR, "operatore_rappresentato"),
                    "IMPORT", "attivita")
        rappr = con(con(rappr, "FR", "paese_frontiera"), "Nota", "commento")
        rappr = con(rappr, [{"tipo": "vat", "valore": "FR00999999999"}, {"tipo": "eori", "valore": "FR123"}],
                    "operatore_rappresentato", "identificativi")
        citate = con(senza(BASE, "merci", 0, "produttori"), [{"numero_riferimento": "S26BECB39D2GRX"}], "sd_citate")
        for o in (BASE, rappr, citate, con(BASE, "rif-1", "riferimento_interno")):
            xml, r = costruisci(o)
            self.assertEqual(r["esito"], "pronta", r["motivi"])
            self.assertEqual(SD.valida_xsd(xml, self.cartella, self.impronte)["esito"], "valida", r)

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
                self.assertEqual(SD.valida_xsd(xml, self.cartella, self.impronte)["esito"], "valida", (o, r))
        self.assertGreater(pronte, 20)
        xml, _ = costruisci(BASE)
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
                buono = SD.valida_xsd(ET.tostring(radice), self.cartella, self.impronte)["esito"] == "valida"
                if come != "tolto":
                    self.assertFalse(buono, (come, e.tag))
                tolti += come == "tolto"
                rifiutati += come == "tolto" and not buono
        self.assertGreater(rifiutati, tolti // 3)             # gli altri sono elementi facoltativi dell'XSD

    def test_controllo_positivo_xml_rotto_non_valido(self):
        xml, _ = costruisci(BASE)
        for rotto in (xml.replace(b"<sd:operatorRole>MICRO_OPERATOR", b"<sd:operatorRole>OPERATOR"),
                      xml.replace(b"<sd:internalReferenceNumber />", b"")):
            self.assertNotEqual(rotto, xml)
            self.assertEqual(SD.valida_xsd(rotto, self.cartella, self.impronte)["esito"], "non valida")


class TestNormaInVigore(unittest.TestCase):
    """Come in tests/test_dds.py: EORI di uno Stato membro, giorno, percentuale senza massa netta."""

    def test_eori_giorno_percentuale(self):
        imp = con(con(BASE, "IMPORT", "attivita"), "ZZ123", "eori")
        r = costruisci(imp)[1]
        self.assertEqual((r["esito"], "Stato membro" in r["motivi"][0]), ("rifiutata", True))
        with self.assertRaisesRegex(ValueError, "2026-09-18"):
            costruisci(BASE, giorno="2026-09-17")
        self.assertEqual(len(costruisci(BASE, giorno="2026-12-29")[1]["avvisi"]), 1)
        self.assertEqual(costruisci(BASE, giorno="2026-12-30")[1]["avvisi"], [])


if __name__ == "__main__":
    unittest.main()
