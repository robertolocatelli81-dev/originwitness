"""Lo strato post-quantistico detto a parte (USCITE.md §6) e l'emissione che lo chiede (29/12/2026)."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, os, sys, tempfile, unittest
from unittest import mock

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
sys.path.insert(0, QUI)
import json  # noqa: E402
import test_uscite as TU  # noqa: E402
from test_righe_chiuse_20261229 import prova  # noqa: E402
from originwitness.vc import firma as F, uscite as U  # noqa: E402

ID = "urn:uuid:00000000-0000-4000-8000-000000000002"


@TU.serve
class TestStrato(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pq = F.chiave_nuova("mldsa65")[0]
        cls.did = F.did_key(cls.pq)
        cls.doppia = U.credenziale_di("ricevuta", TU.ricevuta(), TU.SEME, ID, TU.DAL, altri=(cls.pq,))
        cls.sola = U.credenziale_di("ricevuta", TU.ricevuta(), TU.SEME, ID, TU.DAL)

    def esito(self, c, **k):
        r = U.verifica(c, **k)
        return r["verified"], r["post_quantistica"]

    def test_esiti(self):
        self.assertEqual(self.esito(self.sola), (True, "assente"))
        self.assertEqual(self.esito(self.doppia), (True, "valida_di_chiave_non_attesa"))
        self.assertEqual(self.esito(self.doppia, firmatari=[self.did]), (True, "valida_di_un_firmatario_atteso"))
        ed = F.did_key(TU.SEME)                              # attesa solo la chiave Ed25519: la prova in piu' e' di altri
        self.assertEqual(self.esito(self.doppia, firmatari=[ed]), (True, "valida_di_chiave_non_attesa"))
        tolta = dict(self.doppia, proof=self.doppia["proof"][0])
        self.assertEqual(self.esito(tolta, firmatari=[self.did]), (False, "assente"))

    def test_non_valida(self):
        c = copy.deepcopy(self.doppia)
        v = c["proof"][1]["proofValue"]
        c["proof"][1]["proofValue"] = v[:9] + ("A" if v[9] != "A" else "B") + v[10:]
        self.assertEqual(self.esito(c), (False, "non_valida"))

    def test_libreria_assente_e_firma_falsa(self):
        manca = mock.patch.object(F, "_mldsa", side_effect=F.NonControllabile("PROOF_VERIFICATION_ERROR", "assente"))
        with manca:
            self.assertEqual(self.esito(self.doppia), (False, "non_controllata"))
            c = copy.deepcopy(self.doppia)                  # la prova che non si giudica viene prima di quella falsa
            c["proof"].reverse()
            v = c["proof"][1]["proofValue"]
            c["proof"][1]["proofValue"] = v[:9] + ("2" if v[9] != "2" else "3") + v[10:]
            with self.assertRaises(F.ProvaNonValida) as x:
                F.verifica(c)
            self.assertNotIsInstance(x.exception, F.NonControllabile)

    def test_emissione(self):
        with tempfile.TemporaryDirectory() as d:
            def p(n):
                return os.path.join(d, n)
            with open(p("r.json"), "w", encoding="utf-8") as fh:
                json.dump(TU.ricevuta(), fh)
            for n, alg in (("ed", "eddsa"), ("pq", "mldsa65")):
                self.assertEqual(prova("vc", ["chiave", "--uscita", p(n), "--algoritmo", alg])[0], 0)
            comandi = {"emetti": ["emetti", "--tipo", "ricevuta", "--file", p("r.json"), "--id", ID, "--dal", TU.DAL],
                       "nuova": ["lista", "nuova", "--id", "https://example.org/l", "--scopo", "revocation", "--dal",
                                 TU.DAL]}
            for nome, argv in comandi.items():
                for n, (extra, atteso) in enumerate(((["--seme", p("ed")], 2),
                                                     (["--seme", p("ed"), "--solo-classica"], 0),
                                                     (["--seme", p("ed"), "--seme", p("pq")], 0),
                                                     (["--seme", p("ed"), "--seme", p("pq"), "--solo-classica"], 2))):
                    with self.subTest(comando=nome, caso=n):
                        dove = ["--uscita", p(f"l{n}")] if nome == "nuova" else []
                        rc, testo = prova("vc", argv + extra + dove)
                        self.assertEqual(rc, atteso, testo)


if __name__ == "__main__":
    unittest.main()
