"""«Valido» vuol dire «con un'impronta»: per ogni formato chiuso, un documento che il suo `controlla` accetta deve
avere l'impronta, e uno che non accetta deve essere rifiutato con l'eccezione del formato, mai con un'altra (revisione
del 2/12/2026: `conserva.controlla` accettava byte = 2^60 e `impronta` cadeva con JCSError; lo stesso per un surrogato
isolato in un testo). Generativo: ogni campo, a ogni livello, sostituito con valori fuori contratto."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, glob, os, random, sys, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from aiuti import privato  # noqa: E402
from originwitness.bilancio import conserva  # noqa: E402
from originwitness.legalita import equivalenza, ocds, protocolli, white_list  # noqa: E402

K = bytes(range(32))
CATTIVI = [None, True, False, 0, 1, -1, 2 ** 53, 2 ** 53 - 1, 2 ** 64, 1.0, 1.5, float("nan"), float("inf"), "", " ", "x",
           "a\ud800b", "\udfff", "\x00", "a\nb", "é" * 301, "9" * 5000, [], [1], ["x"], [None], {}, {"x": 1}, {"": ""},
           "2026-02-30", "2026-13-01T00:00:00Z", "0" * 64, "A" * 64, "https://[", "https://esempio.invalid/x"]


def buoni():
    r = white_list.ricevuta("https://prefettura.interno.gov.it/x.pdf", b"abc", "2026-12-01T10:00:00Z",
                            {"etag": '"a"'}, "2026-11-30", "iscritti", "12345678903", K, True, "operatore", "2026-12-01T10:00:00Z")
    riga = (b'{"ocid":"ocds-hu01ve-1","id":"1","date":"2025-01-01T00:00:00Z","tag":["award"],"initiationType":"tender",'
            b'"buyer":{"id":"99999985007"},"tender":{"lots":[{"id":"A00000001B","value":{"amount":10,"currency":"EUR"}}]},'
            b'"awards":[{"status":"active","value":{"amount":9.5,"currency":"EUR"},"suppliers":[{"id":"12345678903"}],'
            b'"relatedLots":["A00000001B"]}]}\n')
    return [(white_list, white_list.RicevutaNonValida, r),
            (equivalenza, equivalenza.EquivalenzaNonValida, equivalenza.scheda(r, "2027-11-30")),
            (protocolli, protocolli.ProtocolloNonValido, protocolli.tabella()[0]),
            (conserva, conserva.SchedaNonValida, conserva.scheda("dds", b"<x/>", "2026-11-15", "26BE7XTVCZAQ2S", "SFFCB4Y3", K)),
            (ocds, ocds.OcdsNonValido, ocds.cerca(riga, "A00000001B", "https://esempio.invalid/f", "2026-12-02T05:00:00Z", K))]


def percorsi(o, qui=()):
    yield qui
    if isinstance(o, dict):
        for k, v in o.items():
            yield from percorsi(v, qui + (k,))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from percorsi(v, qui + (i,))


def metti(o, percorso, valore):
    o = copy.deepcopy(o)
    if not percorso:
        return valore
    x = o
    for k in percorso[:-1]:
        x = x[k]
    x[percorso[-1]] = valore
    return o


class Chiuso(unittest.TestCase):
    def test_valido_vuol_dire_con_impronta(self):
        rnd = random.Random(20261202)
        contati = {"accettati": 0, "rifiutati": 0}
        for modulo, eccezione, buono in buoni():
            self.assertEqual(len(modulo.impronta(buono)), 64)                         # controllo positivo
            casi = [(p, v) for p in percorsi(buono) for v in CATTIVI]
            casi += [(p + ("chiave_in_piu",), 1) for p in percorsi(buono) if not p or isinstance(p[-1], str)]
            rnd.shuffle(casi)
            for percorso, valore in casi:
                try:
                    doc = metti(buono, percorso, valore)
                except TypeError:                           # una chiave in più dentro un testo: non si può scrivere
                    continue
                try:
                    modulo.controlla(doc)
                except eccezione:
                    contati["rifiutati"] += 1
                    with self.assertRaises(eccezione, msg=(modulo.__name__, percorso, valore)):
                        modulo.impronta(doc)
                    continue
                except Exception as e:                      # un'altra eccezione è un difetto
                    self.fail(f"{modulo.__name__} {percorso} = {valore!r}: {type(e).__name__}: {e}")
                contati["accettati"] += 1
                try:
                    self.assertEqual(len(modulo.impronta(doc)), 64)
                except Exception as e:
                    self.fail(f"{modulo.__name__} {percorso} = {valore!r}: accettato ma senza impronta: "
                              f"{type(e).__name__}: {e}")
        self.assertGreater(contati["rifiutati"], 1500, contati)                       # il banco ha rifiutato davvero
        self.assertGreater(contati["accettati"], 20, contati)                         # e accettato i valori ammessi


class DatiInventati(unittest.TestCase):
    def test_ogni_file_di_prova_lo_dice(self):
        file = glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_*.py"))
        self.assertGreater(len(file), 30)
        for f in file:
            with open(f, encoding="utf-8") as fh:
                self.assertIn("\n# Dati di prova inventati: ", fh.read(), f)


class VerdettiAscii(unittest.TestCase):
    def test_nessuna_stampa_json_non_ascii(self):
        # print(json.dumps(..., ensure_ascii=False)): un testo non ASCII (o un surrogato isolato) su uno stdout non
        # UTF-8 cade con UnicodeEncodeError dopo il verdetto. Cercato nell'albero sintattico: vale anche su più righe
        import ast
        stampe, cattive = 0, []
        for cartella in ("originwitness", "norme"):
            for d, _, nomi in os.walk(os.path.join(QUI, "..", cartella)):
                for n in sorted(x for x in nomi if x.endswith(".py")):
                    with open(os.path.join(d, n), encoding="utf-8") as fh:
                        albero = ast.parse(fh.read())
                    for c in ast.walk(albero):
                        if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "print":
                            stampe += 1
                            cattive += [(n, c.lineno) for k in ast.walk(c) if isinstance(k, ast.keyword)
                                        and k.arg == "ensure_ascii" and not getattr(k.value, "value", True)]
        self.assertGreater(stampe, 50)
        self.assertEqual(cattive, [])

    def test_motivo_non_ascii_su_uscita_ascii(self):
        import io, tempfile
        with tempfile.TemporaryDirectory() as d:
            f, k = os.path.join(d, "a.jsonl"), os.path.join(d, "k.bin")
            with open(f, "wb") as fh:
                fh.write(b'{"x": "A00000001B" non json\n')
            with open(k, "wb", opener=privato) as fh:
                fh.write(K)
            grezzo = io.BytesIO()
            out = io.TextIOWrapper(grezzo, encoding="ascii")
            rc = ocds.esegui(["--file", f, "--url", "https://esempio.invalid/f", "--cig", "A00000001B", "--chiave-file", k],
                             out, io.StringIO())
            out.flush()
            self.assertEqual(rc, 3)
            self.assertIn(b"non \\u00e8 JSON", grezzo.getvalue())


if __name__ == "__main__":
    unittest.main()
