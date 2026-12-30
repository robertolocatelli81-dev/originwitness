"""Test di originwitness/bilancio/conserva.py. Numeri di riferimento e di verifica come negli esempi della documentazione EUDR
(sintetici), documenti sintetici."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, json, os, random, sys, unittest
from datetime import date

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.bilancio import conserva as C  # noqa: E402

CHIAVE = bytes(range(32))
DDS = b"<SubmitDdsRequest>sintetico</SubmitDdsRequest>"
RIF, VER = "26BE7XTVCZAQ2S", "SFFCB4Y3"


def dds(**cambi):
    s = C.scheda("dds", DDS, "2026-12-30", RIF, VER, CHIAVE)
    s.update(cambi)
    return s


class Scheda(unittest.TestCase):
    def test_dds(self):
        s = dds()
        self.assertEqual((s["conserva_fino_al"], s["riferimento"]), ("2031-12-30", RIF))
        self.assertNotIn(VER, json.dumps(s))                               # il numero di verifica mai in chiaro
        self.assertEqual(s["verifica_hmac"], C.impronta_verifica(VER, CHIAVE))
        self.assertNotEqual(s["verifica_hmac"], C.impronta_verifica(VER, bytes(32)))
        self.assertTrue(C.stesso_documento(s, DDS))
        self.assertFalse(C.stesso_documento(s, DDS + b" "))
        self.assertFalse(C.stesso_documento(s, b"x"))
        self.assertEqual(C.impronta(s), C.impronta(copy.deepcopy(s)))

    def test_altri_tipi(self):
        sd = C.scheda("dichiarazione_semplificata", b"ricevuta", "2027-01-15", "26ITABCDEF1234")
        self.assertEqual(sd["verifica_hmac"], None)
        con = C.scheda("dichiarazione_semplificata", b"ricevuta", "2027-01-15", "26ITABCDEF1234", VER, CHIAVE)
        self.assertEqual(con["verifica_hmac"], C.impronta_verifica(VER, CHIAVE))
        for v in ("SFFCB4Y3", "0" * 63, "A" * 64, 3):                      # mai il numero in chiaro, solo l'impronta
            with self.assertRaises(C.SchedaNonValida, msg=v):
                C.controlla(dict(sd, verifica_hmac=v))
        for t in ("informazioni_art9", "informazioni_a_valle"):
            self.assertEqual(C.scheda(t, b"archivio", "2027-01-15")["conserva_fino_al"], "2032-01-15")
            with self.assertRaisesRegex(C.SchedaNonValida, "null"):
                C.scheda(t, b"archivio", "2027-01-15", RIF)

    def test_cinque_anni_e_29_febbraio(self):
        self.assertEqual(C.fino_al(date(2028, 2, 29)), date(2033, 3, 1))     # in avanti, mai indietro
        self.assertEqual(C.fino_al(date(2028, 2, 28)), date(2033, 2, 28))
        self.assertEqual(C.fino_al(date(2027, 3, 1)), date(2032, 3, 1))
        with self.assertRaisesRegex(C.SchedaNonValida, "cinque anni"):
            C.controlla(dds(conserva_fino_al="2031-12-29"))              # un giorno di meno: rifiuto

    def test_da_conservare(self):
        s = dds()
        self.assertTrue(C.da_conservare(s, "2031-12-30"))
        self.assertFalse(C.da_conservare(s, "2031-12-31"))

    def test_numeri_secondo_xsd(self):
        C.scheda("dds", DDS, "2026-12-30", "A" * 14, "V" * 35, CHIAVE)
        C.scheda("dds", DDS, "2026-12-30", "A", "V" * 5, CHIAVE)
        for rif, ver in (("A" * 15, VER), ("", VER), ("26BE 7XTV", VER), (RIF, "V" * 4), (RIF, "V" * 36),
                         (RIF, "SFF\nB4Y3"), ("26BÈ7", VER), (None, VER)):
            with self.assertRaises(C.SchedaNonValida, msg=(rif, ver)):
                C.scheda("dds", DDS, "2026-12-30", rif, ver, CHIAVE)

    def test_dds_senza_verifica_o_chiave(self):
        with self.assertRaisesRegex(C.SchedaNonValida, "verifica_hmac"):
            C.scheda("dds", DDS, "2026-12-30", RIF)
        with self.assertRaisesRegex(C.SchedaNonValida, "insieme"):
            C.scheda("dds", DDS, "2026-12-30", RIF, VER)
        with self.assertRaisesRegex(C.SchedaNonValida, "chiave"):
            C.scheda("dds", DDS, "2026-12-30", RIF, VER, b"corta")

    def test_ingressi_sbagliati(self):
        for args in (("dds", b"", "2026-12-30"), ("dds", "testo", "2026-12-30"), ("fattura", DDS, "2026-12-30"),
                     ("informazioni_art9", DDS, "2026-02-30"), ("informazioni_art9", DDS, "30/12/2026")):
            with self.assertRaises(C.SchedaNonValida, msg=args[:1]):
                C.scheda(*args)

    def test_generativo_chiusa(self):
        # chiavi in più o in meno, tipi sbagliati in ogni campo: sempre SchedaNonValida
        rnd = random.Random(20261201)
        strani = [None, True, 0, -1, 1.5, "", "x", [], {}, ["dds"], {"a": 1}, "2026-12-30", "0" * 64, RIF]
        base = dds()
        for k in sorted(C.CHIAVI):
            for v in strani:
                s = dict(base, **{k: v})
                if s == base or (k == "riferimento" and isinstance(v, str) and C.NUMERO.fullmatch(v) and len(v) <= 14) \
                        or (k in ("sha256", "verifica_hmac") and v == "0" * 64):
                    continue                                                # valori validi per quel campo
                with self.assertRaises(C.SchedaNonValida, msg=(k, v)):
                    C.controlla(s)
            s = dict(base)
            del s[k]
            with self.assertRaises(C.SchedaNonValida, msg=k):
                C.controlla(s)
        for _ in range(200):
            s = dict(base, **{"".join(rnd.choice("abcxyz_") for _ in range(rnd.randint(1, 8))): rnd.choice(strani)})
            if set(s) == C.CHIAVI:
                continue
            with self.assertRaises(C.SchedaNonValida):
                C.controlla(s)
        for v in ([], {}, ["dds"]):                                         # non hashable: rifiuto, non TypeError
            with self.assertRaises(C.SchedaNonValida, msg=v):
                C.controlla(dict(base, tipo=v))
        self.assertIs(C.controlla(base), base)                              # controllo positivo


class Revisione(unittest.TestCase):
    def test_cinque_anni_oltre_il_calendario(self):
        for inizio in ("9995-01-01", "9999-12-31", "9996-02-29"):
            with self.assertRaises(C.SchedaNonValida, msg=inizio):
                C.controlla(dds(data_inizio=inizio))
        with self.assertRaises(C.SchedaNonValida):
            C.scheda("dds", DDS, "9999-12-31", RIF, VER, CHIAVE)
        self.assertEqual(C.scheda("dds", DDS, "9994-12-31", RIF, VER, CHIAVE)["conserva_fino_al"], "9999-12-31")



class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026 (sabotaggio e privacy)."""

    def test_byte_sotto_2_53(self):
        for b in (2 ** 53, 2 ** 60):
            with self.assertRaisesRegex(C.SchedaNonValida, "byte"):
                C.controlla(dict(dds(), byte=b))                                   # prima: valida, e impronta() cadeva
        C.impronta(dict(dds(), byte=2 ** 53 - 1))
        C.impronta(dict(dds(), byte=1))                                               # un byte: il minimo
        with self.assertRaisesRegex(C.SchedaNonValida, "byte"):
            C.controlla(dict(dds(), byte=0))

    def test_numero_di_verifica_a_due_livelli(self):
        import hashlib, hmac
        numero = "SFFCB4Y3"
        et = b"originwitness-conservazione/verifica/0.1\x00"
        controllo = hmac.new(CHIAVE, et + b"controllo\x00" + numero.encode(), hashlib.sha256).hexdigest()
        attesa = hmac.new(bytes.fromhex(controllo), et + numero.encode(), hashlib.sha256).hexdigest()
        self.assertEqual((C.controllo_verifica(numero, CHIAVE), C.impronta_verifica(numero, CHIAVE)), (controllo, attesa))
        self.assertEqual(C.impronta_verifica(numero, controllo=controllo), attesa)
        self.assertNotEqual(C.impronta_verifica("SFFCB4Y4", controllo=controllo), C.impronta_verifica("SFFCB4Y4", CHIAVE))
        for kw in ({}, {"chiave": CHIAVE, "controllo": controllo}, {"controllo": "x"}, {"chiave": b"corta"}):
            with self.assertRaises(C.SchedaNonValida, msg=kw):
                C.impronta_verifica(numero, **kw)
        for n, buono in (("A" * 4, False), ("A" * 5, True), ("A" * 35, True), ("A" * 36, False)):     # da 5 a 35
            if buono:
                self.assertEqual(len(C.controllo_verifica(n, CHIAVE)), 64)
            else:
                with self.assertRaises(C.SchedaNonValida, msg=len(n)):
                    C.controllo_verifica(n, CHIAVE)


if __name__ == "__main__":
    unittest.main()
