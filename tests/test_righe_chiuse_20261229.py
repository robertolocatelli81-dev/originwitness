"""Righe di comando chiuse, segreti mai ripetuti, base64 in una sola grafia, violazione provata prima di prova mancante,
file di chiavi privati, scritture intere (caccia del 29/12/2026). Dati sintetici, nessuna rete."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import argparse, base64, contextlib, io, json, os, stat, sys, tempfile, unittest
from unittest import mock

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
sys.path.insert(0, QUI)
from conformita import servizio_vcapi  # noqa: E402
from originwitness.ai import proponi  # noqa: E402
from originwitness.base import file_privato, registro  # noqa: E402
from originwitness.bilancio import gfc  # noqa: E402
from originwitness.fascicolo import __main__ as fascicolo_cli  # noqa: E402
from originwitness.legalita import controlla_elenco, dichiara_lettura, marca, ocds  # noqa: E402
from originwitness.vc import __main__ as vc_cli, credenziale, stato  # noqa: E402
import test_uscite as TU  # noqa: E402

SEGRETO = "5e" * 24 + "c0ffee00" * 2                       # ha la forma di un seme in esadecimale


def niente(*_a, **_k):
    raise AssertionError("rete: qui non si deve arrivare")


CLI = {
    "vc": lambda argv, o, e: vc_cli.esegui(argv, o, e),
    "fascicolo": lambda argv, o, e: fascicolo_cli.esegui(argv, niente, niente, o, e),
    "controlla_elenco": lambda argv, o, e: controlla_elenco.esegui(argv, niente, None, niente, niente, o, e),
    "dichiara_lettura": lambda argv, o, e: dichiara_lettura.esegui(argv, None, niente, niente, o, e),
    "ocds": lambda argv, o, e: ocds.esegui(argv, o, e),
    "gfc": lambda argv, o, e: gfc.esegui(argv, niente, o, e),
    "proponi": lambda argv, o, e: proponi.esegui(argv, mock.Mock(side_effect=niente), o, e),
    "servizio_vcapi": lambda argv, o, e: servizio_vcapi.main(argv),
}


VALIDI = {"impresa": "PIVA_IT:00123456782"}


class _Preso(Exception):
    pass


def parser_vero(nome):
    """Il parser che la riga di comando costruisce davvero, preso alla chiamata."""
    def prendi(self, *_a, **_k):
        raise _Preso(self)
    with mock.patch.object(argparse.ArgumentParser, "parse_args", prendi):
        try:
            CLI[nome]([], io.StringIO(), io.StringIO())
        except _Preso as p:
            return p.args[0]
    raise AssertionError(f"{nome}: nessun parser")


def foglie(p, prima=()):
    """[(parole del sottocomando, parser)] di ogni sottocomando senza altri sotto."""
    sotto = [a for a in p._actions if isinstance(a, argparse._SubParsersAction)]
    if not sotto:
        return [(list(prima), p)]
    return [x for a in sotto for k, q in a.choices.items() for x in foglie(q, (*prima, k))]


def valore(a, v=None):
    if v is None and a.dest in VALIDI:
        v = VALIDI[a.dest]
    if v is None:
        v = str(sorted(a.choices)[0]) if a.choices else "1"
    return [v] * (a.nargs if isinstance(a.nargs, int) else 1)


def riga(p, salvo=None, con=()):
    """Una riga valida con i soli argomenti obbligatori, tranne quello di `salvo`, poi `con`."""
    out = []
    for a in p._actions:
        if a is salvo or not a.required:
            continue
        out += [a.option_strings[-1], *valore(a)] if a.option_strings else valore(a)
    return out + list(con)


def con_valore(p):
    return [a for a in p._actions if a.option_strings and a.nargs != 0]


def prova(nome, argv):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        try:
            rc = CLI[nome](argv, o, e)
        except SystemExit as x:                     # il servizio di prova non ha un suo codice d'uscita
            rc = x.code
        except (OSError, ValueError) as x:          # e un suo errore di file e' una traccia: conta il testo
            if nome != "servizio_vcapi":
                raise
            rc = repr(x)
    return rc, o.getvalue() + e.getvalue() + (rc if isinstance(rc, str) else "")


class TestOpzioni(unittest.TestCase):
    def tutti(self):
        for nome in CLI:
            p = parser_vero(nome)
            for parole, foglia in foglie(p):
                yield nome, p, parole, foglia

    def rifiutata(self, p, argv):
        e = io.StringIO()
        with contextlib.redirect_stderr(e), self.assertRaises(SystemExit) as x:
            p.parse_args(argv)
        self.assertEqual(x.exception.code, 2)
        return e.getvalue()

    def test_controllo_positivo_e_conta(self):
        quante = 0
        for nome, p, parole, f in self.tutti():
            with self.subTest(cli=nome, comando=parole):
                p.parse_args(parole + riga(f))
                quante += len(con_valore(f))
        self.assertGreaterEqual(quante, 45)              # il giro vede davvero le opzioni di tutte le righe

    def test_abbreviata_ripetuta_vuota(self):
        for nome, p, parole, f in self.tutti():
            for a in con_valore(f):
                opz = a.option_strings[-1]
                with self.subTest(cli=nome, comando=parole, opzione=opz):
                    self.rifiutata(p, parole + riga(f, a, [opz[:-1], *valore(a)]))
                    if not isinstance(a, argparse._AppendAction):
                        self.assertIn("più di una volta", self.rifiutata(
                            p, parole + riga(f, a, [opz, *valore(a), opz, *valore(a)])))
                    for vuoto in ("", " ", "\t"):
                        self.rifiutata(p, parole + riga(f, a, [opz, *valore(a, vuoto)]))
                    for vuoto in ("=", "=--"):
                        self.rifiutata(p, parole + riga(f, a, [opz + vuoto]))


class TestSegretoMaiRipetuto(unittest.TestCase):
    """Un segreto scritto per errore dove va un altro valore non torna nell'uscita (registro della CI, storico)."""

    def test_in_ogni_opzione(self):
        with tempfile.TemporaryDirectory() as d:
            prima = os.getcwd()
            os.chdir(d)                             # alcune righe scrivono un file col nome dato
            try:
                for nome in CLI:
                    for parole, f in foglie(parser_vero(nome)):
                        for a in con_valore(f) + [a for a in f._actions if not a.option_strings]:
                            opz = a.option_strings[-1:] if a.option_strings else []
                            with self.subTest(cli=nome, comando=parole, opzione=a.dest):
                                rc, testo = prova(nome, parole + riga(f, a, [*opz, *valore(a, SEGRETO)]))
                                if a.dest != "uscita":          # un nome di file nuovo e' valido
                                    self.assertNotEqual(rc, 0)
                                self.assertNotIn(SEGRETO, testo)
                                if os.path.exists(SEGRETO):
                                    os.remove(SEGRETO)         # il giro dopo lo leggerebbe
            finally:
                os.chdir(prima)

    def test_percorso_non_regolare(self):
        with tempfile.TemporaryDirectory() as d:
            dove = os.path.join(d, SEGRETO)
            os.mkdir(dove)
            for argv in (["verifica", dove], ["crea", "--registro", dove, "--impresa", "LEI:1", "--al", "x", "--uscita", "y"]):
                rc, testo = prova("fascicolo", argv)
                self.assertEqual((rc, "not a regular file" in testo, SEGRETO in testo), (2, True, False), testo)

    def test_fuori_posto(self):
        for nome in CLI:
            for parole, f in foglie(parser_vero(nome)):
                for argv in (parole + riga(f, None, [SEGRETO]), parole + riga(f, None, ["--" + SEGRETO]),
                             parole + riga(f, None, ["--ignota=" + SEGRETO]), [SEGRETO], [*parole, SEGRETO]):
                    with self.subTest(cli=nome, argv=argv):
                        rc, testo = prova(nome, argv)
                        self.assertNotEqual(rc, 0)
                        self.assertNotIn(SEGRETO, testo)


class TestFileDati(unittest.TestCase):
    FILE = {"file", "seme", "lista", "fascicolo", "registro", "ricevuta", "documento", "chiave_file", "controllo_file", "diff"}

    def test_fifo_e_dispositivo(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            speciali = [os.devnull]                 # su Windows NUL; altrove anche una FIFO e un file senza fine
            if os.name != "nt":
                speciali += [os.path.join(d, "fifo"), "/dev/zero"]
                os.mkfifo(speciali[1])
            for nome in set(CLI) - {"servizio_vcapi"}:
                for parole, f in foglie(parser_vero(nome)):
                    for a in f._actions:
                        if a.dest not in self.FILE:
                            continue
                        for che in speciali:
                            with self.subTest(cli=nome, comando=parole, opzione=a.dest, file=che):
                                opz = a.option_strings[-1:] if a.option_strings else []
                                argv = parole + riga(f, a, [*opz, che])
                                mod = CLI_MODULI[nome]
                                # un processo a parte: se si ferma sulla FIFO lo chiude il tempo massimo
                                r = subprocess.run([sys.executable, "-m", mod, *argv], cwd=os.path.join(QUI, ".."),
                                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
                                self.assertEqual(r.returncode, 2, r.stderr[-300:])
                                self.assertNotIn(b"Traceback", r.stderr)

    def test_cartella(self):
        with tempfile.TemporaryDirectory() as d:
            for nome in set(CLI) - {"servizio_vcapi"}:
                for parole, f in foglie(parser_vero(nome)):
                    for a in f._actions:
                        if a.dest in self.FILE:
                            opz = a.option_strings[-1:] if a.option_strings else []
                            with self.subTest(cli=nome, comando=parole, opzione=a.dest):
                                self.assertEqual(prova(nome, parole + riga(f, a, [*opz, d]))[0], 2)


CLI_MODULI = {"vc": "originwitness.vc", "fascicolo": "originwitness.fascicolo", "ocds": "originwitness.legalita.ocds",
              "controlla_elenco": "originwitness.legalita.controlla_elenco", "gfc": "originwitness.bilancio.gfc",
              "dichiara_lettura": "originwitness.legalita.dichiara_lettura",
              "proponi": "originwitness.ai.proponi"}


class TestFilePrivati(unittest.TestCase):
    """--seme, --chiave-file, --controllo-file: leggibili dal solo proprietario, o non si usano."""

    def segreti(self):
        for nome in set(CLI) - {"servizio_vcapi"}:
            for parole, f in foglie(parser_vero(nome)):
                for a in f._actions:
                    if a.dest in ("seme", "chiave_file", "controllo_file"):
                        yield nome, parole, f, a

    def chiave(self, d):
        import test_fascicolo as T
        k, VALIDI["fascicolo"] = os.path.join(d, "k"), os.path.join(d, "f")
        self.addCleanup(VALIDI.pop, "fascicolo")
        with open(VALIDI["fascicolo"], "wb") as fh:
            fh.write(T.nuovo())
        file_privato.scrivi(k, bytes(range(32)))
        return k

    # ogni sistema ha la sua prova: definita solo li', mai saltata (la CI ferma ogni test saltato)
    if os.name != "nt":
        def test_modo(self):
            quanti = 0
            with tempfile.TemporaryDirectory() as d:
                k = self.chiave(d)
                for modo in (0o640, 0o604, 0o620, 0o644):
                    os.chmod(k, modo)
                    for nome, parole, f, a in self.segreti():
                        with self.subTest(cli=nome, comando=parole, opzione=a.dest, modo=oct(modo)):
                            rc, testo = prova(nome, parole + riga(f, a, [a.option_strings[-1], k]))
                            self.assertEqual(rc, 2)
                            self.assertIn("permission", testo)
                            quanti += 1
                self.assertGreaterEqual(quanti, 28)
                link = os.path.join(d, "link")
                os.chmod(k, 0o600)
                os.symlink(k, link)
                for nome, parole, f, a in self.segreti():       # mai attraverso un collegamento
                    with self.subTest(cli=nome, comando=parole, opzione=a.dest, link=True):
                        rc, testo = prova(nome, parole + riga(f, a, [a.option_strings[-1], link]))
                        self.assertEqual((rc, a.option_strings[-1] in testo), (2, True))

    if sys.platform == "darwin":
        def test_lista_di_accesso_macos(self):
            import subprocess
            with tempfile.TemporaryDirectory() as d:
                k = self.chiave(d)
                subprocess.run(["/bin/chmod", "+a", "everyone allow read", k], check=True)
                self.assertEqual(stat.S_IMODE(os.stat(k).st_mode), 0o600)       # il modo da solo non lo mostra
                for nome, parole, f, a in self.segreti():
                    rc, testo = prova(nome, parole + riga(f, a, [a.option_strings[-1], k]))
                    self.assertEqual((rc, "access-list" in testo), (2, True), testo)

    if os.name == "nt":
        def test_lista_di_accesso_windows(self):
            import subprocess
            with tempfile.TemporaryDirectory() as d:
                k = self.chiave(d)
                subprocess.run(["icacls", k, "/grant", "*S-1-1-0:R"], check=True, capture_output=True)
                for nome, parole, f, a in self.segreti():
                    rc, testo = prova(nome, parole + riga(f, a, [a.option_strings[-1], k]))
                    self.assertEqual((rc, "permission" in testo), (2, True), testo)


class TestScritture(unittest.TestCase):
    """os.write puo' scrivere meno byte di quelli chiesti: il file e' intero o non c'e'."""

    @staticmethod
    def a_pezzi(vera=os.write):
        return lambda fd, dati: vera(fd, bytes(dati)[:7])

    def test_file_privato_a_pezzi(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f")
            with mock.patch("os.write", self.a_pezzi()):
                file_privato.scrivi(p, bytes(range(100)))
            with open(p, "rb") as fh:
                self.assertEqual(fh.read(), bytes(range(100)))

    def test_file_privato_disco_pieno(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f")
            with mock.patch("os.write", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
                file_privato.scrivi(p, b"x")
            self.assertEqual(os.listdir(d), [])          # niente mezzo seme con il nome giusto

    def test_registro_a_pezzi_e_disco_pieno(self):
        import test_registro as TR
        with tempfile.TemporaryDirectory() as d:
            r = os.path.join(d, "r.jsonl")
            with mock.patch("os.write", self.a_pezzi()):
                registro.aggiungi(r, TR.iscr())
                registro.aggiungi(r, TR.att())
            with open(r, "rb") as fh:
                prima = fh.read()
            self.assertEqual(len(registro.leggi(prima)), 2)
            vera, volte = os.write, []

            def pieno(fd, dati):
                volte.append(1)
                if len(volte) > 1:
                    raise OSError(28, "No space left on device")
                return vera(fd, bytes(dati)[:7])
            with mock.patch("os.write", pieno), self.assertRaises(OSError):
                registro.aggiungi(r, TR.rev(2, "2026-06-01"))
            with open(r, "rb") as fh:
                self.assertEqual(fh.read(), prima)       # nessuna mezza riga in fondo alla catena


class TestBase64UnaGrafia(unittest.TestCase):
    """Gli stessi byte hanno una sola scrittura: con i bit finali diversi da zero, o byte in coda, e' un rifiuto."""

    @staticmethod
    def altra_grafia(s, alfabeto):
        corpo = s.rstrip("=")
        i = alfabeto.index(corpo[-1])
        return corpo[:-1] + alfabeto[i + 1] + s[len(corpo):]

    STD = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    URL = STD[:-2] + "-_"

    def test_digest_delle_risorse(self):
        for alg, n in (("sha256", 32), ("sha512", 64)):
            b = base64.b64encode(bytes(n)).decode()
            v = {"id": "https://example.org/x", "digestSRI": f"{alg}-{b}"}
            credenziale._risorse(v)
            with self.assertRaises(credenziale.CredenzialeNonValida):
                credenziale._risorse(dict(v, digestSRI=f"{alg}-{self.altra_grafia(b, self.STD)}"))
        m = "u" + base64.urlsafe_b64encode(b"\x12\x20" + bytes(32)).decode().rstrip("=")
        self.assertTrue(credenziale._digest_multibase(m))
        self.assertFalse(credenziale._digest_multibase(self.altra_grafia(m, self.URL)))

    def test_lista_di_stato(self):
        for n in range(1, 40):       # si cerca una lista la cui scrittura ha bit finali
            bits = bytearray(stato.MIN_BIT // 8)
            bits[:n] = range(n)
            c = stato.codifica(bits)
            self.assertEqual(stato.espandi(c), bytes(bits))
            if len(c[1:]) % 4:
                with self.assertRaises(stato.StatoNonValido):
                    stato.espandi(self.altra_grafia(c, self.URL))
                return
        self.fail("nessuna lunghezza con bit finali: il caso non e' stato provato")

    def test_marca_rfc3161(self):
        import test_tsa_firma_token_20261217 as TK
        t = TK.FirmaDelToken()
        self.addCleanup(t.doCleanups)
        t.setUp()
        tsr = t.risposta("sha256")
        buona = base64.b64encode(tsr).decode()

        def v(testo):
            return marca.verifica_rfc3161(TK.D, {"tipo": "rfc3161", "tsr_b64": testo}, t.p("ca.crt"))
        self.assertIs(v(buona), True)
        for coda in (b"\0", b"\0\0", b"altro documento"):
            self.assertIs(v(base64.b64encode(tsr + coda).decode()), False, coda)
        # una marca con bit finali: se questa non ne ha, con i byte in coda (rifiuto della grafia, non della coda)
        con_bit = next(x for x in (base64.b64encode(tsr + b"\0" * n).decode() for n in range(3)) if x.endswith("="))
        with self.assertRaisesRegex(ValueError, "canonico"):
            v(self.altra_grafia(con_bit, self.STD))
        for storta in (buona + "\n", buona[:8] + " " + buona[8:], buona + "\u00e9"):
            with self.assertRaises(ValueError):
                v(storta)


class TestViolazionePrimaDiMancante(unittest.TestCase):
    """A coppie: un documento gia' provato falso resta «non valido» (1) anche se manca un file accanto (2)."""

    def test_fascicolo(self):
        import test_fascicolo as T
        buono = T.nuovo()
        with tempfile.TemporaryDirectory() as d:
            def scrivi(n, b):
                with open(os.path.join(d, n), "wb") as fh:
                    fh.write(b)
                return os.path.join(d, n)
            fb, ff = scrivi("b", buono), scrivi("f", buono.replace(b'"positivo_dichiarato"', b'"negativo_dichiarato"', 1))
            self.assertNotEqual(buono, buono.replace(b'"positivo_dichiarato"', b'"negativo_dichiarato"', 1))
            manca = os.path.join(d, "manca")
            for opz in ("--registro", "--chiave-file", "--controllo-file"):
                with self.subTest(opzione=opz):
                    self.assertEqual(prova("fascicolo", ["verifica", fb, opz, manca])[0], 2)
                    rc, testo = prova("fascicolo", ["verifica", ff, opz, manca])
                    self.assertEqual(rc, 1, testo)
                    self.assertIn("non_valido", testo)
                    self.assertIn(opz, testo)            # il file che manca resta detto

    @TU.serve
    def test_forma_e_firma(self):
        c = json.loads(json.dumps(TU.F.firma({"@context": [credenziale.CONTESTO], "type": ["VerifiableCredential"],
                                              "issuer": TU.F.did_key(TU.SEME), "validFrom": TU.DAL,
                                              "credentialSubject": {"id": "urn:x:1"}}, TU.SEME)))
        c["validFrom"] = "2999-01-01T00:00:00Z"               # non ancora valida E alterata dopo la firma
        self.assertTrue([x for x in credenziale.verifica(c)["errors"] if "firma non valida" in x])

    @TU.serve
    def test_credenziale(self):
        from originwitness.vc import uscite
        c = uscite.credenziale_di("ricevuta", TU.ricevuta(), TU.SEME, "urn:uuid:00000000-0000-4000-8000-000000000001",
                                  TU.DAL)
        falsa = json.loads(json.dumps(c))
        falsa["credentialSubject"]["esito"] = "non_iscritta"
        with tempfile.TemporaryDirectory() as d:
            def scrivi(n, x):
                with open(os.path.join(d, n), "w", encoding="utf-8") as fh:
                    json.dump(x, fh)
                return os.path.join(d, n)
            fb, ff, manca = scrivi("b", c), scrivi("f", falsa), os.path.join(d, "manca")
            self.assertEqual(prova("vc", ["verifica", "--file", fb])[0], 0)
            for opz in ("--lista", "--fascicolo"):
                with self.subTest(opzione=opz):
                    self.assertEqual(prova("vc", ["verifica", "--file", fb, opz, manca])[0], 2)
                    rc, testo = prova("vc", ["verifica", "--file", ff, opz, manca])
                    self.assertEqual(rc, 1, testo)
                    self.assertIn(opz, testo)


if __name__ == "__main__":
    unittest.main()
