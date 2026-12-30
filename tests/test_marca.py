"""Test di originwitness/legalita/marca.py, senza rete. tests/vettori_rfc3161/: una risposta RFC 3161 per l'impronta di una
frase di prova, firmata da una TSA di prova fatta qui con `openssl ts` (genera.sh; chiavi cancellate), e i suoi due
certificati (SHA256SUMS accanto). Nessun dato di terzi. Le chiamate di rete si sostituiscono con funzioni finte."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import base64, hashlib, os, random, shutil, sys, unittest
from unittest import mock

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.base._nucleo import openssl as O  # noqa: E402
from originwitness.legalita import marca as M  # noqa: E402

V = os.path.join(QUI, "vettori_rfc3161")
IMPRONTA = hashlib.sha256(b"prova marca dei test 2026-12-29").hexdigest()
with open(os.path.join(V, "prova.tsr"), "rb") as _f:
    TSR = _f.read()


def leggi(nome):
    with open(os.path.join(V, nome), "rb") as f:
        return f.read()
OPENSSL = shutil.which("openssl") is not None
SENZA_OPENSSL = "openssl assente su questo sistema"


def catena(cartella):
    p = os.path.join(cartella, "catena.pem")
    with open(p, "wb") as f:
        for n in ("prova_radice.pem", "prova_tsa.crt"):
            f.write(leggi(n))
    return p


class Vettori(unittest.TestCase):
    def test_sha256sums(self):
        righe = leggi("SHA256SUMS").decode().splitlines()
        for riga in righe:
            h, nome = riga.split("  ", 1)
            self.assertEqual(hashlib.sha256(leggi(nome)).hexdigest(), h, nome)
        # tutti e soli i vettori: un file aggiunto alla cartella senza la sua impronta si vede
        self.assertEqual(sorted([r.split("  ", 1)[1] for r in righe] + ["SHA256SUMS", "genera.sh"]), sorted(os.listdir(V)))

    def test_nessun_dato_di_persone_nei_vettori(self):
        # i vettori di prima erano di una TSA pubblica e portavano l'indirizzo e-mail personale del suo gestore
        for nome in os.listdir(V):
            dati = leggi(nome)
            if nome.endswith((".pem", ".crt")):          # anche dentro il DER del certificato
                dati += base64.b64decode(b"".join(x for x in dati.splitlines() if not x.startswith(b"-----")))
            self.assertNotRegex(dati, rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}", nome)
            for parola in (b"freetsa", b"gmail", b"mailbox"):
                self.assertNotIn(parola, dati.lower(), (nome, parola))


class Richiesta(unittest.TestCase):
    def test_der_noto(self):
        q = M.richiesta_tsq(IMPRONTA, 123456789)
        self.assertEqual(q[:2], b"\x30\x3f")   # 3 + 51 + 6 + 3 byte
        self.assertIn(bytes.fromhex(IMPRONTA), q)
        self.assertTrue(q.endswith(b"\x02\x04\x07\x5b\xcd\x15\x01\x01\xff"))

    def test_nonce_con_bit_alto_resta_positivo(self):
        q = M.richiesta_tsq(IMPRONTA, 0x80)
        self.assertTrue(q.endswith(b"\x02\x02\x00\x80\x01\x01\xff"))

    @unittest.skipUnless(OPENSSL, SENZA_OPENSSL)
    def test_openssl_la_legge(self):
        import tempfile, subprocess
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "q.tsq")
            with open(f, "wb") as w:
                w.write(M.richiesta_tsq(IMPRONTA, 2 ** 63 + 5))
            r = subprocess.run(["openssl", "ts", "-query", "-in", f, "-text"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Hash Algorithm: sha256", r.stdout)
        self.assertIn("Certificate required: yes", r.stdout)
        self.assertIn("53 b2 c0 55 96 99 6e df", r.stdout)

    def test_argomenti_chiusi(self):
        for d in ("E" * 64, "0" * 63, None, b"0" * 64):
            with self.assertRaises(ValueError):
                M.richiesta_tsq(d, 1)
        for n in (0, -1, 2 ** 64, True, 1.0, None):
            with self.assertRaises(ValueError):
                M.richiesta_tsq(IMPRONTA, n)


@unittest.skipUnless(OPENSSL, SENZA_OPENSSL)
class Rfc3161(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()
        self.ca = catena(self.d)
        self.marca = {"tipo": "rfc3161", "tsa": M.TSA_PREDEFINITA, "tsr_b64": base64.b64encode(TSR).decode()}

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_marca_vera_verificata(self):
        self.assertTrue(M.verifica_rfc3161(IMPRONTA, self.marca, self.ca))

    def test_impronta_diversa_o_firma_alterata(self):
        self.assertFalse(M.verifica_rfc3161("0" * 64, self.marca, self.ca))
        for pos in (-10, -300, len(TSR) // 2):
            b = bytearray(TSR)
            b[pos] ^= 1
            m = dict(self.marca, tsr_b64=base64.b64encode(bytes(b)).decode())
            self.assertFalse(M.verifica_rfc3161(IMPRONTA, m, self.ca), pos)

    def test_certificato_sbagliato(self):
        solo_radice = os.path.join(self.d, "radice.pem")
        shutil.copy(os.path.join(V, "prova_tsa.crt"), solo_radice)      # il certificato della TSA non è una radice
        self.assertFalse(M.verifica_rfc3161(IMPRONTA, self.marca, solo_radice))

    def test_senza_certificato_mai_verificata(self):
        for ca in (None, "", os.path.join(self.d, "manca.pem")):
            with self.assertRaises(ValueError):
                M.verifica_rfc3161(IMPRONTA, self.marca, ca)
        self.assertTrue(M.verifica_rfc3161(IMPRONTA, {k: v for k, v in self.marca.items() if k != "tsa"}, self.ca))
        for m in (dict(self.marca, verificata=True), dict(self.marca, tsa=None), dict(self.marca, **{"": 1}),
                  {}, {"tipo": "opentimestamps", "tsr_b64": "x"}, dict(self.marca, tsr_b64=None), None):
            with self.assertRaises(ValueError):
                M.verifica_rfc3161(IMPRONTA, m, self.ca)
        with self.assertRaises(Exception):
            M.verifica_rfc3161(IMPRONTA, dict(self.marca, tsr_b64="non base64!"), self.ca)

    def test_marca_solo_se_la_risposta_e_per_questa_impronta(self):
        m = ottieni(IMPRONTA, TSR)
        self.assertEqual(m["tsr_b64"], self.marca["tsr_b64"])
        with self.assertRaises(M.MarcaNonOttenuta):
            ottieni("1" * 64, TSR)
        for risposta in (b"<html>errore</html>", b"\x30\x03\x02\x01\x02", TSR[:200]):
            with self.assertRaises(M.MarcaNonOttenuta):
                ottieni(IMPRONTA, risposta)

    def test_testo_libero_della_tsa_non_scrive_i_fatti(self):
        # revisione del 4/12/2026: openssl stampa il testo libero della TSA (statusString) così com'è; con un a capo
        # dentro, una risposta di RIFIUTO scriveva «Status: Granted.» e un finto «TST info» e usciva come marca
        def righe(d):
            b = bytes.fromhex(d)
            return "".join("    %04x - %s-%s   ................\n" % (o, " ".join("%02x" % x for x in b[o:o + 8]),
                           " ".join("%02x" % x for x in b[o + 8:o + 16])) for o in (0, 16))
        def risposta(stato, testo, gettone=b""):
            info = stato + (M._der(0x30, M._der(0x0C, testo)) if testo is not None else b"")
            return M._der(0x30, M._der(0x30, info) + gettone)
        altra = "0" * 64
        def finto(d, capo):
            return ("x" + capo + "Status: Granted." + capo + capo + "TST info:" + capo + "Message data:" + capo
                    + righe(d).replace("\n", capo) + "Time stamp: Nov 30 22:57:57 2026 GMT" + capo).encode()
        gettone = TSR[9:]
        self.assertEqual(TSR[:9], bytes.fromhex("30820683" "3003020100"))        # busta, poi status 0 senza testo
        self.assertEqual(ottieni(IMPRONTA, risposta(b"\x02\x01\x00", None, gettone))["tsr_b64"],
                         base64.b64encode(risposta(b"\x02\x01\x00", None, gettone)).decode())
        # un testo libero innocuo resta ammesso (alcune TSA scrivono «Operation Okay»): marca ottenuta e verificata
        buona = risposta(b"\x02\x01\x00", b"Operation Okay", gettone)
        m = ottieni(IMPRONTA, buona)
        self.assertTrue(M.verifica_rfc3161(IMPRONTA, m, self.ca))
        casi = {"rifiuto con testo che imita": (IMPRONTA, risposta(b"\x02\x01\x02", finto(IMPRONTA, "\n"))),
                "rifiuto semplice": (IMPRONTA, risposta(b"\x02\x01\x02", b"no")),
                "rifiuto senza testo": (IMPRONTA, risposta(b"\x02\x01\x02", None)),
                "concessa per un'altra impronta, testo che imita": (altra, risposta(b"\x02\x01\x00", finto(altra, "\n"), gettone)),
                "lo stesso con a capo \\r\\n": (altra, risposta(b"\x02\x01\x00", finto(altra, "\r\n"), gettone)),
                "lo stesso con solo \\r": (altra, risposta(b"\x02\x01\x00", finto(altra, "\r"), gettone)),
                "testo con un a capo": (IMPRONTA, risposta(b"\x02\x01\x00", b"a\nb", gettone)),
                "testo con DEL": (IMPRONTA, risposta(b"\x02\x01\x00", b"a\x7fb", gettone)),
                "testo non UTF8String": (IMPRONTA, M._der(0x30, M._der(0x30, b"\x02\x01\x00" + M._der(0x30, M._der(0x13, b"ok"))) + gettone)),
                "testo e poi failInfo": (IMPRONTA, M._der(0x30, M._der(0x30, b"\x02\x01\x00" + M._der(0x30, M._der(0x0C, b"ok")) + b"\x03\x02\x07\x80") + gettone)),
                "due testi, il secondo con un a capo": (IMPRONTA, M._der(0x30, M._der(0x30, b"\x02\x01\x00" + M._der(0x30, M._der(0x0C, b"ok") + M._der(0x0C, b"a\nb"))) + gettone)),
                "failInfo con granted": (IMPRONTA, M._der(0x30, M._der(0x30, b"\x02\x01\x00\x03\x02\x07\x80") + gettone)),
                "granted con modifiche": (IMPRONTA, risposta(b"\x02\x01\x01", None, gettone)),
                "stato 0 su due byte": (IMPRONTA, risposta(b"\x02\x02\x00\x00", None, gettone)),
                "busta troncata": (IMPRONTA, TSR[:8]),
                "vuota": (IMPRONTA, b""),
                "lunghezza indefinita": (IMPRONTA, b"\x30\x80" + TSR[4:] + b"\x00\x00")}
        # la lettura del DER, da sola: lo stato sta DENTRO il PKIStatusInfo, e la busta è intera
        for nome, r, atteso in (("status 0", "30053003020100", True), ("testo vuoto", "3009300702010030020c00", True),
                                ("due testi", "300d300b02010030060c026f6b0c00", True),
                                ("lunghezza su due byte", "308106308103020100", True),
                                ("status fuori dal PKIStatusInfo", "30053000020100", False),
                                ("status a cavallo della fine", "3005300202010000", False),
                                ("busta più lunga dei byte", TSR[:9].hex(), False),
                                ("lunghezza su cinque byte", "3085000000000530" "03020100", False),
                                ("lunghezza indefinita dentro", "300730800201000000", False),
                                ("testo a lunghezza indefinita", "300b300902010030040c800000", False),
                                ("non una SEQUENCE", "31053003020100", False), ("dentro non una SEQUENCE", "30053103020100", False),
                                ("lunghezza su quattro byte", "3084000000053003020100", True),
                                ("testo e poi failInfo", "300e300c02010030040c026f6b030100", False),
                                ("testo in un SET", "3009300702010031020c00", False),
                                ("testo con un a capo", "300b300902010030040c02610a", False),
                                ("testo con U+001F", "300b300902010030040c02611f", False),
                                ("un solo byte", "30", False), ("due byte, lunghezza che manca", "3081", False),
                                ("PKIFreeText a lunghezza indefinita in coda", "300730050201003080", False),
                                ("testo PrintableString", "300b300902010030041302" "6f6b", False)):
            self.assertIs(M._stato_concesso(bytes.fromhex(r)), atteso, nome)
        for nome, (d, r) in casi.items():
            with self.subTest(nome):
                with self.assertRaises(M.MarcaNonOttenuta):
                    ottieni(d, r)
                for dd in {d, IMPRONTA}:
                    self.assertFalse(M.verifica_rfc3161(dd, dict(self.marca, tsr_b64=base64.b64encode(r).decode()), self.ca))

    def test_nonce_della_richiesta(self):
        """RFC 3161 §2.4.2: il nonce della richiesta torna uguale. Fino al 29/12/2026 qualunque nonce era accettato."""
        self.assertEqual(ottieni(IMPRONTA, TSR)["tsr_b64"], self.marca["tsr_b64"])                      # controllo
        r = random.Random(3161)
        diversi = [NONCE + 1, NONCE - 1, 1, 0x62, 2 ** 63, NONCE & 0xFFFFFFFF, *(NONCE ^ 1 << k for k in range(62)),
                   *(r.randrange(1, 2 ** 63) for _ in range(20))]
        with mock.patch.object(M, "_controlla", lambda *a: (M.NOT_ESTABLISHED, "no_trust_anchor")):      # firma già provata sopra
            self.assertEqual(ottieni(IMPRONTA, TSR)["tipo"], "rfc3161")
            for n in diversi:
                with self.assertRaisesRegex(M.MarcaNonOttenuta, "nonce diverso", msg=hex(n)):
                    ottieni(IMPRONTA, TSR, n)
        with self.assertRaisesRegex(M.MarcaNonOttenuta, "nonce diverso"):
            ottieni(IMPRONTA, TSR, NONCE + 1)

    def test_nonce_subito_dopo_l_ora(self):
        """RFC 3161 §2.4.2: accuracy e ordering sono facoltativi. Il nonce si cerca dal primo campo dopo genTime, e solo lì."""
        n = M._intero(NONCE)[2:]
        prima = [(0x02, b"\x01"), (0x06, b"\x2a\x03"), (0x30, b""), (0x02, b"\x07"), (0x18, b"20261130225757Z")]
        with mock.patch.object(M, "_controlla", lambda *a: (M.NOT_ESTABLISHED, "no_trust_anchor")):
            for dopo in ([(0x02, n)], [(0x30, b""), (0x02, n)], [(0x01, b"\xff"), (0x02, n)], [(0x02, n), (0xA0, b"")]):
                with mock.patch.object(M, "_tst_fields", lambda tsr, dopo=dopo: prima + dopo):
                    self.assertEqual(ottieni(IMPRONTA, TSR)["tipo"], "rfc3161", dopo)
            for dopo, motivo in (([], "non riporta"), ([(0x30, b"")], "non riporta"), ([(0x02, n), (0x02, n)], "nonce diverso"),
                                 ([(0x02, b"\x07")], "nonce diverso"), ([(0x04, n)], "non riporta")):
                with mock.patch.object(M, "_tst_fields", lambda tsr, dopo=dopo: prima[:3] + [(0x02, n)] + prima[4:] + dopo):   # il numero di serie uguale al nonce non conta
                    with self.assertRaisesRegex(M.MarcaNonOttenuta, motivo, msg=dopo):
                        ottieni(IMPRONTA, TSR)

    def test_la_richiesta_inviata_contiene_solo_l_impronta(self):
        visto = {}

        def post(u, dati, tipo):
            visto.update(u=u, dati=dati, tipo=tipo)
            return TSR
        with mock.patch.object(M.secrets, "randbits", lambda n: NONCE - 1):
            M.marca_rfc3161(IMPRONTA, post=post)
        self.assertEqual(visto["tipo"], "application/timestamp-query")
        self.assertIn(bytes.fromhex(IMPRONTA), visto["dati"])
        self.assertIn(M._intero(NONCE), visto["dati"])           # il nonce che poi si pretende di ritorno è quello inviato
        self.assertLess(len(visto["dati"]), 80)


NONCE = 0x6232BC32323090E2                              # quello di prova.tsr (openssl ts -reply -text)


def ottieni(impronta, risposta, nonce=NONCE):
    """marca_rfc3161 con questa risposta della TSA alla richiesta con quel nonce"""
    with mock.patch.object(M.secrets, "randbits", lambda n: nonce - 1):
        return M.marca_rfc3161(impronta, post=lambda *a: risposta)


def attesa(uri=b"https://calendario.example"):
    def lungo(b):                                       # lunghezza a gruppi di 7 bit
        n = len(b)
        return (bytes([n]) if n < 128 else bytes([n & 127 | 128, n >> 7])) + b
    return b"\x00" + M.OTS_IN_ATTESA + lungo(lungo(uri))


# la forma che danno i calendari pubblici: append, sha256, bivio, attestazione in attesa. Byte inventati.
RISPOSTA_OTS = b"\xf0\x10" + b"x" * 16 + b"\x08\xf1\x04abcd\xf0\x08" + b"y" * 8 + attesa()


class Ots(unittest.TestCase):
    def test_risposta_del_calendario_controllata(self):
        """29/12/2026: qualunque risposta (una pagina d'errore con codice 200, zero byte) diventava una marca «in attesa»."""
        url = attesa()[10:]
        buone = [attesa(b"https://" + b"c" * n) for n in (118, 119, 120, 121, 200, 992)] + [RISPOSTA_OTS, attesa(), b"\xff" + attesa() + b"\x08" + attesa(), b"\x08\xff\x02" + attesa() + b"\xff" + attesa() + attesa(),
                 b"\xff\x00" + b"\x05\x88\x96\x0d\x73\xd7\x19\x01" + b"\x03\x80\x80\x01" + attesa()]     # e una già in un blocco
        cattive = [b"", b"x", b"<html>errore</html>", b"{}", b"\xf0\x10" + b"x" * 16, b"\x07" + attesa(), b"\xff\xff" + attesa() * 3,
                   b"\xf0\x00" + attesa(), attesa(b"http://calendario.example"), attesa(b"https://"), attesa(b"https://c.example/?q=1"), attesa(b"https://" + b"c" * 993),
                   b"\x00" + b"\x05\x88\x96\x0d\x73\xd7\x19\x01" + b"\x03\x80\x80\x01",                     # nessuna attesa
                   attesa()[:9] + bytes([url[0]]) + b"\x05" + url[1:], b"\xf0\xff\xff\xff\xff\xff\x7f" + attesa()]
        cattive += [b[:k] for b in buone for k in range(len(b))] + [b + c for b in buone for c in (b"\0", b"\n", b)]
        # ai due lati di ogni limite e di ogni codice
        ignota = b"\x00" + b"\1" * 8
        buone += [b"\xf0\x01x" + attesa(), b"\xf1\x80\x20" + b"x" * 4096 + attesa(), b"\xff" + ignota + b"\x00" + attesa(),
                  b"\xff" + ignota + b"\x80\x40" + b"x" * 8192 + attesa()] + [bytes([k]) + attesa() for k in (2, 3, 8, 0x67, 0xf2, 0xf3)]
        cattive += [b"\xf1\x81\x20" + b"x" * 4097 + attesa(), b"\xff" + ignota + b"\x81\x40" + b"x" * 8193 + attesa()]
        cattive += [bytes([k]) + attesa() for k in range(1, 256) if k not in (2, 3, 8, 0x67, 0xf2, 0xf3)]
        cattive += [b"\x00" + M.OTS_IN_ATTESA + bytes([len(url), n]) + url[1:] for n in (len(url) - 2, len(url))]
        buone += [b"\xf0\x81\x80\x80\x80\x00x" + attesa()]                       # una lunghezza su cinque gruppi, il tetto; su sei no
        cattive += [b"\xf0\x81\x80\x80\x80\x80\x00x" + attesa()]
        for b in buone:
            self.assertEqual(base64.b64decode(M.marca_ots(IMPRONTA, post=lambda *a, b=b: b)["ots_b64"])[-len(b):], b)
        for b in cattive:
            with self.assertRaises(M.MarcaNonOttenuta, msg=b):
                M.marca_ots(IMPRONTA, post=lambda *a, b=b: b)
        import random
        rnd = random.Random(20261229)
        for _ in range(3000):                                          # byte a caso: mai un'altra eccezione
            b = bytearray(RISPOSTA_OTS)
            for _ in range(rnd.randint(1, 3)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
            self.assertIn(M._prova_ots(bytes(b)), (True, False))

    def test_file_ots(self):
        visto = {}

        def post(u, dati, tipo):
            visto.update(u=u, dati=dati)
            return RISPOSTA_OTS
        m = M.marca_ots(IMPRONTA, "https://calendario.esempio/", post=post)
        self.assertEqual(visto["u"], "https://calendario.esempio/digest")
        self.assertEqual(visto["dati"], bytes.fromhex(IMPRONTA))
        raw = base64.b64decode(m["ots_b64"])
        self.assertTrue(raw.startswith(M.OTS_MAGIC + b"\x01\x08" + bytes.fromhex(IMPRONTA)))
        self.assertEqual(m["stato"], "in_attesa")

    def test_impronta_chiusa(self):
        with self.assertRaises(ValueError):
            M.marca_ots("x", post=lambda *a: RISPOSTA_OTS)


class Rete(unittest.TestCase):
    def test_solo_https(self):
        for u in ("http://freetsa.org/tsr", "ftp://x/y", "https:///tsr", "file:///etc/passwd"):
            with self.assertRaises(M.MarcaNonOttenuta):
                M._post(u, b"x", "application/timestamp-query")


@unittest.skipUnless(OPENSSL, SENZA_OPENSSL)
class MarcheCostruite(unittest.TestCase):
    """Fino al 29/12/2026 qui si accettavano un'estensione critica sconosciuta (N3) e un percorso con un emittente che la
    marca, pur nominandone altri, non nomina (N1, seconda forma), e si rifiutavano marche buone col firmatario indicato
    per identificativo di chiave. Già rifiutati anche prima: un certificato nominato fuori dal percorso (N1) e un'ora senza
    secondi, senza Z o con +0100 (N2)."""

    def setUp(self):
        import json
        import tempfile
        with open(os.path.join(V, "marche_costruite.json"), encoding="utf-8") as f:
            self.v = json.load(f)
        pezzi = [O._tlv(*p) for p in O._der_items(leggi("marche_costruite.der"))]
        self.ancora, self.estranea = pezzi[:2]
        self.assertEqual(len(pezzi), 2 + len(self.v["casi"]))
        for c, p in zip(self.v["casi"], pezzi[2:]):
            c["gettone"] = p
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ca = os.path.join(td.name, "ca.pem")
        self.impronta = hashlib.sha256(b"dati").hexdigest()

    def verifica(self, gettone, ancora=None):
        with open(self.ca, "wb") as f:
            f.write(b"-----BEGIN CERTIFICATE-----\n" + base64.encodebytes(ancora or self.ancora) + b"-----END CERTIFICATE-----\n")
        tsr = M._der(0x30, bytes.fromhex("3003020100") + gettone)
        return M.verifica_rfc3161(self.impronta, {"tipo": "rfc3161", "tsr_b64": base64.b64encode(tsr).decode()}, self.ca), tsr

    def test_solo_le_buone(self):
        self.assertEqual(sum(c["valida"] for c in self.v["casi"]), 8)
        for c in self.v["casi"]:
            with self.subTest(c["nome"], firmatario=c["firmatario"]):
                self.assertIs(self.verifica(c["gettone"], self.estranea if c["nome"] == "0 ancora estranea" else None)[0], c["valida"])

    def test_impronta_debole_oggi(self):
        """regola 5 del nucleo: una firma debole al giorno del controllo non vale, anche dove token_check la prende all'ora della marca"""
        g = next(c["gettone"] for c in self.v["casi"] if c["valida"])
        self.assertTrue(self.verifica(g)[0])
        with mock.patch.object(M, "weak_token_signature", lambda tsr, at: "debole"):
            self.assertFalse(self.verifica(g)[0])

    def test_ottenuta_solo_se_firmata(self):
        """prima una marca si teneva senza guardare la firma: un errore della TSA si scopriva solo alla verifica"""
        for c in self.v["casi"]:
            tsr = self.verifica(c["gettone"])[1]
            if c["valida"] or c["nome"].startswith(("N1", "0 ancora")):      # il percorso senza ancora non si giudica
                firmata, motivo = True, "non riporta il nonce"    # questi token non ne hanno
            else:
                firmata, motivo = False, "marca concessa per questa impronta e firmata"
            self.assertEqual(M._controlla(self.impronta, tsr, None) == (M.NOT_ESTABLISHED, "no_trust_anchor"), firmata, c["nome"])
            with self.assertRaisesRegex(M.MarcaNonOttenuta, motivo, msg=c["nome"]):
                M.marca_rfc3161(self.impronta, post=lambda *a, r=tsr: r)

    def test_ora_della_marca_e_firme_ammesse(self):
        """il percorso si giudica all'ora della marca (secondi interi) e senza certificati firmati su MD5 o SHA-1"""
        vero, visti = O.run_openssl, []

        def spia(args, **k):
            visti.append(list(args))
            return vero(args, **k)
        g = {c["nome"]: c["gettone"] for c in self.v["casi"]}["buona, ora con i millesimi"]
        with mock.patch.object(O, "run_openssl", spia):
            self.assertTrue(self.verifica(g)[0])
        percorsi = [a for a in visti if a[0] == "verify"]
        self.assertTrue(percorsi)
        for a in percorsi:
            self.assertEqual((a[a.index("-attime") + 1], a[1:5]), ("1798545600", ["-auth_level", "1", "-propquery", ""]))

    def test_openssl_che_non_parte(self):
        g = self.v["casi"][0]["gettone"]
        for motivo in ("not_started", "unknown_option"):      # il secondo: OpenSSL 1.1.1 (CI del 30/12/2026, macos-15-intel)
            with mock.patch.object(O, "run_openssl", side_effect=O.NotRun(motivo, "prova")):
                with self.assertRaisesRegex(M.MarcaNonOttenuta, "serve OpenSSL 3 o successivo .*LibreSSL"):
                    self.verifica(g)

    def test_ora_che_il_nucleo_non_legge(self):
        g = self.v["casi"][0]["gettone"]
        for motivo in O.TIME_REASONS:
            with mock.patch.object(M, "token_time", mock.Mock(side_effect=O.TokenTimeRefused(motivo))):
                self.assertFalse(self.verifica(g)[0], motivo)


class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026: la richiesta di marca seguiva i rinvii, anche verso http o verso un altro ospite."""

    def test_nessun_rinvio(self):
        from unittest import mock
        self.assertIsNone(M._SenzaRinvii().redirect_request(None, None, 302, "Found", {}, "http://altrove.example/"))
        visti = []

        class Apri:
            def open(self, req, timeout=None):
                raise OSError("rete finta")

        def finto(*gestori):
            visti.extend(gestori)
            return Apri()
        with mock.patch.object(M.urllib.request, "build_opener", finto), \
                mock.patch.object(M.urllib.request, "urlopen", side_effect=AssertionError("urlopen segue i rinvii")):
            with self.assertRaisesRegex(M.MarcaNonOttenuta, "OSError"):
                M._post("https://tsa.example/tsr", b"x", "application/timestamp-query")
        self.assertEqual(visti, [M._SenzaRinvii])

    def test_risposta_tagliata(self):
        # 29/12/2026: read(k) non segnala una risposta finita prima dei byte dichiarati; una marca a metà passava
        from unittest import mock

        def finto(dichiarati):
            class R:
                status, headers = 200, {} if dichiarati is None else {"Content-Length": str(dichiarati)}

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def read(self, k):
                    return b"0123456789"
            return lambda *g: type("Apri", (), {"open": lambda self, req, timeout=None: R()})()
        for dichiarati in (10, None, "x"):                       # assente o non numerico: non dice niente
            with mock.patch.object(M.urllib.request, "build_opener", finto(dichiarati)):
                self.assertEqual(M._post("https://tsa.example/tsr", b"x", "application/timestamp-query"), b"0123456789")
        with mock.patch.object(M, "MAX_RISPOSTA", 10), mock.patch.object(M.urllib.request, "build_opener", finto(20)):   # lunga il tetto, e tagliata
            with self.assertRaises(M.MarcaNonOttenuta):
                M._post("https://tsa.example/tsr", b"x", "application/timestamp-query")
        with mock.patch.object(M.urllib.request, "build_opener", finto(189)):
            with self.assertRaisesRegex(M.MarcaNonOttenuta, "ValueError"):
                M._post("https://tsa.example/tsr", b"x", "application/timestamp-query")


if __name__ == "__main__":
    unittest.main()
