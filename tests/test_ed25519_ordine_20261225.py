# SPDX-License-Identifier: Apache-2.0
"""Prove Ed25519 con chiave o R fuori dal sottogruppo di ordine L (regola «ed25519_order» del nucleo comune). Controllo
positivo: la libreria da sola accetta firme che qui sono rifiutate. Sul codice prima del 25/12/2026 le prove con chiave
di ordine misto e con R di ordine piccolo erano valide."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import hashlib, os, sys, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.base._nucleo import ed25519_order as O  # noqa: E402
from originwitness.vc import firma as F  # noqa: E402

try:
    F._ed25519()
    MANCA = None
except F.ProvaNonValida as e:
    MANCA = str(e)

DOC = {"@context": ["https://www.w3.org/ns/credentials/v2"], "name": "prova"}
B = O.decode((4 * pow(5, O.p - 2, O.p) % O.p).to_bytes(32, "little"))   # il punto base, RFC 8032 §5.1
T8 = O.decode(bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"))   # di ordine 8
TORSIONE = [O.scalar_mul(i, T8) for i in range(8)]
A = 2 ** 252 + 8                                                         # uno scalare di prova
PUB = O.encode(O.scalar_mul(A, B))


def forgia(pub, firma_di, nome):
    """(documento con prova eddsa-jcs-2022 sotto `pub`, firma, byte firmati); firma_di(byte firmati) → firma"""
    doc = dict(DOC, name=nome)
    conf = {"type": "DataIntegrityProof", "cryptosuite": "eddsa-jcs-2022", "proofPurpose": "assertionMethod",
            "@context": DOC["@context"], "verificationMethod": F.metodo("did:key:z" + F.b58(F.PUB + pub))}
    dati = F._hash_data(dict(doc), dict(conf))
    sig = firma_di(dati)
    return dict(doc, proof=dict(conf, proofValue="z" + F.b58(sig))), sig, dati


def firma_con(pub, punto_r, r):
    """firma con lo scalare A e R = r·B + punto_r (chi ha lo scalare la fa sempre)"""
    def f(dati):
        R = O.encode(O.add(O.scalar_mul(r, B), punto_r))
        k = int.from_bytes(hashlib.sha512(R + pub + dati).digest(), "little") % O.L
        return R + ((r + k * A) % O.L).to_bytes(32, "little")
    return f


def universale(_dati):
    return O.encode(O.NEUTRAL) + bytes(32)                               # R = identità, S = 0


@unittest.skipIf(MANCA, f"dipendenza facoltativa assente ({MANCA})")
class OrdineEd25519(unittest.TestCase):
    def libreria(self, pub, sig, dati):
        try:
            F._ed25519().Ed25519PublicKey.from_public_bytes(pub).verify(sig, dati)
            return True
        except Exception:   # InvalidSignature o chiave rifiutata
            return False

    def motivo(self, doc):
        try:
            F.verifica(doc)
            return "valida"
        except F.ProvaNonValida as e:
            return str(e)

    def test_la_firma_vera_vale(self):
        doc, sig, dati = forgia(PUB, firma_con(PUB, O.NEUTRAL, 12345), "vera")
        self.assertEqual((self.libreria(PUB, sig, dati), self.motivo(doc)), (True, "valida"))
        self.assertIn("firma non valida", self.motivo(dict(doc, name="altra")))

    def test_chiave_di_ordine_piccolo(self):
        prese = 0
        for T in TORSIONE:
            pub = O.encode(T)
            for i in range(16):
                doc, sig, dati = forgia(pub, universale, f"n{i}")
                prese += self.libreria(pub, sig, dati)
                self.assertIn("chiave pubblica rifiutata (small_order_key)", self.motivo(doc))
        self.assertGreaterEqual(prese, 16)                               # la sola chiave neutra: tutte e 16

    def test_chiave_di_ordine_misto(self):
        prese = 0
        for T in TORSIONE[1:]:
            pub = O.encode(O.add(O.scalar_mul(A, B), T))
            for i in range(32):
                doc, sig, dati = forgia(pub, firma_con(pub, O.NEUTRAL, 1000 + i), f"m{i}")
                prese += self.libreria(pub, sig, dati)
                self.assertIn("chiave pubblica rifiutata (mixed_order_key)", self.motivo(doc))
        self.assertGreater(prese, 0)

    def test_r_di_ordine_piccolo(self):
        doc, sig, dati = forgia(PUB, firma_con(PUB, O.NEUTRAL, 0), "r neutro")
        self.assertTrue(self.libreria(PUB, sig, dati))
        self.assertIn("firma non valida", self.motivo(doc))

    def test_chiave_non_decodificabile(self):
        for pub in (O.p.to_bytes(32, "little"), (O.p + 1).to_bytes(32, "little"), b"\x01" + bytes(30) + b"\x80",
                    b"\x02" + bytes(31)):
            doc, _, _ = forgia(pub, universale, "x")
            self.assertIn("chiave pubblica rifiutata (key_not_decodable)", self.motivo(doc), pub.hex())


if __name__ == "__main__":
    unittest.main()
