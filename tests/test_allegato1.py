"""Test senza rete di norme/aggiorna_allegato1.py: la lettura dell'allegato I da un XHTML costruito come quello del
Cellar (celle con <br/>, marcatori ►M3/◄, nota «(1)» nella materia, una data scritta «from30»), e i suoi arresti."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "norme"))
import aggiorna_allegato1 as A  # noqa: E402
import sorveglia as S  # noqa: E402

TESTA = ("<p>►M1 REGULATION (EU) 2024/3234 OF THE EUROPEAN PARLIAMENT ►M2 REGULATION (EU) 2025/2650 OF THE "
         "EUROPEAN PARLIAMENT ►M3 COMMISSION DELEGATED REGULATION (EU) 2026/2102 of 13 July 2026</p>")


def xhtml(lingua, righe_extra="", data_en="(This provision shall apply from30 December 2027)", togli=None):
    L = A.LINGUE[lingua]
    nomi = {v: k for k, v in L["materie"].items()}
    data = data_en if lingua == "en" else "(A decorrere dal 30 dicembre 2027)"
    e = "and" if lingua == "en" else "ed"
    celle = {
        "bovini": f"►M3 ex 0102 Live ◄<br/>ex 0206 21 00 Tongues<br/>{data}",
        "cacao": "1801 Beans<br/>1802 Shells<br/>(not including waste)",
        "caffe": "0901 Coffee",
        "palma": "ex 1511 Palm oil",
        "gomma": "ex 4001 Natural rubber",
        "soia": "►M3 1201 90 00 Soya ◄",
        "legno": f"ex 47 Pulp<br/>ex 9403 30 , ex 9403 40 {e} ex 9403 91 Furniture" + righe_extra,
    }
    righe = "".join(f'<tr><td><p>{nomi[m]}&#160;(1)</p></td><td><p>{c}</p></td></tr>'
                    for m, c in celle.items() if m != togli)
    return (f"<html>{TESTA}<p>{L['allegato'][0]}<table>{righe}</table><p>{L['allegato'][1]}</p></html>"
            ).encode("utf-8")


class TestVoci(unittest.TestCase):
    def test_inglese_e_italiano_uguali(self):
        en, it = A.voci(xhtml("en"), "en"), A.voci(xhtml("it"), "it")
        self.assertEqual(en, it)
        self.assertEqual([(v["materia"], v["codice"], v["ex"], v["dal"]) for v in en], [
            ("bovini", "0102", True, None), ("bovini", "02062100", True, "2027-12-30"),
            ("cacao", "1801", False, None), ("cacao", "1802", False, None), ("caffe", "0901", False, None),
            ("palma", "1511", True, None), ("gomma", "4001", True, None), ("soia", "12019000", False, None),
            ("legno", "47", True, None), ("legno", "940330", True, None), ("legno", "940340", True, None),
            ("legno", "940391", True, None)])

    def test_atti_integrati(self):
        self.assertEqual(A.atti_integrati(xhtml("en")), ["32024R3234", "32025R2650", "32026R2102"])

    def test_arresti(self):
        casi = {"materia mancante": xhtml("en", togli="soia"),
                "mese sconosciuto": xhtml("en", data_en="(This provision shall apply from 30 Decembre 2027)"),
                "data senza voce": xhtml("en", righe_extra="<br/>Wood (This provision shall apply from 1 May 2028)"
                                         ).replace(b"ex 47 Pulp<br/>", b"(This provision shall apply from 1 May "
                                                                        b"2028)<br/>ex 47 Pulp<br/>"),
                "allegato assente": b"<html>nulla</html>"}
        for nome, x in casi.items():
            with self.assertRaises(S.Illeggibile, msg=nome):
                A.voci(x, "en")

    def test_materia_nuova_o_riga_di_seguito_ferma(self):
        """Una riga con voci doganali e senza una delle 7 materie prime note si saltava senza una parola."""
        intestazione = b"<tr><td><p>Relevant commodity</p></td><td><p>Relevant products</p></td></tr>"
        A.voci(xhtml("en").replace(b"<table>", b"<table>" + intestazione), "en")                      # controllo
        for riga in (b"<tr><td><p>Maize</p></td><td><p>1005 Maize</p></td></tr>", b"<tr><td><p>ex 4412 Plywood</p></td></tr>",
                     b"<tr><td><p>Wood</p></td><td><p>x</p></td><td><p>\xe2\x96\xbaM4 4412 Plywood</p></td></tr>",
                     b"<tr><td><p></p></td><td><p>Boards<br/>ex 4412 31 Plywood</p></td></tr>"):
            with self.assertRaisesRegex(S.Illeggibile, "materia prima nota", msg=riga):
                A.voci(xhtml("en").replace(b"</table>", riga + b"</table>"), "en")

    def test_data_in_altra_forma_ferma(self):
        for d in ("(This provision applies from 30 December 2027)", "(Applicable from 30 December 2027)",
                  "(This provision shall apply from 30 December 2027"):
            with self.assertRaises(S.Illeggibile, msg=d):
                A.voci(xhtml("en", data_en=d), "en")


    def test_data_su_piu_voci_della_stessa_riga(self):
        # 14/12/2026: una riga con più codici e una data: la data vale per tutti (oggi nessuna riga così ha data)
        riga = "<br/>ex 9406 10 , ex 9406 20 and ex 9406 90 Buildings<br/>(This provision shall apply from 1 May 2028)"
        v = {x["codice"]: x["dal"] for x in A.voci(xhtml("en", righe_extra=riga), "en")}
        self.assertEqual((v["940610"], v["940620"], v["940690"]), ("2028-05-01",) * 3)
        self.assertEqual((v["940330"], v["940391"], v["47"]), (None, None, None))

    def test_data_fuori_dalle_celle_delle_materie_ferma(self):
        # una data di applicazione in una riga che non è di una materia prima: contata nel testo, non abbinata
        x = xhtml("en").replace(b"</table>", b"<tr><td><p>Note</p></td><td><p>(This provision shall apply from 1 May "
                                             b"2028)</p></td></tr></table>")
        with self.assertRaises(S.Illeggibile):
            A.voci(x, "en")

    def test_allegato_senza_fine_ferma(self):
        with self.assertRaises(S.Illeggibile):
            A.voci(xhtml("en").replace(b"ANNEX II", b"APPENDIX"), "en")


class TestMain(unittest.TestCase):
    def test_regolamento_abrogato_ferma(self):
        stato = '{"eudr": {"amends": ["32024R3234", "32025R2650", "32026R2102"], "repeals": ["32027R0001"]}}'
        chiamate = []
        with mock.patch.object(A, "scarica", lambda url, lingua, **k: chiamate.append(lingua) or xhtml(lingua)), \
                mock.patch("builtins.open", mock.mock_open(read_data=stato)):
            self.assertEqual(A.main(["x"]), 2)
        self.assertEqual(chiamate, [])

    def test_consolidato_non_allineato_allo_stato(self):
        stato = '{"eudr": {"amends": ["32024R3234"], "repeals": []}}'
        with mock.patch.object(A, "scarica", lambda url, lingua, **k: xhtml(lingua)), \
                mock.patch("builtins.open", mock.mock_open(read_data=stato)):
            self.assertEqual(A.main(["x"]), 2)

    def test_rettifica_inglese_o_italiana_ferma(self):
        # 29/12/2026: una rettifica non cambia «amends»
        import contextlib, io
        for elenco, ferma in ("[]", False), ('["32026R2102R(02) ITA"]', True), ('["32026R2102R(02) ENG"]', True):
            stato = '{"eudr": {"amends": ["32024R3234"], "repeals": [], "corrects": %s}}' % elenco
            err = io.StringIO()
            with mock.patch.object(A, "scarica", lambda url, lingua, **k: xhtml(lingua)), \
                    mock.patch("builtins.open", mock.mock_open(read_data=stato)), contextlib.redirect_stderr(err):
                self.assertEqual(A.main(["x"]), 2)
            self.assertEqual("rettifiche da leggere" in err.getvalue(), ferma, elenco)

    def test_lingue_diverse_ferma(self):
        stato = '{"eudr": {"amends": ["32024R3234", "32025R2650", "32026R2102"], "repeals": []}}'
        diverso = lambda url, lingua, **k: xhtml(lingua) if lingua == "en" else xhtml("it", togli=None).replace(  # noqa: E731
            b"1802", b"1803")
        with mock.patch.object(A, "scarica", diverso), mock.patch("builtins.open", mock.mock_open(read_data=stato)):
            self.assertEqual(A.main(["x"]), 2)


if __name__ == "__main__":
    unittest.main()
