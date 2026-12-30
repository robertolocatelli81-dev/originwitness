"""Test di originwitness/bilancio/rischio.py e del file originwitness/base/rischio_paesi.json (allegato del reg. di esecuzione (UE) 2025/1093)."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import json, os, sys, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.bilancio import rischio as R  # noqa: E402
from originwitness.bilancio import geo  # noqa: E402

with open(os.path.join(QUI, "..", "originwitness", "base", "rischio_paesi.json"), encoding="utf-8") as _f:
    DATI = json.load(_f)


class File(unittest.TestCase):
    def test_conteggi_e_alto_rischio_dell_allegato(self):
        # allegato letto l'1/12/2026: 140 paesi a basso rischio, 4 ad alto (Bielorussia, Corea del Nord, Myanmar, Russia)
        self.assertEqual(len(DATI["basso"]), 140)
        self.assertEqual(DATI["alto"], ["BY", "KP", "MM", "RU"])
        self.assertFalse(set(DATI["basso"]) & set(DATI["alto"]))
        self.assertTrue(set(DATI["basso"]) | set(DATI["alto"]) <= geo.PAESI_ISO)
        self.assertEqual(DATI["eli"], "http://data.europa.eu/eli/reg_impl/2025/1093/oj")


class Livello(unittest.TestCase):
    def test_tre_livelli(self):
        self.assertEqual(R.livello("IT")["livello"], "basso")
        self.assertEqual(R.livello("SB")["livello"], "basso")          # «Solomon Island» nella GU
        self.assertEqual(R.livello("RU")["livello"], "alto")
        for c in ("BR", "ID", "CI", "MY", "CO"):                       # non elencati: standard
            self.assertEqual(R.livello(c)["livello"], "standard", c)
        self.assertIn("2025/1093", R.livello("IT")["fonte"])

    def test_ogni_codice_assegnato_ha_un_livello(self):
        livelli = {R.livello(c)["livello"] for c in geo.PAESI_ISO}
        self.assertEqual(livelli, {"basso", "standard", "alto"})

    def test_codici_non_ammessi(self):
        for c in ("XX", "XK", "it", "ITA", "", None, 1, "EU", "UK"):
            with self.assertRaises(ValueError, msg=repr(c)):
                R.livello(c)

    def test_semplificata(self):
        self.assertTrue(R.semplificata(["IT", "FR"]))
        self.assertFalse(R.semplificata(["IT", "BR"]))
        self.assertFalse(R.semplificata(["RU"]))
        with self.assertRaises(ValueError):
            R.semplificata([])
        with self.assertRaises(ValueError):
            R.semplificata(["IT", "XX"])


if __name__ == "__main__":
    unittest.main()
