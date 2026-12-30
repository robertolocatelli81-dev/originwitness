"""Le chiavi della catena della TSA (regola 6 del nucleo 0.9.1): `openssl ts -verify` da solo accetta una radice RSA-1024,
secp256k1, o con la chiave Ed25519 01||0^31, sotto la quale la firma 01||0^63 vale per ogni certificato e la fa chiunque.
Controllo positivo: prima della correzione le quattro catene erano verificate; con chiavi ammesse lo sono anche adesso.
Da un altro lavoro dello stesso autore (test_tsa_chiavi_catena_20261223.py)."""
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

D = "ef" * 32
EXT = ("[ req ]\ndistinguished_name = dn\n[ dn ]\n[ ca ]\nbasicConstraints = critical,CA:TRUE\n"
       "keyUsage = critical,keyCertSign\n[ tsa ]\nextendedKeyUsage = critical,timeStamping\nbasicConstraints = CA:FALSE\n")
NEUTRO = bytes([1]) + bytes(31)       # il punto (0, 1), di ordine 1: R = lui e S = 0 verificano ogni messaggio


def alg(nome, *opzioni):
    return ("-algorithm", nome, *(x for o in opzioni for x in ("-pkeyopt", o)))


P256 = alg("EC", "ec_paramgen_curve:P-256")
RSA2048 = alg("RSA", "rsa_keygen_bits:2048")
RSA1024 = alg("RSA", "rsa_keygen_bits:1024")
K1 = alg("EC", "ec_paramgen_curve:secp256k1")


def run(*a):
    return subprocess.run(["openssl", *a], check=True, capture_output=True, timeout=60).stdout


def pem(der):
    return b"-----BEGIN CERTIFICATE-----\n" + base64.encodebytes(der) + b"-----END CERTIFICATE-----\n"


@unittest.skipUnless(shutil.which("openssl"), "openssl assente")
class ChiaviDellaCatena(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.td)
        cls.buona = cls.tsa("buona", P256, P256)

    @classmethod
    def tsa(cls, nome, radice, firmataria, falsa=False):
        """(risposta, radice PEM) di una TSA locale con queste chiavi; `falsa`: radice e firma senza chiave privata"""
        def p(n):
            return os.path.join(cls.td, nome + "." + n).replace(os.sep, "/")   # openssl: la barra rovescia e' un escape
        with open(p("cnf"), "w", encoding="utf-8") as f:
            f.write(EXT + "[ t ]\nserial = %s\ncrypto_device = builtin\nsigner_cert = %s\nsigner_key = %s\nsigner_digest = "
                    "sha256\ndefault_policy = 1.2.3.4\ndigests = sha256\ness_cert_id_alg = sha256\n"
                    % (p("serial"), p("tsa.crt"), p("tsa.key")))
        with open(p("serial"), "w", encoding="utf-8") as f:
            f.write("01\n")
        run("genpkey", *radice, "-out", p("ca.key"))
        run("genpkey", *firmataria, "-out", p("tsa.key"))
        run("req", "-new", "-x509", "-key", p("ca.key"), "-out", p("ca.crt"), "-subj", "/CN=radice " + nome, "-days", "2",
            "-config", p("cnf"), "-extensions", "ca")
        run("req", "-new", "-key", p("tsa.key"), "-out", p("tsa.csr"), "-subj", "/CN=tsa " + nome, "-config", p("cnf"))
        run("x509", "-req", "-in", p("tsa.csr"), "-CA", p("ca.crt"), "-CAkey", p("ca.key"), "-set_serial", "7",
            "-out", p("tsa.crt"), "-days", "2", "-extfile", p("cnf"), "-extensions", "tsa")
        if falsa:
            vera = run("pkey", "-in", p("ca.key"), "-pubout", "-outform", "DER")[-32:]
            for n in ("ca.crt", "tsa.crt"):
                der = run("x509", "-in", p(n), "-outform", "DER").replace(vera, NEUTRO)
                with open(p(n), "wb") as f:
                    f.write(pem(der[:-64] + NEUTRO + bytes(32)))
        run("ts", "-query", "-digest", D, "-sha256", "-cert", "-out", p("q"))
        run("ts", "-reply", "-queryfile", p("q"), "-config", p("cnf"), "-section", "t", "-out", p("r"))
        with open(p("r"), "rb") as r, open(p("ca.crt"), "rb") as c:
            return r.read(), c.read()

    def verifica(self, risposta, ca):
        f = os.path.join(self.td, "ca.pem")
        with open(f, "wb") as w:
            w.write(ca)
        return marca.verifica_rfc3161(D, {"tipo": "rfc3161", "tsr_b64": base64.b64encode(risposta).decode()}, f)

    def test_chiavi_ammesse(self):
        self.assertIs(self.verifica(*self.buona), True)

    def test_chiavi_non_ammesse(self):
        for nome, a in (("radice RSA-1024", (RSA1024, P256)), ("radice secp256k1", (K1, P256)),
                        ("firmataria RSA-1024", (P256, RSA1024)), ("radice di ordine piccolo", (alg("ED25519"), P256, True))):
            with self.subTest(nome):
                self.assertIs(self.verifica(*self.tsa(nome.replace(" ", "_"), *a)), False)

    def test_un_certificato_in_piu_non_nega(self):
        """una radice debole accanto a quella buona non serve alla catena: si toglie, la marca resta verificata"""
        debole = self.tsa("altra", RSA1024, P256)[1]
        self.assertIs(self.verifica(self.buona[0], debole + self.buona[1]), True)

    def test_solo_certificati_in_ca_file(self):
        """un blocco che non e' un certificato (qui una chiave) toglie fiducia a tutto il file (nucleo, regola 4)"""
        with open(os.path.join(self.td, "buona.ca.key"), "rb") as f:
            chiave = f.read()
        self.assertIs(self.verifica(self.buona[0], self.buona[1] + chiave), False)

    def test_ca_file_oltre_il_tetto(self):
        riempito = self.buona[1] + b"\n" * (marca.MAX_CA - len(self.buona[1]))
        self.assertIs(self.verifica(self.buona[0], riempito), True)
        with self.assertRaises(ValueError):
            self.verifica(self.buona[0], riempito + b"\n")

    def test_certificati_non_der(self):
        """la lunghezza di un certificato del token scritta con uno zero in piu' (BER): openssl la legge, il nucleo no,
        quindi la chiave non si giudica"""
        def tlv(tag, v, zero=b""):
            n = len(v).to_bytes((len(v).bit_length() + 7) // 8 or 1, "big")
            return bytes([tag, len(v)]) + v if len(v) < 128 else bytes([tag, 0x80 | len(zero + n)]) + zero + n + v

        def cat(els):
            return b"".join(tlv(t, v) for t, v in els)
        for zero, atteso in ((b"", True), (b"\0", False)):
            kids = O._der_items(O._der_items(self.buona[0])[0][1])
            ci = O._der_items(kids[1][1])
            sd = O._der_items(O._der_items(ci[1][1])[0][1])
            i = [t for t, _ in sd].index(0xA0)
            sd[i] = (0xA0, tlv(0x30, O._der_items(sd[i][1])[0][1], zero))
            r = tlv(0x30, cat(kids[:1]) + tlv(0x30, cat(ci[:1]) + tlv(0xA0, tlv(0x30, cat(sd)))))
            self.assertIs(self.verifica(r, self.buona[1]), atteso, zero)

    def test_rsa_2048_fino_al_2028(self):
        """il giorno e' quello del controllo, per la radice e per la firmataria (ETSI TS 119 312 V2.1.1)"""
        for nome, chiavi in (("r2048", (RSA2048, P256)), ("t2048", (P256, RSA2048))):
            catena = self.tsa(nome, *chiavi)
            for giorno, atteso in (((2028, 12, 31, 23), True), ((2029, 1, 1, 0), False)):
                class Orologio(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return datetime(*giorno, tzinfo=tz)
                with self.subTest(nome, giorno=giorno), mock.patch.object(marca, "datetime", Orologio):
                    self.assertIs(self.verifica(*catena), atteso)


if __name__ == "__main__":
    unittest.main()
