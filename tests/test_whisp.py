"""Test di bilancio/whisp.py (WHISP.md). La forma viene dal codice di Whisp 3.0.0a25 e dall'esempio nella documentazione della sua
API (letti il 30/12/2026); nessun risultato vero di Whisp e nessun dato delle mappe è qui dentro."""
# Dati di prova inventati: appezzamenti, valori di ogni mappa, identificativi.
import contextlib, io, json, os, random, sys, tempfile, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.bilancio import whisp as W  # noqa: E402

A = {"type": "Polygon", "coordinates": [[[-60.0, -3.0], [-59.99, -3.0], [-59.99, -2.99], [-60.0, -2.99], [-60.0, -3.0]]]}
B = {"type": "Polygon", "coordinates": [[[-60.1, -3.0], [-60.09, -3.0], [-60.095, -2.99], [-60.1, -3.0]]]}
P = {"type": "Point", "coordinates": [-60.2, -3.123457]}
META = {"whisp_version": "3.0.0a25", "processing_timestamp_utc": "2026-12-30 09:00:00+0000"}


def fc(*features):
    return {"type": "FeatureCollection", "features": list(features)}


def geo(*geometrie):
    return json.dumps(fc(*({"type": "Feature", "properties": {"ProducerCountry": "BR"}, "geometry": g} for g in geometrie))).encode()


def f(g, meta=META, **p):
    base = {"plotId": "1", "external_id": "fornitore inventato", "Area": 123.0, "Unit": "ha", "Country": "BRA", "ProducerCountry": "BR",
            "EUFO_2020": 100.0, "GLAD_Primary": 0.0, "TMF_undist": 5.0, "GFC_TC_2020": 60.5, "Forest_FDaP": 0.0, "ESA_TC_2020": 12.3,
            "nBR_MapBiomas_col10_forest_Brazil_2020": 50.0, "nBR_INPE_TC_primary_forest_Amazon_2020": 9.0,
            "risk_pcrop": "low", "Ind_01_treecover": "yes", "Cocoa_FDaP": 1.0, W.META: meta}
    return {"type": "Feature", "geometry": g, "properties": {k: v for k, v in {**base, **p}.items() if v != "via"}}


def leggi(whisp, *geometrie):
    return W.leggi(geo(*geometrie), whisp if isinstance(whisp, bytes) else json.dumps(whisp).encode())


def dice(**p):
    return {n: m["dice"] for n, m in leggi(fc(f(A, **p)), A)["appezzamenti"][0]["mappe"].items()}


class Whisp(unittest.TestCase):
    def rifiuta(self, motivo, whisp, *geometrie):
        with self.assertRaises(W.WhispNonValido, msg=motivo) as e:
            leggi(whisp, *(geometrie or (A,)))
        self.assertIn(motivo, str(e.exception))

    def test_ogni_mappa_per_conto_suo(self):
        r = leggi(fc(f(A)), A)
        [a] = r["appezzamenti"]
        self.assertEqual((a["geometrie"], a["area"], a["unita"], a["accordo"]), (["$.features[0].geometry"], "123.0", "ha", "in_disaccordo"))
        self.assertEqual({n: (m["valore"], m["quota"], m["dice"]) for n, m in a["mappe"].items()}, {
            "EUFO_2020": ("100.0", "81.3", "foresta"), "GLAD_Primary": ("0.0", "0.0", "non_dice"), "GFC_TC_2020": ("60.5", "49.2", "foresta"),
            "ESA_TC_2020": ("12.3", "10.0", "poca"), "Forest_FDaP": ("0.0", "0.0", "nessuna"),
            "nBR_MapBiomas_col10_forest_Brazil_2020": ("50.0", "40.7", "foresta")})
        self.assertEqual(sorted(r["non_lette"]), ["TMF_undist", "nBR_INPE_TC_primary_forest_Amazon_2020"])
        self.assertIn("Cocoa_FDaP", r["altre_colonne"])
        self.assertIn("risk_pcrop", r["altre_colonne"])
        self.assertEqual(set(r["mappe"]), set(a["mappe"]))
        self.assertEqual(r["accordi"], {"in_disaccordo": 1})
        self.assertNotIn("fornitore inventato", json.dumps(r))                    # gli identificativi non si copiano
        self.assertNotIn("esito", set(r) | set(a))                                # nessun giudizio unico
        self.assertIn("vale quanto chi l'ha scaricato", r["avvertenza"])

    def test_soglia_e_unita(self):
        for valore, atteso in ((0, "nessuna"), (0.001, "poca"), (12.3, "poca"), (12.301, "foresta"), (123, "foresta"), (None, "senza_dato"), ("via", "senza_dato")):
            self.assertEqual(dice(EUFO_2020=valore)["EUFO_2020"], atteso, valore)
        for valore, atteso in ((0, "nessuna"), (10.0, "poca"), (10.1, "foresta"), (100, "foresta")):
            self.assertEqual(dice(EUFO_2020=valore, Unit="percent")["EUFO_2020"], atteso, valore)
        for valore, atteso in ((0, "non_dice"), (5, "non_dice"), (100, "foresta")):
            self.assertEqual(dice(GLAD_Primary=valore)["GLAD_Primary"], atteso, valore)

    def test_paese(self):
        m, c = "nBR_MapBiomas_col10_forest_Brazil_2020", "nCI_Forest_bnetd_2020"
        self.assertNotIn(c, dice())
        self.assertEqual(dice(**{m: 0})[m], "nessuna")
        for paese in ({"ProducerCountry": "CI"}, {"ProducerCountry": "via", "Country": "CIV"}, {"ProducerCountry": None, "Country": "CIV"}):
            d = dice(**{m: 0, c: 20}, **paese)
            self.assertEqual((d[m], d[c]), ("fuori_copertura", "foresta"), paese)
        self.assertEqual(dice(**{m: 0}, ProducerCountry="via", Country="via")[m], "non_dice")
        self.assertEqual(dice(**{m: 30}, ProducerCountry="PE")[m], "foresta")                 # al confine: il valore c'è, e si dice

    def test_accordo(self):
        niente = {n: None for n in W.MAPPE}
        for valori, atteso in (({}, "nessuna"), ({"EUFO_2020": 0}, "una_sola"), ({"EUFO_2020": 0, "ESA_TC_2020": 1}, "incompleto"),
                               ({"EUFO_2020": 99, "ESA_TC_2020": 99}, "incompleto"), ({"EUFO_2020": 99, "ESA_TC_2020": 0}, "in_disaccordo"),
                               ({"EUFO_2020": 99, "GLAD_Primary": 0}, "una_sola"), ({"EUFO_2020": 0, "GLAD_Primary": 99}, "in_disaccordo")):
            self.assertEqual(leggi(fc(f(A, **{**niente, **valori})), A)["appezzamenti"][0]["accordo"], atteso, valori)

    def test_concordi_solo_con_tutte_le_mappe_mondiali(self):
        """Togliere dal file le colonne che dicono foresta non dà «concordi»; e il paese che Whisp scrive fuori dai confini non è un paese."""
        mondo = {n: 0 for n, (_, _, paesi) in W.MAPPE.items() if paesi is None}
        self.assertEqual(len(mondo), 5)
        self.assertEqual(leggi(fc(f(A, **mondo)), A)["appezzamenti"][0]["accordo"], "in_disaccordo")          # MapBiomas dice foresta
        tutte = dict(mondo, nBR_MapBiomas_col10_forest_Brazil_2020=0)
        self.assertEqual(leggi(fc(f(A, **tutte)), A)["accordi"], {"concordi": 1})
        for tolta in mondo:
            for come in ("via", None):
                self.assertEqual(leggi(fc(f(A, **{**tutte, tolta: come})), A)["accordi"], {"incompleto": 1}, (tolta, come))
        via = fc(f(A, meta=dict(META, unavailable_datasets=["EUFO_2020"]), **dict(tutte, EUFO_2020=None)))
        self.assertEqual(leggi(via, A)["accordi"], {"incompleto": 1})
        m = "nBR_MapBiomas_col10_forest_Brazil_2020"
        self.assertEqual(dice(**{m: 0}, ProducerCountry="not found", Country="Unknown")[m], "non_dice")
        self.assertIn("Hansen", W.MAPPE["GLAD_Primary"][1])                                                  # lo strato usa anche le sue perdite

    def test_mappa_non_disponibile(self):
        meta = dict(META, unavailable_datasets=["EUFO_2020"])
        for v in (None, 0, "via"):
            self.assertEqual(dice(meta=meta, EUFO_2020=v)["EUFO_2020"], "non_disponibile")
        self.assertEqual(leggi(fc(f(A, meta, EUFO_2020=None)), A)["whisp"]["non_disponibili"], ["EUFO_2020"])
        self.rifiuta("detta non disponibile", fc(f(A, meta)))
        tutte = dict(meta, risk_inputs_unavailable=["EUFO_2020"], multipart_split={"parti": 2})                # ogni chiave che Whisp scrive
        self.assertEqual(dice(meta=tutte, EUFO_2020=None)["EUFO_2020"], "non_disponibile")

    def test_gli_stessi_appezzamenti(self):
        gira = {"type": "Polygon", "coordinates": [[*A["coordinates"][0][2:], *A["coordinates"][0][1:3]][::-1]]}
        punto = f(P, Area=0, EUFO_2020=0.001, ESA_TC_2020=0)
        r = leggi(fc(f(B, Unit="percent"), f(gira), punto), A, B, P)                                      # altro ordine, altro inizio, altro verso
        self.assertEqual([a["geometrie"] for a in r["appezzamenti"]], [[f"$.features[{i}].geometry"] for i in (1, 0, 2)])
        self.assertEqual((r["appezzamenti"][2]["mappe"]["EUFO_2020"]["dice"], r["appezzamenti"][2]["mappe"]["ESA_TC_2020"]["dice"]), ("foresta", "nessuna"))
        multi = {"type": "MultiPolygon", "coordinates": [A["coordinates"], B["coordinates"]]}
        self.assertEqual(leggi(fc(f(multi, Area=180)), A, B)["appezzamenti"][0]["geometrie"], ["$.features[0].geometry", "$.features[1].geometry"])
        self.assertEqual(len(leggi(fc(f(A), f(B, Unit="percent")), multi)["appezzamenti"]), 2)
        self.assertEqual(len(leggi(fc(f(A), f(A)), A, A)["appezzamenti"]), 2)
        spostato = json.loads(json.dumps(A).replace("-59.99", "-59.990001"))
        buco = {"type": "Polygon", "coordinates": A["coordinates"] + [[[-59.998, -2.998], [-59.997, -2.998], [-59.997, -2.997], [-59.998, -2.998]]]}
        for w in (fc(f(spostato)), fc(f(B, Unit="percent")), fc(f(buco)), fc(f(A), f(A))):
            self.rifiuta("non è nel file di geolocalizzazione", w)
        self.rifiuta("manca $.features[1].geometry (in tutto 1)", fc(f(A)), A, B)
        self.rifiuta("manca $.features[1].geometry (in tutto 1)", fc(f(A)), A, A)
        self.rifiuta("punti e poligoni insieme", fc(f({"type": "GeometryCollection", "geometries": [A, P]})), A, P)

    def test_rifiuti_col_motivo(self):
        ok = fc(f(A))
        for motivo, w in (
                ("busta", {"code": "analysis_completed", "message": "", "data": ok}), ("non è JSON", b"plotId,Area\n1,2\n"),
                ("FeatureCollection", f(A)), ("FeatureCollection", fc()), ("FeatureCollection", []), ("un Feature", fc({"type": "Feature"})),
                ("versione di Whisp", fc(f(A, dict(META, whisp_version="3.0.0a26")))), ("versione di Whisp", fc(f(A, dict(META, whisp_version=["3.0.0a25"])))),
                (W.META, fc(f(A, "via"))), (W.META, fc(f(A, str(META)))), (W.META, fc(f(A, dict(META, ignota=1)))),
                ("processing_timestamp_utc", fc(f(A, dict(META, processing_timestamp_utc="ieri")))),
                ("unavailable_datasets", fc(f(A, dict(META, unavailable_datasets=[1])))),
                ("Unit", fc(f(A, Unit="m2"))), ("Unit", fc(f(A, Unit=["ha"]))), ("Area: un numero", fc(f(A, Area="123"))), ("Area: un numero", fc(f(A, Area="via"))),
                ("Area: zero", fc(f(A, Area=0, EUFO_2020=0))), ("EUFO_2020: un numero", fc(f(A, EUFO_2020=True))), ("negativo", fc(f(A, EUFO_2020=-1))),
                ("più grande dell'appezzamento", fc(f(A, EUFO_2020=136))), ("più grande dell'appezzamento", fc(f(A, EUFO_2020=111, Unit="percent"))),
                ("chiave doppia", json.dumps(ok).replace('"plotId"', '"Area": 1, "plotId"').encode()),
                ("NaN", json.dumps(ok).replace("60.5", "NaN").encode()), ("esponente", json.dumps(ok).replace("60.5", "1e999999999").encode()),
                ("UTF-8", json.dumps(ok).encode("utf-16")), ("geometria", fc(f(None))), ("posizione", fc(f({"type": "Point", "coordinates": ["a", 1]}))),
                ("punti o poligoni", fc(f({"type": "LineString", "coordinates": [[0, 0], [1, 1]]})))):
            self.rifiuta(motivo, w)
        self.rifiuta("diverso da un appezzamento all'altro", fc(f(A), f(B, dict(META, whisp_version="3.0.0a24"), Unit="percent")), A, B)
        self.rifiuta("geolocalizzazione rifiutata", ok, {"type": "LineString", "coordinates": [[0, 0], [1, 1]]})
        leggi(ok, A)                                                                                   # controllo positivo

    def test_generativo(self):
        """Ogni valore del file sostituito con cose strane: o un rifiuto col motivo, o un esito che le nomina."""
        rnd, base = random.Random(20261230), fc(f(A), f(P, Area=0, **{n: 0 for n in W.MAPPE}))
        strani = [None, True, -1, 0, 1e308, "", "x", [], {}, [[]], [None], {"type": "Point"}, "3.0.0a25", 10 ** 400]

        def percorsi(o, via=()):
            yield via
            for k, x in (o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()):
                yield from percorsi(x, via + (k,))
        casi = 0
        for via in percorsi(base):
            for v in strani if via else ():
                o = t = json.loads(json.dumps(base))
                for k in via[:-1]:
                    t = t[k]
                t[via[-1]] = v
                casi += 1
                try:
                    leggi(o, A, P)
                except W.WhispNonValido as e:
                    self.assertTrue(str(e))
        testo = json.dumps(base).encode()
        for _ in range(1500):
            b = bytearray(testo)
            for _ in range(rnd.randint(1, 3)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
            with contextlib.suppress(W.WhispNonValido):
                leggi(bytes(b), A, P)
        self.assertGreater(casi, 800)

    def test_diritti_non_chiari_e_dati_inventati(self):
        # una mappa senza diritti chiari non è mai fra quelle lette
        self.assertEqual([n for n in W.MAPPE if W.SENZA_DIRITTI.fullmatch(n)], [])
        self.assertTrue(all(licenza and citazione for licenza, citazione, _ in W.MAPPE.values()))
        with open(os.path.abspath(__file__), encoding="utf-8") as fh:
            self.assertIn("# Dati di prova inventati: appezzamenti, valori di ogni mappa", fh.read())
        with open(os.path.join(QUI, "..", "README.md"), encoding="utf-8") as fh:
            self.assertTrue("the Whisp files used in the tests have invented values" in " ".join(fh.read().split()), "README")
        with open(os.path.join(QUI, "..", "originwitness", "bilancio", "WHISP.md"), encoding="utf-8") as fh:
            doc = fh.read()
        self.assertEqual([n for n in W.MAPPE if f"`{n}`" not in doc], [])
        self.assertEqual([v for v in W.VERSIONI if v not in doc], [])

    def test_riga_di_comando(self):
        with tempfile.TemporaryDirectory() as d:
            g, w = os.path.join(d, "g.geojson"), os.path.join(d, "w.geojson")
            for n, c in ((g, geo(A)), (w, json.dumps(fc(f(A))).encode())):
                with open(n, "wb") as fh:
                    fh.write(c)

            def va(*argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stderr(err):
                    return W.esegui(list(argv), out=out, err=err), out.getvalue(), err.getvalue()
            rc, out, err = va("--file", g, "--whisp", w)
            self.assertEqual((rc, err, out.isascii(), json.loads(out)["formato"]), (0, "", True, W.FORMATO))
            for argv in (("--file", g), ("--file", g, "--whisp", g), ("--file", g, "--whisp", w + "manca"), ("--file", g, "--whisp", ""),
                         ("--file", g, "--whisp", w, "--whisp", w)):
                rc, out, err = va(*argv)
                self.assertEqual((rc, out, bool(err)), (2, "", True), argv)


if __name__ == "__main__":
    unittest.main()
