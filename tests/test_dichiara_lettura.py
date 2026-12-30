"""Test di originwitness/legalita/dichiara_lettura.py: ciò che una persona ha letto nell'elenco conservato entra in una
ricevuta «dichiarata», mai «provata». Documenti sintetici; le partite IVA sono inventate, con la cifra di controllo giusta."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import contextlib, io, json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from aiuti import privato  # noqa: E402
from originwitness import fascicolo as F  # noqa: E402
from originwitness.base import registro as R  # noqa: E402
from originwitness.base._nucleo.canonical import canonical_json_jcs  # noqa: E402
from originwitness.legalita import controlla_elenco as C, dichiara_lettura as D, marca as M, white_list as W  # noqa: E402

ENTE, ALTRA = "99999995006", "00123456782"
URL = "https://prefettura.interno.gov.it/sites/default/files/99/2026-11/elenco-iscritti.pdf"
ORA = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
ELENCO = b"%PDF-1.4 sintetico"


class Dichiara(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d = td.name
        self.n = 0
        self.a = {"--chiave-file": self.file("k", bytes(range(32))), "--documento": self.p("elenco.pdf"), "--piva": ENTE}
        self.a["--conservazione"] = self.file("c.json", self.conserva("iscritti", self.a["--documento"]))

    def p(self, nome):
        return os.path.join(self.d, nome)

    def file(self, nome, dati):
        with open(self.p(nome), "wb", opener=privato) as fh:
            fh.write(dati)
        return self.p(nome)

    def conserva(self, elenco, dove):
        out = io.StringIO()
        rc = C.esegui(["--url", URL, "--elenco", elenco, "--piva", ENTE, "--chiave-file", self.p("k"), "--salva", dove,
                       "--aggiornato-al", "2026-11-30"], scarica=lambda u: (ELENCO, {"etag": '"e"'}), adesso=ORA, out=out, err=out)
        self.assertEqual(rc, 0, out.getvalue())
        return out.getvalue().encode()

    def esegui(self, *extra, adesso=ORA + timedelta(hours=1), marca=None, **cambi):
        self.n += 1
        self.dove = self.p(f"r{self.n}.json")
        a = {**self.a, "--trovata": "si", "--ruolo": "operatore", "--salva": self.dove,
             **{"--" + k.replace("_", "-"): v for k, v in cambi.items()}}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):               # argparse scrive lì
            rc = D.esegui([x for kv in a.items() if kv[1] is not None for x in kv] + list(extra), adesso, marca, marca, out, err)
        return rc, out.getvalue(), err.getvalue()

    def test_ogni_dichiarazione(self):
        """Elenco × si/no × ruolo: l'esito è sempre «dichiarato», e fascicolo e stato lo prendono come tale."""
        for elenco in sorted(W.ELENCHI):
            c = self.file(elenco, self.conserva(elenco, self.p(elenco + ".pdf")))
            for trovata, atteso in (("si", W.ELENCHI[elenco]), ("no", "assente_dichiarata")):
                for ruolo in R.RUOLI:
                    rc, out, err = self.esegui(conservazione=c, trovata=trovata, ruolo=ruolo)
                    self.assertEqual((rc, err), (0, ""))
                    self.assertNotIn(ENTE, out)
                    o = json.loads(out)
                    r = o["ricevuta"]
                    self.assertEqual((set(o), o["impronta"], o["marche"]), (C.USCITA, W.impronta(r), []))
                    self.assertEqual((r["esito"], r["dichiarato"]), (atteso, {"ruolo": ruolo, "il": "2026-12-01T10:30:00Z"}))
                    with open(c, "rb") as fh:
                        prima = json.load(fh)["ricevuta"]
                    self.assertEqual(dict(r, esito="non_stabilito", dichiarato=None), prima)      # non cambia altro
                    with open(self.dove, "rb") as fh:
                        corpo = fh.read()
                    self.assertEqual(corpo, canonical_json_jcs(r))
                    if elenco == "iscritti":
                        self.assertEqual(W.stato([r], ENTE, bytes(range(32)), "2026-12-01T11:00:00Z", timedelta(days=1))[0], atteso)
                    a = {"tipo": "white_list", "esito": "positivo_dichiarato" if trovata == "si" else "negativo_dichiarato", "seq": 2,
                         "fonte_sha256": "a" * 64, "dichiarato_il": "2026-12-02T00:00:00Z"}
                    self.assertNotIn("provato", str(F._esito(a, F.RICEVUTA, F._ricevuta(corpo, "prova"))))

    def test_rifiuti(self):
        with open(self.a["--conservazione"], "rb") as fh:
            c = json.load(fh)
        r = c["ricevuta"]

        def f(o):
            self.n += 1
            return self.file(f"x{self.n}", o if isinstance(o, bytes) else json.dumps(o).encode())
        casi = [({"documento": f(ELENCO + b" ")}, "non è il file"), ({"documento": f(ELENCO[:-1] + b"X")}, "non è il file"),
                ({"documento": f(b"")}, "non vuoti"), ({"piva": ALTRA}, "altra partita IVA"), ({"piva": "99999995007"}, "cifra di controllo"),
                ({"chiave_file": f(b"k" * 32)}, "altra chiave"), ({"trovata": "forse"}, "trovata"), ({"ruolo": "Mario Rossi"}, "ruolo"),
                ({"trovata": None}, "trovata"), ({"ruolo": None}, "ruolo"),
                ({"conservazione": f(dict(c, impronta="0" * 64))}, "impronta"), ({"conservazione": f(dict(c, altro=1))}, "chiavi|formato"),
                ({"conservazione": f(dict(c, ricevuta=dict(r, letto_il="2026-12-01T09:31:00Z")))}, "impronta"),
                ({"conservazione": f(b"{")}, "non è JSON"), ({"conservazione": f(b"[]")}, "."), ({"conservazione": f(b'{"a":1,"a":1}')}, "non è JSON"),
                ({"conservazione": self.p("manca")}, "--conservazione"), ({"documento": self.p("manca")}, "--documento"),
                ({"salva": self.a["--documento"]}, "--salva")]
        for cambi, motivo in casi:
            rc, out, err = self.esegui(**cambi)
            self.assertEqual((rc, out, os.path.exists(self.dove)), (2, "", False), cambi)
            self.assertRegex(err, motivo, cambi)
            self.assertNotIn(ENTE, err)
        self.assertEqual(self.esegui(adesso=ORA - timedelta(seconds=1))[0], 2)                      # prima di averlo scaricato
        self.assertEqual(self.esegui(conservazione=f(r))[0], 0)                                     # la sola ricevuta basta
        rc, out, _ = self.esegui()                                                                  # una dichiarazione non si riscrive
        for doc in (json.loads(out), json.loads(out)["ricevuta"]):
            rc, _, err = self.esegui(conservazione=f(doc), trovata="no")
            self.assertEqual((rc, "già dichiarato" in err), (2, True), err)

    def test_ogni_opzione_e_obbligatoria_e_il_modulo_e_un_comando(self):
        for manca in ("conservazione", "documento", "piva", "salva", "chiave_file", "trovata", "ruolo"):
            rc, out, err = self.esegui(**{manca: None})
            self.assertEqual((rc, out), (2, ""), manca)
            self.assertFalse(os.path.exists(self.dove), manca)
        import subprocess
        argv = [x for kv in {**self.a, "--trovata": "no", "--ruolo": "operatore", "--salva": self.p("da_comando.json")}.items() for x in kv]
        for coda, rc in ((argv[2:], 2), (argv, 0)):                       # senza la prima opzione, poi intero
            r = subprocess.run([sys.executable, "-m", "originwitness.legalita.dichiara_lettura", *coda], cwd=os.path.join(QUI, ".."),
                               capture_output=True, timeout=60)
            self.assertEqual(r.returncode, rc, r.stderr)
        self.assertEqual(json.loads(r.stdout)["ricevuta"]["esito"], "assente_dichiarata")

    def test_marche(self):
        rc, out, _ = self.esegui("--marca", marca=lambda d: {"tipo": "x", "d": d})
        o = json.loads(out)
        self.assertEqual((rc, [m["d"] for m in o["marche"]]), (0, [o["impronta"]] * 2))

        def manca(d):
            raise M.MarcaNonOttenuta("prova")
        rc, out, err = self.esegui("--marca", marca=manca)
        self.assertEqual((rc, json.loads(out)["marche"], os.path.exists(self.dove)), (4, [], True))
        self.assertIn("marca non ottenuta", err)


if __name__ == "__main__":
    unittest.main()
