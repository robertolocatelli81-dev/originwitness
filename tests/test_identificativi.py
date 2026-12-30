"""Test degli schemi d'identificativo nuovi di originwitness/base/identificativi.py: IVA_UE (forma della tabella vero.fi, cifra di
controllo per l'Italia), EUID (struttura) e il loro ingresso nel registro. LEI e PIVA_IT: tests/test_registro.py;
GLN e GTIN: tests/test_gs1.py."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import os, random, sys, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.base import identificativi as I  # noqa: E402


class IvaUe(unittest.TestCase):
    def test_un_numero_per_paese(self):
        esempi = {"AT": "U12345678", "BE": "0123456789", "BG": "123456789", "HR": "12345678901", "CY": "12345678L",
                  "CZ": "12345678", "DK": "12345678", "EE": "123456789", "FI": "12345678", "FR": "AB123456789",
                  "DE": "123456789", "EL": "123456789", "HU": "12345678", "IE": "1+23456A", "IT": "00123456782",
                  "LV": "12345678901", "LT": "123456789012", "LU": "12345678", "MT": "12345678", "NL": "123456789B01",
                  "PT": "123456789", "PL": "1234567890", "RO": "12", "SE": "123456789001", "SK": "1234567890",
                  "SI": "12345678", "ES": "A1234567B", "XI": "GD123"}
        self.assertEqual(set(esempi), set(I._IVA))                         # tutti i paesi della tabella
        for p, v in esempi.items():
            self.assertTrue(I.iva_ue_valida(p + v), p)
            self.assertIsNone(I.controlla("IVA_UE", p + v))
            self.assertFalse(I.iva_ue_valida(p + v + "#"), p)              # un carattere che nessuna struttura ammette
            self.assertFalse(I.iva_ue_valida(p.lower() + v), p)

    def test_note_della_tabella(self):
        casi = {"AT112345678": False, "NL123456789C01": False, "SE123456789002": False, "ES912345678": False,
                "ESX1234567X": True, "GB123456789": False, "GR123456789": False, "IT99999995007": False,
                "RO1": False, "RO12345678901": False, "XIHA999": True, "XIHB999": False, "CY12345678l": False}
        for v, atteso in casi.items():
            self.assertEqual(I.iva_ue_valida(v), atteso, v)

    def test_ingressi_strani(self):
        rnd = random.Random(7)
        for v in (None, 1, [], "", "IT", "ITIT", "DE１２３４５６７８９", "DE123456789\n", " DE123456789", "x" * 100):
            self.assertFalse(I.iva_ue_valida(v), repr(v))
        for _ in range(2000):                                              # mai un'eccezione
            v = "".join(rnd.choice("ATDEUBX01239+*-. ") for _ in range(rnd.randint(0, 18)))
            self.assertIn(I.iva_ue_valida(v), (True, False))


class Euid(unittest.TestCase):
    def test_struttura(self):
        for v in ("CYDRCOR.HE000000", "NOFOR.123456789", "DEK1101R.HRB000000", "ITRM.12/2024-A"):
            self.assertTrue(I.euid_valido(v), v)
            self.assertIsNone(I.controlla("EUID", v))
        for v in ("USX.1", "GBCH.1", "IT.123", "ITRM123", "ITRM.", "ITRM.12 3", "ITRM./1", "itrm.1", None, 7,
                  "ITRM.1\n", "IT" + "R" * 16 + ".1", "ITRM." + "1" * 41):
            self.assertFalse(I.euid_valido(v), repr(v))

    def test_nel_registro(self):
        from originwitness.base import registro as R
        from originwitness.base._nucleo.canonical import canonical_json_jcs
        ev = {"evento": "iscrizione", "impresa": {"schema": "EUID", "valore": "CYDRCOR.HE000000"},
              "formato": R.FORMATO, "seq": 1, "registrato": "2026-12-02T10:00:00Z", "prev": R.ZERO}
        ev["hash"] = R._hash(ev)
        self.assertEqual(len(R.leggi(canonical_json_jcs(ev) + b"\n")), 1)
        ev["impresa"]["valore"] = "XX.1"
        ev["hash"] = R._hash(ev)
        with self.assertRaisesRegex(R.RegistroRotto, "EUID non valido"):
            R.leggi(canonical_json_jcs(ev) + b"\n")


class Eori(unittest.TestCase):
    def test_codice_di_uno_stato_membro(self):
        # reg. di esecuzione (UE) 2015/2447, allegato 12-01: «Identifier of the Member State» + fino a 15 caratteri
        self.assertEqual(len(I.STATI_EORI), 28)                            # 27 Stati membri e XI
        for v in ("IT12345678901", "GR1", "XI123456789000", "DE" + "A" * 15):
            self.assertIsNone(I.controlla("EORI", v), v)
        for v in ("ZZ123", "GB123456789000", "EL123456789", "US1", "it123", "IT", "IT" + "1" * 16, None):   # prima: i primi quattro validi
            self.assertIsNotNone(I.controlla("EORI", v), v)


if __name__ == "__main__":
    unittest.main()
