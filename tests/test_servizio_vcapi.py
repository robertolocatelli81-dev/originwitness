"""Test dell'emittente del servizio di conformità (conformita/servizio_vcapi.py), senza rete."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import os, sys, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.vc import credenziale as C, firma as F, jsonld as J  # noqa: E402

try:
    F._ed25519()
    J._pyld()
    MANCA = None
except (F.ProvaNonValida, J.JsonLdNonValido) as e:
    MANCA = str(e)

BASE = "https://localhost:40443"
VC = {"@context": [C.CONTESTO], "type": ["VerifiableCredential"], "credentialSubject": {"id": "did:example:1"}}


@unittest.skipIf(MANCA, f"dipendenza facoltativa assente ({MANCA})")
class Emittente(unittest.TestCase):
    def setUp(self):
        from conformita.servizio_vcapi import Emittente
        self.em = Emittente(BASE, bytes(range(32)))

    def test_emette_e_verifica_con_le_liste(self):
        c = self.em.emetti(dict(VC))
        self.assertEqual(c["issuer"], self.em.did)
        self.assertEqual([v["statusPurpose"] for v in c["credentialStatus"]], ["revocation", "suspension"])
        self.assertTrue(C.verifica(c, self.em.carica)["verified"])
        i = int(c["credentialStatus"][0]["statusListIndex"])
        from originwitness.vc import stato
        stato.scrivi_bit(self.em.liste["revocation"], i, 1, 1)            # revocata: la lista firmata lo dice
        self.assertEqual(C.verifica(c, self.em.carica)["errors"], ["credenziale con stato revocation"])
        r = self.em.emetti(dict(VC), "eddsa-rdfc-2022")
        self.assertEqual(r["proof"]["cryptosuite"], "eddsa-rdfc-2022")
        self.assertTrue(C.verifica(r, self.em.carica)["verified"])

    def test_rifiuti(self):
        for c in (dict(VC, issuer=None), dict(VC, issuer="did:example:altro"), dict(VC, issuer={"id": None}),
                  dict(VC, proof={}), "x", None, dict(VC, credentialSubject={"nonDefinito": 1})):
            with self.assertRaises((C.CredenzialeNonValida, F.ProvaNonValida), msg=c):
                self.em.emetti(c)
        with self.assertRaises(ValueError):
            self.em.carica("http://esempio.invalid/lista")                   # solo https verso fuori



@unittest.skipIf(MANCA, f"dipendenza facoltativa assente ({MANCA})")
class Annidamento(unittest.TestCase):
    """Revisione del 2/12/2026: un corpo JSON annidato 100 000 volte faceva cadere il gestore con RecursionError."""

    def test_corpo_annidato(self):
        import http.client, threading
        from http.server import HTTPServer
        from conformita.servizio_vcapi import Emittente, gestore
        srv = HTTPServer(("127.0.0.1", 0), gestore(Emittente(BASE, bytes(range(32)))))
        srv.timeout = 20                                    # se il gestore cade, il test fallisce: non resta appeso
        t = threading.Thread(target=lambda: [srv.handle_request() for _ in range(2)], daemon=True)
        t.start()
        try:
            for corpo, atteso in ((b'{"x":' + b"[" * 100000 + b"]" * 100000 + b"}", 400), (b'{"credential": {}}', 400)):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
                c.request("POST", "/credentials/issue", corpo, {"Content-Type": "application/json"})
                self.assertEqual(c.getresponse().status, atteso)
                c.close()
        finally:
            t.join(30)
            srv.server_close()

    def test_content_length_fuori_contratto(self):
        # 2/12/2026: negativo o non numerico = 400, oltre MAX_CORPO = 413, mai un'eccezione del gestore
        import http.client, threading
        from http.server import HTTPServer
        from conformita.servizio_vcapi import Emittente, MAX_CORPO, gestore
        casi = (("-5", 400), ("abc", 400), ("", 400), (str(MAX_CORPO + 1), 413))
        srv = HTTPServer(("127.0.0.1", 0), gestore(Emittente(BASE, bytes(range(32)))))
        srv.timeout = 20
        t = threading.Thread(target=lambda: [srv.handle_request() for _ in casi], daemon=True)
        t.start()
        try:
            for valore, atteso in casi:
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
                c.putrequest("POST", "/credentials/issue")
                c.putheader("Content-Type", "application/json")
                c.putheader("Content-Length", valore)
                c.endheaders()
                self.assertEqual(c.getresponse().status, atteso, valore)
                c.close()
        finally:
            t.join(30)
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
