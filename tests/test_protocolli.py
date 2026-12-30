"""Test di originwitness/legalita/equivalenza.py, originwitness/legalita/protocolli.py e delle loro credenziali (originwitness/legalita/PROTOCOLLI.md)."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, json, os, random, sys, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.legalita import equivalenza as E, protocolli as P, white_list as W  # noqa: E402

CHIAVE = bytes(range(32))
URL = "https://prefettura.interno.gov.it/sites/default/files/99/2026-11/elenco-iscritti.pdf"


def ric(trovata=True, elenco="iscritti", letto="2026-11-30T10:00:00Z"):
    return W.ricevuta(URL, b"%PDF sint", letto, {}, None, elenco, "12345678903", CHIAVE, trovata, "consulente", letto)


class Equivalenza(unittest.TestCase):
    def test_dall_iscrizione(self):
        s = E.scheda(ric(), "2027-06-30")
        self.assertEqual((s["dal"], s["fino"], s["piva_hmac"]), ("2026-11-30", "2027-06-30", ric()["piva_hmac"]))
        self.assertTrue(E.coerente(s, ric()))
        self.assertFalse(E.coerente(s, ric(letto="2026-11-30T10:00:01Z")))
        self.assertTrue(E.vale_il(s, "2026-11-30") and E.vale_il(s, "2027-06-30"))
        self.assertFalse(E.vale_il(s, "2027-07-01") or E.vale_il(s, "2026-11-29"))
        E.scheda(ric(), "2027-11-30")                                         # dodici mesi esatti: ammesso

    def test_rifiuti(self):
        for r, fino, motivo in ((ric(False), "2027-06-30", "assente"), (ric(elenco="richiedenti"), "2027-06-30", "richiedente"),
                                (ric(), "2027-12-01", "dodici mesi"), (ric(), "2026-11-30", "dopo la lettura"),
                                (ric(), "2027-02-30", "inesistente"), (dict(ric(), esito="forse"), "2027-06-30", "ricevuta")):
            with self.assertRaisesRegex(E.EquivalenzaNonValida, motivo, msg=motivo):
                E.scheda(r, fino)
        bisestile = E.scheda(ric(letto="2028-02-29T10:00:00Z"), "2029-03-01")      # dal 29/02: fino al 1/03
        self.assertEqual(bisestile["fino"], "2029-03-01")
        with self.assertRaises(E.EquivalenzaNonValida):
            E.scheda(ric(letto="2028-02-29T10:00:00Z"), "2029-03-02")

    def test_la_dichiarazione_resta(self):
        s = E.scheda(ric(), "2027-06-30")
        self.assertEqual((s["esito"], s["dichiarato"]), ("iscritta_dichiarata", {"ruolo": "consulente", "il": "2026-11-30T10:00:00Z"}))
        for cambio in ({"esito": "iscritta"}, {"esito": "iscritta_provata"}, {"dichiarato": None},
                       {"dichiarato": {"ruolo": "x", "il": "2026-11-30T10:00:00Z"}},
                       {"dichiarato": {"ruolo": "consulente", "il": "2026-11-29T23:59:59Z"}},
                       {"dichiarato": {"ruolo": "consulente", "il": "ieri"}}, {"dichiarato": {"ruolo": "consulente"}}):
            with self.assertRaises(E.EquivalenzaNonValida, msg=cambio):
                E.controlla(dict(s, **cambio))

    def test_generativo_chiuso(self):
        base = E.scheda(ric(), "2027-06-30")
        strani = [None, True, 0, "", "x", [], {}, ["a"], "0" * 64, "2027-01-01", E.FORMATO]
        for k in sorted(E.CHIAVI):
            for v in strani:
                s = dict(base, **{k: v})
                if s == base or (k in ("ricevuta_impronta", "piva_hmac") and v == "0" * 64) or \
                        (k in ("fino", "dal") and v == "2027-01-01"):             # date valide per quel campo
                    continue
                with self.assertRaises(E.EquivalenzaNonValida, msg=(k, v)):
                    E.controlla(s)
            with self.assertRaises(E.EquivalenzaNonValida):
                E.controlla({x: y for x, y in base.items() if x != k})
        with self.assertRaises(E.EquivalenzaNonValida):
            E.controlla(dict(base, altra=1))
        self.assertIs(E.controlla(base), base)


class Protocolli(unittest.TestCase):
    def setUp(self):
        self.t = P.tabella()

    def test_tabella_reale(self):
        self.assertEqual(len(self.t), 3)
        alluvioni = self.t[0]
        self.assertEqual(P.obblighi(alluvioni, "lavori", "250000.00")[0], True)         # «pari o superiore»
        self.assertEqual(P.obblighi(alluvioni, "lavori", "249999.99")[0], False)
        self.assertEqual(P.obblighi(alluvioni, "subcontratti", "50000.00")[0], True)
        self.assertIsNone(P.obblighi(self.t[1], "lavori", "9999999.00")[0])               # nessuna soglia
        self.assertIsNone(self.t[2]["clausola_esclusione_risoluzione"])
        for p in self.t:                                                                   # mai persone: solo enti
            for e in p["enti_firmatari"]:
                self.assertRegex(e, r"^(Prefettura|Regione|Struttura|Commissario|Società|Ispettorato|Fillea|Filca|"
                                    r"Feneal|Ministero|Acea)")

    def test_confronto_stretto_e_tutti(self):
        p = dict(self.t[0], soglie=[{"contratti": "tutti", "importo_eur": "100.00", "confronto": ">"}])
        self.assertEqual([P.obblighi(p, "lavori", x)[0] for x in ("100.00", "100.01")], [False, True])
        for c, imp in (("tutti", "1.00"), ("altro", "1.00"), ("lavori", "1"), ("lavori", "1.000"), ("lavori", 1),
                       ("lavori", "-1.00"), ("lavori", "01.00")):
            with self.assertRaises(P.ProtocolloNonValido, msg=(c, imp)):
                P.obblighi(p, c, imp)

    def test_generativo_chiuso(self):
        base = self.t[0]
        strani = [None, True, False, 0, "", " x", "x\n", [], {}, ["a"], {"a": 1}, "0" * 64, "x" * 301]
        rnd = random.Random(20261202)

        def percorsi(o, via=()):
            yield via
            if isinstance(o, dict):
                for k in o:
                    yield from percorsi(o[k], via + (k,))
            elif isinstance(o, list):
                for i, x in enumerate(o):
                    yield from percorsi(x, via + (i,))
        n = 0
        for via in list(percorsi(base))[1:]:
            for v in strani:
                d = copy.deepcopy(base)
                t = d
                for k in via[:-1]:
                    t = t[k]
                if t[via[-1]] == v:
                    continue
                t[via[-1]] = v
                try:
                    P.controlla(d)
                except P.ProtocolloNonValido:
                    n += 1
                    continue
                except Exception as e:
                    self.fail(f"{via}={v!r}: {type(e).__name__}: {e}")
                # accettato: solo se il valore è ammesso per quel campo
                testuale = via[-1] in ("titolo", "ambito") or (len(via) == 2 and via[0] == "enti_firmatari")
                ammesso = ((testuale or via[-1] == "sha256") and v == "0" * 64) or \
                    (via[-1] == "clausola_esclusione_risoluzione" and v is None) or \
                    (via == ("enti_firmatari",) and v == ["a"]) or (via == ("soglie",) and v == [])
                self.assertTrue(ammesso, (via, v))
        self.assertGreater(n, 400)
        for _ in range(100):
            d = dict(base, **{"".join(rnd.choice("abc_") for _ in range(5)): 1})
            with self.assertRaises(P.ProtocolloNonValido):
                P.controlla(d)
        doppia = copy.deepcopy(base)
        doppia["soglie"].append(dict(doppia["soglie"][0]))
        with self.assertRaisesRegex(P.ProtocolloNonValido, "una sola"):
            P.controlla(doppia)
        enti = copy.deepcopy(base)
        enti["enti_firmatari"].append(enti["enti_firmatari"][0])
        with self.assertRaisesRegex(P.ProtocolloNonValido, "ripetizioni"):
            P.controlla(enti)
        senza = dict(base, data=None)
        with self.assertRaisesRegex(P.ProtocolloNonValido, "tipo_data"):
            P.controlla(senza)

    def test_tabella_con_fonte_ripetuta(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump([self.t[0], self.t[0]], fh)
        try:
            with self.assertRaisesRegex(P.ProtocolloNonValido, "due volte"):
                P.tabella(fh.name)
        finally:
            os.remove(fh.name)


class Credenziali(unittest.TestCase):
    def setUp(self):
        from originwitness.vc import firma, jsonld
        try:
            firma._ed25519()
            jsonld._pyld()
        except ValueError as e:
            self.skipTest(f"dipendenza facoltativa assente ({e})")
        from originwitness.vc import uscite
        self.U = uscite

    def test_equivalenza_e_protocollo(self):
        s = E.scheda(ric(), "2027-06-30")
        c = self.U.credenziale_di("equivalenza", s, CHIAVE, "urn:uuid:eq", "2026-11-30T10:00:00Z",
                                  cryptosuite="eddsa-rdfc-2022")
        self.assertEqual(c["validUntil"], "2027-06-30T21:59:59Z")     # la fine del 30 giugno in Italia (ora legale)
        self.assertTrue(self.U.verifica(c)["verified"])
        from datetime import datetime, timezone
        dopo = self.U.verifica(c, adesso=datetime(2027, 7, 1, tzinfo=timezone.utc))
        self.assertIn("scaduta", dopo["errors"][0])
        from originwitness.vc import firma
        d = copy.deepcopy(c)
        d["validUntil"] = "2027-12-31T23:59:59Z"                  # rifirmata con una validità più lunga: respinta
        d = firma.firma({k: v for k, v in d.items() if k != "proof"}, CHIAVE)
        self.assertIn("validUntil", self.U.verifica(d)["errors"][0])
        p = self.U.credenziale_di("protocollo", P.tabella()[0], CHIAVE, "urn:uuid:pr", "2026-12-02T05:22:33Z")
        self.assertTrue(self.U.verifica(p)["verified"])



class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026 (sabotaggio)."""

    def test_fine_del_giorno_italiano(self):
        # rifatti con zoneinfo Europe/Rome il 2/12/2026: l'ultimo secondo del giorno in Italia, in UTC
        casi = {"2026-03-28": "22", "2026-03-29": "21", "2026-10-24": "21", "2026-10-25": "22", "2027-11-30": "22",
                "2028-02-29": "22", "2027-03-28": "21", "2027-10-31": "22", "2027-10-30": "21", "2027-06-30": "21"}
        for giorno, ora in casi.items():
            self.assertEqual(E.fine_giorno_utc(giorno), f"{giorno}T{ora}:59:59Z")
        try:
            from zoneinfo import ZoneInfo
            roma = ZoneInfo("Europe/Rome")
        except Exception:                                   # Windows senza tzdata: restano i casi scritti qui sopra
            roma = None
        if roma is not None:
            from datetime import date, datetime, timedelta, timezone
            g = date(2026, 1, 1)
            while g < date(2031, 1, 1):                     # ogni giorno di cinque anni
                t = datetime(g.year, g.month, g.day, 23, 59, 59, tzinfo=roma).astimezone(timezone.utc)
                self.assertEqual(E.fine_giorno_utc(g.isoformat()), t.strftime("%Y-%m-%dT%H:%M:%SZ"))
                g += timedelta(days=1)
        for cattivo in ("2027-02-30", "ieri", None, 20270630):
            with self.assertRaises(E.EquivalenzaNonValida, msg=cattivo):
                E.fine_giorno_utc(cattivo)

    def test_clausola_solo_true_o_null(self):
        p = P.tabella()[0]
        for v in (1, 1.0, "true", False, 0, [True]):                               # 1 == True in Python: prima passava
            with self.assertRaises(P.ProtocolloNonValido, msg=repr(v)):
                P.controlla(dict(p, clausola_esclusione_risoluzione=v))
        for v in (True, None):
            P.controlla(dict(p, clausola_esclusione_risoluzione=v))

    def test_valido_vuol_dire_con_impronta(self):
        with self.assertRaisesRegex(P.ProtocolloNonValido, "JCS"):
            P.controlla(dict(P.tabella()[0], titolo="a\ud800b"))                  # prima: valida, e impronta() cadeva


if __name__ == "__main__":
    unittest.main()
