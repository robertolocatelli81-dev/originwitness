"""Test di originwitness/legalita/controlla_elenco.py: il documento si scarica e si conserva, non si legge. Documenti sintetici
costruiti qui (nessun elenco vero); le partite IVA sono inventate, con la cifra di controllo giusta."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import ast, io, json, os, random, sys, tempfile, unittest, zipfile
from datetime import datetime, timedelta, timezone

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from aiuti import privato  # noqa: E402
from originwitness.legalita import controlla_elenco as C, marca as M, white_list as W  # noqa: E402

ENTE = "99999995006"
SPA = "00123456782"
URL = "https://prefettura.interno.gov.it/sites/default/files/99/2026-11/elenco-iscritti.xlsx"
POSITIVI = ("iscritta", "richiedente", "assente", "dichiarat")


def foglio(piva):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(zipfile.ZipInfo("xl/workbook.xml", (2026, 12, 1, 0, 0, 0)), "<workbook/>")
        z.writestr(zipfile.ZipInfo("xl/worksheets/sheet1.xml", (2026, 12, 1, 0, 0, 0)),
                   f'<worksheet><sheetData><row><c t="inlineStr"><is><t>{piva}</t></is></c></row></sheetData></worksheet>')
    return b.getvalue()


class RigaDiComando(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.chiave = os.path.join(self.dir.name, "chiave.bin")
        with open(self.chiave, "wb", opener=privato) as fh:
            fh.write(bytes(range(32)))
        self.adesso = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
        self.n = 0

    def tearDown(self):
        self.dir.cleanup()

    def esegui(self, corpo, *extra, piva=ENTE, elenco="iscritti", **kw):
        out, err = io.StringIO(), io.StringIO()
        self.n += 1
        self.dove = os.path.join(self.dir.name, f"elenco{self.n}")
        argv = ["--url", URL, "--elenco", elenco, "--piva", piva, "--chiave-file", self.chiave, "--salva", self.dove, *extra]
        rc = C.esegui(argv, scarica=lambda u: (corpo, {"etag": '"e"'}), adesso=self.adesso, out=out, err=err, **kw)
        return rc, out.getvalue(), err.getvalue()

    def test_conservato_e_non_stabilito(self):
        corpo = foglio(ENTE)
        rc, out, _ = self.esegui(corpo, "--aggiornato-al", "2026-11-30")
        self.assertEqual(rc, 0)
        r = json.loads(out)
        W.controlla(r["ricevuta"])
        self.assertEqual((r["ricevuta"]["esito"], r["ricevuta"]["letto_il"]), ("non_stabilito", "2026-12-01T09:30:00Z"))
        self.assertEqual(r["impronta"], W.impronta(r["ricevuta"]))
        self.assertNotIn(ENTE, out)                                      # privacy: solo l'impronta
        with open(self.dove, "rb") as fh:
            self.assertEqual(fh.read(), corpo)                           # il documento c'è, per chi lo legge
        if os.name != "nt":                                              # l'elenco porta nomi di persone: prima 0644
            self.assertEqual(os.stat(self.dove).st_mode & 0o777, 0o600)
        # la ricevuta dice per chi e dove: lo stato resta non_verificato finché una persona non legge
        stato, motivo, usata = W.stato([r["ricevuta"]], ENTE, bytes(range(32)), "2026-12-01T10:00:00Z", timedelta(days=30))
        self.assertEqual((stato, usata), ("non_verificato", None))
        self.assertIn("una persona", motivo)

    def test_mai_un_esito_da_una_lettura_automatica(self):
        """Generativo: qualunque documento, anche un elenco dove la partita IVA cercata è scritta in chiaro, e qualunque
        opzione: l'esito è «non_stabilito», lo stato «non_verificato». Sul codice di prima (lettore nel pacchetto) questo
        test è rosso: lo stesso foglio dava «iscritta», e senza la partita IVA «assente»."""
        r = random.Random(20261229)
        tabella = "".join(f"<tr><td>{p}</td><td>iscritta</td></tr>" for p in (ENTE, SPA))
        documenti = [foglio(ENTE), foglio(SPA), f"<html><table>{tabella}</table></html>".encode(), ENTE.encode(),
                     b"%PDF-1.4\n" + ENTE.encode(), b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64, b"\0"]
        viste = set()
        for giro in range(300):
            corpo = r.choice(documenti) if giro % 3 else bytes(r.randrange(256) for _ in range(r.randint(1, 400)))
            piva, elenco = r.choice([ENTE, SPA]), r.choice(sorted(W.ELENCHI))
            extra = r.choice([(), ("--aggiornato-al", "2026-11-30"), ("--marca",), ("--marca", "--aggiornato-al", "2026-12-01")])
            rc, out, err = self.esegui(corpo, *extra, piva=piva, elenco=elenco, marca_rfc3161=lambda d: {"tipo": "rfc3161"},
                                       marca_ots=lambda d: {"tipo": "opentimestamps"})
            self.assertEqual((rc, err), (0, ""), giro)
            uscita = json.loads(out)
            self.assertEqual(uscita["ricevuta"]["esito"], "non_stabilito", giro)
            self.assertIsNone(uscita["ricevuta"].pop("dichiarato"), giro)
            for parola in POSITIVI:
                self.assertNotIn(parola, json.dumps(uscita), (giro, parola))
            uscita["ricevuta"]["dichiarato"] = None
            self.assertEqual(W.stato([uscita["ricevuta"]], piva, bytes(range(32)), "2026-12-02T00:00:00Z", timedelta(days=30))[0],
                             "non_verificato", giro)
            viste.add((corpo == documenti[0], piva, elenco, extra))
        self.assertGreater(len(viste), 20)                               # il giro ha toccato davvero le combinazioni

    def test_nessun_modulo_dichiara_un_esito(self):
        """Nel pacchetto solo `dichiara_lettura` passa `trovata` a white_list.ricevuta, e la prende dalla sua opzione
        obbligatoria; nessuno importa un lettore di documenti: un esito diverso da «non_stabilito» lo dichiara una persona."""
        radice = os.path.dirname(os.path.dirname(os.path.abspath(W.__file__)))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(W.__file__), "lettore.py")))
        self.assertFalse(hasattr(W, "presente"))
        chiamate, dichiarano = 0, []
        for cartella, _, nomi in os.walk(radice):
            for nome in (n for n in nomi if n.endswith(".py")):
                with open(os.path.join(cartella, nome), encoding="utf-8") as fh:
                    albero = ast.parse(fh.read())
                for nodo in ast.walk(albero):
                    if isinstance(nodo, (ast.Import, ast.ImportFrom)):
                        nomi_importati = [a.name for a in nodo.names] + [getattr(nodo, "module", None) or ""]
                        for n in nomi_importati:
                            self.assertFalse(n.split(".")[-1] in ("lettore", "pypdf"), (nome, n))
                    f = getattr(nodo, "func", None)
                    if isinstance(nodo, ast.Call) and getattr(f, "attr", getattr(f, "id", None)) == "ricevuta" \
                            and "white_list" in ast.unparse(f):
                        chiamate += 1
                        self.assertLessEqual(len(nodo.args), 8, nome)
                        if any(k.arg in ("trovata", "ruolo", "dichiarato_il", None) for k in nodo.keywords):
                            dichiarano.append(nome)
        self.assertGreaterEqual(chiamate, 2)                             # controllo: la ricerca vede le chiamate vere
        self.assertEqual(dichiarano, ["dichiara_lettura.py"])
        # e chi lo dichiara lo fa in chiaro: solo True o False
        for trovata, esito in ((None, "non_stabilito"), (True, "iscritta_dichiarata"), (False, "assente_dichiarata")):
            self.assertEqual(W.ricevuta(URL, b"x", "2026-12-01T09:30:00Z", {}, None, "iscritti", ENTE, bytes(range(32)),
                                        *([trovata, "operatore", "2026-12-01T09:31:00Z"] if esito != "non_stabilito" else []))["esito"], esito)
        for resto in ((1, "operatore", "2026-12-01T09:31:00Z"),            # solo True o False
                      (True,), (True, "operatore"), (True, None, "2026-12-01T09:31:00Z"),       # chi e quando ci vogliono
                      (True, "Mario Rossi", "2026-12-01T09:31:00Z"),       # un ruolo, mai un nome
                      (True, ["operatore"], "2026-12-01T09:31:00Z"),
                      (True, "operatore", "2026-12-01T09:29:59Z"),         # prima di aver scaricato il documento
                      (True, "operatore", "ieri"), (None, "operatore", "2026-12-01T09:31:00Z"), (None, "operatore")):
            with self.assertRaises(W.RicevutaNonValida, msg=resto):
                W.ricevuta(URL, b"x", "2026-12-01T09:30:00Z", {}, None, "iscritti", ENTE, bytes(range(32)), *resto)

    def test_stato_non_stabilito_vince_su_una_lettura_piu_vecchia(self):
        k, giorni = bytes(range(32)), timedelta(days=30)
        vecchia = W.ricevuta(URL, b"a", "2026-11-20T09:00:00Z", {}, None, "iscritti", ENTE, k, True, "operatore",
                             "2026-11-20T09:05:00Z")   # dichiarata da chi ha letto
        nuova = W.ricevuta(URL, b"b", "2026-12-01T09:00:00Z", {}, None, "iscritti", ENTE, k)          # documento nuovo, non letto
        self.assertEqual(W.stato([vecchia], ENTE, k, "2026-12-02T00:00:00Z", giorni)[0], "iscritta_dichiarata")
        self.assertEqual(W.stato([vecchia, nuova], ENTE, k, "2026-12-02T00:00:00Z", giorni)[0], "non_verificato")
        with self.assertRaisesRegex(W.RicevutaNonValida, "esito"):
            W.controlla(dict(nuova, esito="richiedente_dichiarata"))

    def test_argomenti_non_validi(self):
        for k, v in (("--url", "https://example.org/elenco.pdf"), ("--piva", "99999995007"),
                     ("--aggiornato-al", "2026-02-30"), ("--chiave-file", "/non/esiste")):
            a = {"--url": URL, "--elenco": "iscritti", "--piva": ENTE, "--chiave-file": self.chiave,
                 "--salva": os.path.join(self.dir.name, "x"), k: v}
            argv = [x for kv in a.items() for x in kv]
            chiamato = []
            rc = C.esegui(argv, scarica=lambda u: chiamato.append(u), out=io.StringIO(), err=io.StringIO())
            self.assertEqual((rc, chiamato), (2, []), (k, v))               # niente rete se gli argomenti sono sbagliati
        senza = ["--url", URL, "--elenco", "iscritti", "--piva", ENTE, "--chiave-file", self.chiave]
        self.assertEqual(C.esegui(senza, scarica=lambda u: (b"x", {}), out=io.StringIO(), err=io.StringIO()), 2)   # --salva ci vuole
        with open(self.chiave, "wb", opener=privato) as fh:
            fh.write(b"corta")
        self.assertEqual(self.esegui(foglio(ENTE))[0], 2)

    def test_salva_mai_sopra_un_file_esistente(self):
        self.assertEqual(self.esegui(foglio(ENTE))[0], 0)
        prima = self.dove
        out, err = io.StringIO(), io.StringIO()
        rc = C.esegui(["--url", URL, "--elenco", "iscritti", "--piva", ENTE, "--chiave-file", self.chiave, "--salva", prima],
                      scarica=lambda u: (foglio(SPA), {}), out=out, err=err)
        self.assertIn("--salva", err.getvalue())
        self.assertEqual((rc, out.getvalue()), (2, ""))                  # e nessuna ricevuta di un documento non conservato
        with open(prima, "rb") as fh:
            self.assertEqual(fh.read(), foglio(ENTE))

    def test_marche(self):
        rc, out, _ = self.esegui(foglio(ENTE), "--marca", marca_rfc3161=lambda d: {"tipo": "rfc3161", "d": d},
                                 marca_ots=lambda d: {"tipo": "opentimestamps", "d": d})
        r = json.loads(out)
        self.assertEqual((rc, [m["d"] for m in r["marche"]]), (0, [r["impronta"]] * 2))

        def manca(d):
            raise M.MarcaNonOttenuta("prova")
        rc, out, err = self.esegui(foglio(ENTE), "--marca", marca_rfc3161=manca,
                                   marca_ots=lambda d: {"tipo": "opentimestamps", "d": d})
        self.assertEqual((rc, len(json.loads(out)["marche"])), (4, 1))
        self.assertIn("marca non ottenuta", err)

    def test_rinvio_fuori_dalle_prefetture_rifiutato(self):
        h = C._SoloPrefetture()
        with self.assertRaises(W.RicevutaNonValida):
            h.redirect_request(None, None, 302, "", {}, "https://example.org/x.pdf")


class ScaricaAPezzi(unittest.TestCase):
    def test_risposta_letta_a_pezzi_e_tetto(self):
        from unittest import mock
        indirizzo = "https://prefettura.interno.gov.it/sites/default/files/99/x.pdf"

        viste = []

        class Risposta:
            def __init__(self, n, dichiarati=None):
                self.resto = n
                viste.append(self)
                self.headers = {"Content-Type": "application/xhtml+xml", **({"Content-Length": str(dichiarati)} if dichiarati else {})}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def geturl(self):
                return indirizzo

            def read(self, k=-1):
                assert 0 < k <= 1 << 20, k              # a pezzi: mai una richiesta del tetto intero
                k = min(k, self.resto)
                self.resto -= k
                return b"x" * k

        def apri(n):
            return lambda *a: type("Apri", (), {"open": lambda self, req, timeout=None: Risposta(n)})()
        with mock.patch.object(C, "MAX_DOCUMENTO", 3 << 20):
            with mock.patch.object(C.urllib.request, "build_opener", apri(3 << 20)):
                self.assertEqual(len(C.scarica(indirizzo)[0]), 3 << 20)
            with mock.patch.object(C.urllib.request, "build_opener", apri((3 << 20) + 1)):
                with self.assertRaisesRegex(W.RicevutaNonValida, "oltre"):
                    C.scarica(indirizzo)
            with mock.patch.object(C.urllib.request, "build_opener", apri(30 << 20)):       # oltre il tetto si smette di leggere
                with self.assertRaisesRegex(W.RicevutaNonValida, "oltre"):
                    C.scarica(indirizzo)
            self.assertGreaterEqual(viste[-1].resto, 26 << 20)
            with mock.patch.object(C.urllib.request, "build_opener", lambda *a: type("Apri", (), {       # lunga il tetto, e tagliata
                    "open": lambda self, req, timeout=None: Risposta(3 << 20, 4 << 20)})()):
                with self.assertRaisesRegex(W.RicevutaNonValida, "tagliata"):
                    C.scarica(indirizzo)
            # una risposta finita prima dei byte dichiarati non si conserva come un elenco intero
            giusta = lambda *a: type("Apri", (), {"open": lambda self, req, timeout=None: Risposta(1000, 1000)})()   # noqa: E731
            corta = lambda *a: type("Apri", (), {"open": lambda self, req, timeout=None: Risposta(999, 1000)})()     # noqa: E731
            with mock.patch.object(C.urllib.request, "build_opener", giusta):
                self.assertEqual(len(C.scarica(indirizzo)[0]), 1000)
            with mock.patch.object(C.urllib.request, "build_opener", corta):
                with self.assertRaisesRegex(W.RicevutaNonValida, "tagliata"):
                    C.scarica(indirizzo)
            # Content-Length assente o non numerico non dice niente
            for d in (None, "x"):
                with mock.patch.object(C.urllib.request, "build_opener", lambda *a, d=d: type("Apri", (), {
                        "open": lambda self, req, timeout=None: Risposta(999, d)})()):
                    self.assertEqual(len(C.scarica(indirizzo)[0]), 999, d)
            # oltre il tetto: errore, niente ricevuta, niente file
            d = tempfile.mkdtemp()
            try:
                k = os.path.join(d, "k.bin")
                with open(k, "wb", opener=privato) as fh:
                    fh.write(bytes(range(32)))
                with mock.patch.object(C.urllib.request, "build_opener", apri((3 << 20) + 1)):
                    out = io.StringIO()
                    rc = C.esegui(["--url", indirizzo, "--elenco", "iscritti", "--piva", ENTE, "--chiave-file", k,
                                   "--salva", os.path.join(d, "f")], out=out, err=io.StringIO())
                self.assertEqual((rc, out.getvalue(), sorted(os.listdir(d))), (2, "", ["k.bin"]))
            finally:
                for n in os.listdir(d):
                    os.remove(os.path.join(d, n))
                os.rmdir(d)


if __name__ == "__main__":
    unittest.main()
