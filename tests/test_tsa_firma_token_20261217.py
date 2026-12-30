"""La firma del token, non solo la catena (regola 5 del nucleo 0.5.0). `-auth_level 1` guarda i certificati: prima della correzione
un token firmato su SHA-1 o MD5 sotto una catena SHA-256 era verificato, e anche il token SHA-1 che scrive il suo
digestAlgorithm come sha1WithRSAEncryption (OpenSSL 3.0.22, 17/12/2026). Controllo positivo: SHA-256 verificato."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from originwitness.base._nucleo import openssl as O  # noqa: E402
from originwitness.legalita import marca  # noqa: E402

D = "cd" * 32
EXT = ("[ ca ]\nbasicConstraints = critical,CA:TRUE\nkeyUsage = critical,keyCertSign\n"
       "[ tsa ]\nextendedKeyUsage = critical,timeStamping\nbasicConstraints = CA:FALSE\n")


def run(*a):
    subprocess.run(["openssl", *a], check=True, capture_output=True, timeout=60)


def _tlv(tag, v):
    n = len(v)
    if n < 0x80:
        return bytes([tag, n]) + v
    k = (n.bit_length() + 7) // 8
    return bytes([tag, 0x80 | k]) + n.to_bytes(k, "big") + v


def con_oid(risp, oid_hex):
    """`risp` con `oid_hex` come digest del primo SignerInfo e in digestAlgorithms; nient'altro cambia"""
    def cat(els):
        return b"".join(_tlv(t, v) for t, v in els)
    kids = O._der_items(O._der_items(risp)[0][1])
    ci = O._der_items(kids[1][1])
    sd = O._der_items(O._der_items(ci[1][1])[0][1])
    si = O._der_items(O._der_items(sd[-1][1])[0][1])
    alg = _tlv(0x06, bytes.fromhex(oid_hex)) + cat(O._der_items(si[2][1])[1:])
    si[2], sd[1] = (0x30, alg), (0x31, _tlv(0x30, alg))
    sd[-1] = (0x31, _tlv(0x30, cat(si)))
    return _tlv(0x30, cat(kids[:1]) + _tlv(0x30, cat(ci[:1]) + _tlv(0xA0, _tlv(0x30, cat(sd)))))


OID = {"sha1": "2b0e03021a", "md5": "2a864886f70d0205", "sha224": "608648016503040204"}


def ubbidisce(risp, md):
    """OpenSSL 4.1 firma su SHA-256 anche con signer_digest = sha1 (misurato il 28/12/2026 con la 4.1.1): lì il token
    debole non nasce e non c'è nulla da rifiutare. Con le versioni prima della 4.1, su Linux, deve nascere."""
    kids = O._der_items(O._der_items(risp)[0][1])
    sd = O._der_items(O._der_items(O._der_items(kids[1][1])[1][1])[0][1])
    si = O._der_items(O._der_items(sd[-1][1])[0][1])
    fatto = O._der_items(si[2][1])[0][1].hex() == OID[md]
    v = subprocess.run(["openssl", "version"], check=True, capture_output=True, timeout=60).stdout.split()
    if not fatto and sys.platform == "linux" and v[0] == b"OpenSSL" and tuple(map(int, v[1].split(b".")[:2])) < (4, 1):
        raise AssertionError("%s: signer_digest = %s non ha dato quel token" % (v[1].decode(), md))
    return fatto


@unittest.skipUnless(shutil.which("openssl"), "openssl assente")
class FirmaDelToken(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d = td.name
        with open(self.p("e"), "w", encoding="utf-8") as f:
            f.write(EXT)
        for n, da in (("ca", ("-signkey", self.p("ca.key"))), ("tsa", ("-CA", self.p("ca.crt"), "-CAkey", self.p("ca.key")))):
            run("req", "-newkey", "rsa:3072", "-nodes", "-keyout", self.p(n + ".key"), "-out", self.p(n + ".csr"),
                "-subj", "/CN=" + n)
            run("x509", "-req", "-in", self.p(n + ".csr"), *da, "-set_serial", "9", "-sha256", "-days", "2", "-extfile",
                self.p("e"), "-extensions", n, "-out", self.p(n + ".crt"))
        run("ts", "-query", "-digest", D, "-sha256", "-cert", "-out", self.p("q"))

    def p(self, n):
        return os.path.join(self.d, n).replace(os.sep, "/")   # openssl: \ e' un escape

    def risposta(self, md):
        with open(self.p("serial"), "w", encoding="utf-8") as f:
            f.write("01\n")
        with open(self.p("c"), "w", encoding="utf-8") as f:
            f.write("[ t ]\nserial = %s\ncrypto_device = builtin\nsigner_cert = %s\nsigner_key = %s\nsigner_digest = %s\n"
                    "default_policy = 1.2.3.4\ndigests = sha256\ness_cert_id_alg = sha256\n"
                    % (self.p("serial"), self.p("tsa.crt"), self.p("tsa.key"), md))
        run("ts", "-reply", "-queryfile", self.p("q"), "-config", self.p("c"), "-section", "t", "-out", self.p("r"))
        with open(self.p("r"), "rb") as f:
            return f.read()

    def verifica(self, risp):
        return marca.verifica_rfc3161(D, {"tipo": "rfc3161", "tsr_b64": base64.b64encode(risp).decode()}, self.p("ca.crt"))

    def test_solo_sha2_firma_il_token(self):
        self.assertIs(self.verifica(self.risposta("sha256")), True)    # controllo positivo
        for md in ("sha1", "md5"):
            risp = self.risposta(md)
            if ubbidisce(risp, md):
                self.assertIs(self.verifica(risp), False, md)

    def test_sha1_con_altro_nome(self):
        self.assertIs(self.verifica(con_oid(self.risposta("sha1"), "2a864886f70d010105")), False)

    def test_sha224_fino_al_2028(self):
        """il giorno e' quello del controllo: SHA-224 e' ammesso fino al 31/12/2028 (ETSI TS 119 312 V2.1.1, tabella 1)"""
        risp = self.risposta("sha224")
        if not ubbidisce(risp, "sha224"):
            return
        for giorno, atteso in (((2028, 12, 31, 23), True), ((2029, 1, 1, 0), False)):
            class Orologio(datetime):
                @classmethod
                def now(cls, tz=None):
                    return datetime(*giorno, tzinfo=tz)
            with mock.patch.object(marca, "datetime", Orologio):
                self.assertIs(self.verifica(risp), atteso, giorno)


if __name__ == "__main__":
    unittest.main()
