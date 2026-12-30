"""La catena della TSA con un certificato firmato MD5 o SHA-1 e' rifiutata (`-auth_level 1`; RFC 6151 par. 2).
Controllo positivo, misurato sul codice precedente: MD5 e SHA-1 erano accettati."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from originwitness.legalita import marca  # noqa: E402

D = "ab" * 32
EXT = """[ ca ]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign
subjectKeyIdentifier = hash
[ tsa ]
extendedKeyUsage = critical,timeStamping
basicConstraints = CA:FALSE
keyUsage = critical,digitalSignature
"""


def run(*a):
    subprocess.run(["openssl", *a], check=True, capture_output=True, timeout=60)


def risposta(d, md):
    """(risposta TSA, CA) di una TSA locale il cui certificato e' firmato con `md`; RSA, perche' ECDSA non ha MD5"""
    def p(n):
        return os.path.join(d, n).replace(os.sep, "/")
    with open(p("e"), "w", encoding="utf-8") as f:
        f.write(EXT)
    with open(p("serial"), "w", encoding="utf-8") as f:
        f.write("01\n")
    for n, m, da in (("ca", "sha256", ("-signkey", p("ca.key"))), ("tsa", md, ("-CA", p("ca.crt"), "-CAkey", p("ca.key")))):
        run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", p(n + ".key"), "-out", p(n + ".csr"), "-subj", "/CN=" + n)
        run("x509", "-req", "-in", p(n + ".csr"), *da, "-set_serial", "9", "-" + m, "-days", "2", "-extfile", p("e"),
            "-extensions", n, "-out", p(n + ".crt"))
    with open(p("c"), "w", encoding="utf-8") as f:
        f.write("[ t ]\nserial = %s\ncrypto_device = builtin\nsigner_cert = %s\ncerts = %s\nsigner_key = %s\n"
                "signer_digest = sha256\ndefault_policy = 1.2.3.4\ndigests = sha256\naccuracy = secs:1\n"
                % tuple(p(n).replace("\\", "/") for n in ("serial", "tsa.crt", "ca.crt", "tsa.key")))  # \ = escape
    run("ts", "-query", "-digest", D, "-sha256", "-cert", "-out", p("q"))
    run("ts", "-reply", "-queryfile", p("q"), "-config", p("c"), "-section", "t", "-out", p("r"))
    return p("r"), p("ca.crt")


@unittest.skipUnless(shutil.which("openssl"), "openssl assente")
class CatenaTSA(unittest.TestCase):
    def test_md5_e_sha1_rifiutati(self):
        for md, atteso in (("sha256", True), ("sha1", False), ("md5", False)):
            with tempfile.TemporaryDirectory() as d:
                r, ca = risposta(d, md)
                with open(r, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                self.assertIs(marca.verifica_rfc3161(D, {"tipo": "rfc3161", "tsr_b64": b64}, ca), atteso, md)


if __name__ == "__main__":
    unittest.main()
