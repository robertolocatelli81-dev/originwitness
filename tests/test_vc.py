"""Test di vc/ (VC 2.0, eddsa-jcs-2022, Bitstring Status List). Vettore di prova: Data Integrity EdDSA Cryptosuites
v1.0, appendice B, «Representation: eddsa-jcs-2022» (W3C, 15/05/2025; W3C Software and Document License)."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, gzip, os, random, subprocess, sys, unittest
from datetime import datetime, timezone

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.vc import credenziale as C, firma as F, stato as S  # noqa: E402

from originwitness.vc import jsonld as J  # noqa: E402

try:
    F._ed25519()
    J._pyld()
    MANCA = None
except (F.ProvaNonValida, J.JsonLdNonValido) as e:
    MANCA = str(e)
serve = unittest.skipIf(MANCA, f"dipendenza facoltativa assente ({MANCA}): il rifiuto con il motivo è provato in Senza")
CITTADINANZA = "https://w3id.org/citizenship/v4rc1"

SEGRETO = "z3u2en7t5LR2WtQH5PfFqMqwVHBeXouLzo6haApm8XHqvjxq"
DID = "did:key:z6MkrJVnaZkeFzdQyMZu1cgjg7k1pZZ6pvBQ7XJPt4swbTQ2"   # chiave PUBBLICA del vettore W3C  gitleaks:allow
PROOF_VALUE = "z2HnFSSPPBzR36zdDgK8PbEHeXbR56YF24jwMpt3R1eHXQzJDMWS93FCzpvJpwTWd3GAVFuUfjoJdcnTMuVor51aX"
DOC = {"@context": ["https://www.w3.org/ns/credentials/v2", "https://www.w3.org/ns/credentials/examples/v2"],
       "id": "urn:uuid:58172aac-d8ba-11ed-83dd-0b3aef56cc33", "type": ["VerifiableCredential", "AlumniCredential"],
       "name": "Alumni Credential", "description": "A minimum viable example of an Alumni Credential.",
       "issuer": "https://vc.example/issuers/5678", "validFrom": "2023-01-01T00:00:00Z",
       "credentialSubject": {"id": "did:example:abcdefgh", "alumniOf": "The School of Examples"}}
ADESSO = datetime(2026, 12, 2, tzinfo=timezone.utc)
URL_LISTA = "https://esempio.invalid/status/revocation"
# le 14 codifiche (anche non canoniche) dei punti di ordine 1, 2, 4 e 8 di Ed25519, scritte per esteso: y = 0, 1, p-1, p,
# p+1 e i due punti di ordine 8, ciascuna con e senza il bit di segno («Taming the many EdDSAs», 2020)
_BASSE = ["00" * 32, "01" + "00" * 31, "ec" + "ff" * 30 + "7f", "ed" + "ff" * 30 + "7f", "ee" + "ff" * 30 + "7f",
          "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
          "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"]
ORDINE_PICCOLO = {bytes.fromhex(x) for x in _BASSE} | {bytes.fromhex(x[:-2] + f"{int(x[-2:], 16) | 0x80:02x}") for x in _BASSE}


def seme():
    return F.seme_da_multibase(SEGRETO)


@serve
class Firma(unittest.TestCase):
    def test_vettore_w3c(self):
        self.assertEqual(F.did_key(seme()), DID)
        s = F.firma(DOC, seme(), created="2023-02-24T23:36:38Z")
        self.assertEqual(s["proof"]["proofValue"], PROOF_VALUE)                    # al byte con la Raccomandazione
        self.assertEqual(F.verifica(s), [F.metodo(DID)])
        self.assertNotIn("proof", DOC)
        s["credentialSubject"]["aggiunto"] = 1                                        # nessun oggetto condiviso
        self.assertNotIn("aggiunto", DOC["credentialSubject"])

    def test_rifiuti(self):
        s = F.firma(DOC, seme(), created="2023-02-24T23:36:38Z")
        casi = {
            "firma non valida": lambda d: d.update(name="altro"),
            "proofPurpose": lambda d: d["proof"].update(proofPurpose="authentication"),
            "eddsa-jcs-2022": lambda d: d["proof"].update(cryptosuite="ecdsa-rdfc-2019"),
            "solo did:key": lambda d: d["proof"].update(verificationMethod="https://esempio.invalid/k#1"),
            "frammento": lambda d: d["proof"].update(verificationMethod=DID + "#z6MkaltraChiave"),
            "64 byte": lambda d: d["proof"].update(proofValue="z111"),
            "inizio di quello": lambda d: d.update({"@context": ["https://www.w3.org/ns/credentials/v2"]}),
            "sconosciute": lambda d: d["proof"].update(ignota=1),
            "previousProof": lambda d: d["proof"].update(previousProof="urn:x"),
            "nessuna prova": lambda d: d.pop("proof"),
            "vuoto": lambda d: d.update(proof=[]),
            "data e ora": lambda d: d["proof"].update(created="ieri"),
        }
        for motivo, cambia in casi.items():
            d = copy.deepcopy(s)
            cambia(d)
            with self.assertRaisesRegex(F.ProvaNonValida, motivo, msg=motivo):
                F.verifica(d)
        scade = F.firma(DOC, seme(), expires="2024-01-01T00:00:00Z")
        with self.assertRaisesRegex(F.ProvaNonValida, "scaduta"):
            F.verifica(scade)
        vp = F.firma({"@context": [C.CONTESTO], "type": "VerifiablePresentation"}, seme(), "authentication",
                     domain="esempio.invalid", challenge="c1")
        F.verifica(vp, "authentication", "esempio.invalid", "c1")
        with self.assertRaisesRegex(F.ProvaNonValida, "INVALID_CHALLENGE_ERROR"):
            F.verifica(vp, "authentication", "esempio.invalid", "c2")
        with self.assertRaisesRegex(F.ProvaNonValida, "INVALID_DOMAIN_ERROR"):
            F.verifica(vp, "authentication", "altro.invalid", "c1")
        estesa = copy.deepcopy(s)                       # contesto allungato dopo la firma: vale (§3.3.2, passi 4-5)
        estesa["@context"].append("https://esempio.invalid/altro/v1")
        F.verifica(estesa)
        priv = "z" + F.b58(F.PRIV + bytes(32))          # una chiave con il prefisso multicodec sbagliato
        d = copy.deepcopy(s)
        d["proof"]["verificationMethod"] = f"did:key:{priv}#{priv}"
        with self.assertRaisesRegex(F.ProvaNonValida, "multikey"):
            F.verifica(d)
        doppia = dict(s, proof=[s["proof"], F.firma(DOC, F.chiave_nuova()[0])["proof"]])  # insieme di prove
        self.assertEqual(len(F.verifica(doppia)), 2)

    def test_generativo(self):
        s = F.firma(DOC, seme(), created="2023-02-24T23:36:38Z")
        strani = [None, True, 0, 1.5, "", "x", [], {}, ["a"], {"a": 1}, "z" + "1" * 90, DID]

        def percorsi(o, via=()):
            yield via
            if isinstance(o, dict):
                for k in o:
                    yield from percorsi(o[k], via + (k,))
            elif isinstance(o, list):
                for i, x in enumerate(o):
                    yield from percorsi(x, via + (i,))
        n = 0
        for via in list(percorsi(s))[1:]:
            for v in strani:
                d = copy.deepcopy(s)
                t = d
                for k in via[:-1]:
                    t = t[k]
                if t[via[-1]] == v:
                    continue
                t[via[-1]] = v
                n += 1
                try:
                    F.verifica(d)
                except F.ProvaNonValida:
                    continue
                except Exception as e:                                                  # mai un'altra eccezione
                    self.fail(f"{via}={v!r}: {type(e).__name__}: {e}")
                self.fail(f"{via}={v!r}: accettato")
        self.assertGreater(n, 250)
        F.verifica(s)                                                                   # controllo positivo

    def test_base58(self):
        rnd = random.Random(7)
        for _ in range(500):
            b = bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 40)))
            b = b"\0" * rnd.randrange(3) + b or b"\0"                             # vuoto: rifiutato apposta
            self.assertEqual(F.da_b58(F.b58(b)), b)
        for x in ("", "0", "O", "I", "l", "z" * 201, None):
            with self.assertRaises(ValueError, msg=x):
                F.da_b58(x)


@serve
class Rdfc(unittest.TestCase):
    """Vettore di prova dell'appendice B, «Representation: eddsa-rdfc-2022» (contesto citizenship v4rc1 del W3C CCG,
    W3C Software and Document License, solo nei test)."""
    def setUp(self):
        J.CONTESTI[CITTADINANZA] = (os.path.join(QUI, "contesto_citizenship_v4rc1.jsonld"), None)
        self.doc = {"@context": ["https://www.w3.org/ns/credentials/v2", CITTADINANZA],
                    "type": ["VerifiableCredential", "EmploymentAuthorizationDocumentCredential"],
                    "issuer": {"id": "did:key:zDnaegE6RR3atJtHKwTRTWHsJ3kNHqFwv7n9YjTgmU7TyfU76",   # chiave pubblica  gitleaks:allow
                               "image": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2NgUPr/HwADaAIhG61j/AAAAABJRU5ErkJggg=="},
                    "credentialSubject": {"type": ["Person", "EmployablePerson"], "givenName": "JOHN",
                                          "additionalName": "JACOB", "familyName": "SMITH",
                                          "image": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2Ng+M/wHwAEAQH/7yMK/gAAAABJRU5ErkJggg==",
                                          "gender": "Male", "residentSince": "2015-01-01", "birthCountry": "Bahamas",
                                          "birthDate": "1999-07-17",
                                          "employmentAuthorizationDocument": {"type": "EmploymentAuthorizationDocument",
                                                                              "identifier": "83627465", "lprCategory": "C09",
                                                                              "lprNumber": "999-999-999"}},
                    "name": "Employment Authorization Document", "description": "Example Employment Authorization Document.",
                    "validFrom": "2019-12-03T00:00:00Z", "validUntil": "2029-12-03T00:00:00Z"}

    def tearDown(self):
        J.CONTESTI.pop(CITTADINANZA, None)
        J._CACHE.pop(CITTADINANZA, None)

    def test_vettore_w3c(self):
        import hashlib
        self.assertEqual(hashlib.sha256(J.canonizza(self.doc)).hexdigest(),
                         "03f59e5b04ab575b1172cb684f22eede72f0e9033e0b5c67d0e2506768d6ce11")
        s = F.firma(self.doc, seme(), created="2023-02-24T23:36:38Z", cryptosuite="eddsa-rdfc-2022")
        self.assertEqual(s["proof"]["proofValue"], "zeuuS9pi2ZR8Q41bFFJKS9weSWkwa7pRcxHTHzxjDEHtVSZp3D9Rm3JdzT82EQpmXMb9wvfFJLuDPeSXZaRX1q1c")
        del s["proof"]["@context"]                                  # come l'esempio 28: la prova senza @context
        self.assertEqual(F.verifica(s), [F.metodo(DID)])
        s["credentialSubject"]["givenName"] = "JANE"
        with self.assertRaisesRegex(F.ProvaNonValida, "firma non valida"):
            F.verifica(s)

    def test_termine_non_definito(self):
        s = F.firma(dict(self.doc), seme(), cryptosuite="eddsa-rdfc-2022")
        s["credentialSubject"] = dict(s["credentialSubject"], nonDefinito="x")   # scartato: la firma terrebbe
        with self.assertRaisesRegex(F.ProvaNonValida, "DATA_LOSS_DETECTION_ERROR"):
            F.verifica(s)
        with self.assertRaisesRegex(J.JsonLdNonValido, "DATA_LOSS_DETECTION_ERROR"):
            J.espandi(dict(DOC, **{"@context": [C.CONTESTO]}))         # alumniOf senza il contesto degli esempi
        with self.assertRaisesRegex(J.JsonLdNonValido, "contesto sconosciuto"):
            J.espandi(dict(DOC, **{"@context": [C.CONTESTO, "https://esempio.invalid/ctx"]}))
        with self.assertRaisesRegex(J.JsonLdNonValido, "IRI"):                    # pyld o il nostro controllo
            J.espandi({"@context": [C.CONTESTO, {"Strano": "non un iri"}], "type": "Strano"})
        with self.assertRaisesRegex(J.JsonLdNonValido, "non è un IRI assoluto"):              # @json solo nei valori
            J.espandi({"@context": [C.CONTESTO], "@type": "@json"})
        with self.assertRaisesRegex(J.JsonLdNonValido, "non è un IRI assoluto"):              # il controllo nostro
            J.espandi({"@context": [C.CONTESTO], "type": "VerifiableCredential", "credentialSubject": {"@type": "x"}})

    def test_catena_di_prove(self):
        primo, secondo = seme(), bytes(range(32))
        a = F.firma(dict(DOC), primo, cryptosuite="eddsa-rdfc-2022", id="urn:uuid:prova-a")
        # la seconda prova firma il documento con la prima (Data Integrity §4.3): costruita con gli stessi passi
        config = {"type": "DataIntegrityProof", "cryptosuite": "eddsa-rdfc-2022", "created": "2026-12-02T00:00:00Z",
                  "verificationMethod": F.metodo(F.did_key(secondo)), "proofPurpose": "assertionMethod",
                  "previousProof": "urn:uuid:prova-a"}
        dentro = dict({k: v for k, v in a.items() if k != "proof"}, proof=[a["proof"]])
        from cryptography.hazmat.primitives.asymmetric import ed25519
        sig = ed25519.Ed25519PrivateKey.from_private_bytes(secondo).sign(
            F._hash_data(dentro, dict(config, **{"@context": DOC["@context"]})))
        catena = dict(a, proof=[a["proof"], dict(config, proofValue="z" + F.b58(sig))])
        self.assertEqual(len(F.verifica(catena)), 2)
        rotta = copy.deepcopy(catena)
        rotta["proof"][1]["previousProof"] = "urn:uuid:altra"
        with self.assertRaisesRegex(F.ProvaNonValida, "previousProof"):
            F.verifica(rotta)
        senza_a = dict(catena, proof=[catena["proof"][1]])
        with self.assertRaisesRegex(F.ProvaNonValida, "previousProof"):
            F.verifica(senza_a)                                     # chi toglie la prima prova rompe la catena

    def test_contesto_alterato_rifiutato(self):
        import shutil, tempfile
        d = tempfile.mkdtemp()
        try:
            for f, _ in J.CONTESTI.values():
                if not os.path.isabs(f):
                    shutil.copy(os.path.join(J.QUI, f), d)
            with open(os.path.join(d, "www_w3_org_ns_credentials_v2.jsonld"), "ab") as fh:
                fh.write(b" ")                                      # un byte in più: non è più quello fissato
            qui, J.QUI = J.QUI, d
            J._CACHE.clear()
            try:
                with self.assertRaisesRegex(J.JsonLdNonValido, "SHA-384"):
                    J.espandi(DOC)
            finally:
                J.QUI = qui
                J._CACHE.clear()
        finally:
            shutil.rmtree(d)
        J.espandi(DOC)                                              # controllo positivo: il file vero passa

    def test_domain_come_insieme(self):
        vp = F.firma({"@context": [C.CONTESTO], "type": "VerifiablePresentation"}, seme(), "authentication",
                     domain=["a.invalid", "b.invalid"], challenge="c")
        F.verifica(vp, "authentication", ["b.invalid", "a.invalid"], "c")
        with self.assertRaisesRegex(F.ProvaNonValida, "INVALID_DOMAIN_ERROR"):
            F.verifica(vp, "authentication", "a.invalid", "c")

    def test_dati_avvelenati(self):
        # nodi vuoti tutti uguali e collegati fra loro: le permutazioni crescono come n!
        def grafo(n):
            return {"@graph": [{"@id": f"_:b{i}", "https://esempio.invalid/p": [{"@id": f"_:b{j}"}
                                                                                for j in range(n) if j != i]}
                               for i in range(n)]}
        with self.assertRaisesRegex(J.JsonLdNonValido, "permutazioni"):
            J.canonizza(grafo(9))
        self.assertIn(b"_:c14n2", J.canonizza(grafo(3)))             # controllo positivo: pochi nodi passano


class Senza(unittest.TestCase):
    def test_senza_cryptography_rifiuto_con_motivo(self):
        codice = ("import sys; sys.modules['cryptography'] = None\n"
                  "from originwitness.vc import firma as F\n"
                  "try:\n    F.verifica({'proof': {}})\nexcept F.ProvaNonValida as e:\n    print(e)\n")
        r = subprocess.run([sys.executable, "-c", codice], cwd=os.path.join(QUI, ".."), capture_output=True, text=True,
                           timeout=60)
        self.assertIn("serve il pacchetto cryptography >= 50.0.0", r.stdout, r.stderr)

    @serve
    def test_cryptography_vecchio_rifiutato(self):
        codice = ("import cryptography; cryptography.__version__ = '49.0.0'\n"
                  "from originwitness.vc import firma as F\n"
                  "try:\n    F.verifica({'proof': {}})\nexcept F.ProvaNonValida as e:\n    print(e)\n")
        r = subprocess.run([sys.executable, "-c", codice], cwd=os.path.join(QUI, ".."), capture_output=True, text=True,
                           timeout=60)
        self.assertIn("serve almeno 50.0.0", r.stdout, r.stderr)


def lista(bits=None, scopo="revocation", firmata=True, **cambi):
    c = S.credenziale_lista(URL_LISTA, DID, scopo, bits if bits is not None else bytearray(S.MIN_BIT // 8),
                            "2026-01-01T00:00:00Z")
    c.update(cambi)
    return F.firma(c, seme()) if firmata else c


class Stato(unittest.TestCase):
    def test_codifica_e_ordine_dei_bit(self):
        bits = bytearray(S.MIN_BIT // 8)
        S.scrivi_bit(bits, 0, 1, 1)
        self.assertEqual(bits[0], 0x80)                                                 # indice 0 = bit più a sinistra
        S.scrivi_bit(bits, 9, 1, 1)
        self.assertEqual(bits[1], 0x40)
        S.scrivi_bit(bits, 12, 2, 3)
        self.assertEqual((bits[1], S.leggi_bit(bits, 12, 2)), (0x4C, 3))
        enc = S.codifica(bits)
        self.assertEqual((enc[0], S.espandi(enc)), ("u", bytes(bits)))
        self.assertEqual(S.codifica(bits), enc)                                         # stessi bit, stessi byte

    def test_esempio_della_raccomandazione(self):
        bits = S.espandi("uH4sIAAAAAAAAA-3BMQEAAADCoPVPbQwfoAAAAAAAAAAAAAAAAAAAAIC3AYbSVKsAQAAA")   # §2.2, Example 3
        self.assertEqual((len(bits) * 8, any(bits)), (S.MIN_BIT, False))

    def test_espansione_chiusa(self):
        bomba = "u" + __import__("base64").urlsafe_b64encode(gzip.compress(bytes(S.MAX_BIT // 8 + 1))).decode().rstrip("=")
        for x in (None, "", "x", "uAAA", "u" + "A" * 10, bomba, S.codifica(bytearray(S.MIN_BIT // 8)) + "AA", "u+/"):
            with self.assertRaises(S.StatoNonValido, msg=str(x)[:20]):
                S.espandi(x)
        for b in (bytearray(10), bytearray(S.MAX_BIT // 8 + 1), "x"):
            with self.assertRaises(S.StatoNonValido):
                S.codifica(b)

    def test_voce(self):
        v = S.voce("revocation", 7, URL_LISTA)
        self.assertEqual(v["statusListIndex"], "7")
        for cambia in ({"statusListIndex": "07"}, {"statusListIndex": 7}, {"statusListIndex": "-1"},
                       {"statusListCredential": "non un url"}, {"id": URL_LISTA}, {"statusSize": 2},
                       {"statusSize": 0}, {"statusSize": 1, "statusMessage": [{"status": "0x0"}]}, {"type": "X"},
                       {"statusPurpose": ["revocation"]}):
            with self.assertRaises(S.StatoNonValido, msg=cambia):
                S._voce(dict(v, **cambia))
        with self.assertRaises(S.StatoNonValido):
            S.voce("altro", 1, URL_LISTA)
        usati = set(range(S.MIN_BIT - 1))
        self.assertEqual(S.indice_libero(usati), S.MIN_BIT - 1)
        with self.assertRaisesRegex(S.StatoNonValido, "piena"):
            S.indice_libero(usati | {S.MIN_BIT - 1})

    @serve
    def test_valida(self):
        bits = bytearray(S.MIN_BIT // 8)
        S.scrivi_bit(bits, 94567, 1, 1)
        l = lista(bits)
        carica = {URL_LISTA: l}.__getitem__
        self.assertEqual(S.valida(S.voce("revocation", 94567, URL_LISTA), carica, ADESSO),
                         {"status": 1, "purpose": "revocation", "valid": False, "lista_valida_dal": l["validFrom"]})
        self.assertTrue(S.valida(S.voce("revocation", 94566, URL_LISTA), carica, ADESSO)["valid"])
        casi = [("STATUS_VERIFICATION_ERROR", "suspension", carica),
                ("STATUS_RETRIEVAL_ERROR", "revocation", {}.__getitem__),
                ("STATUS_VERIFICATION_ERROR", "revocation", lambda u: dict(l, issuer="did:example:altro")),
                ("STATUS_VERIFICATION_ERROR", "revocation", lambda u: lista(firmata=False)),
                ("STATUS_VERIFICATION_ERROR", "revocation", lambda u: lista(type=["VerifiableCredential"])),
                ("STATUS_VERIFICATION_ERROR", "revocation", lambda u: lista(validUntil="2026-06-01T00:00:00Z"))]
        for codice, scopo, car in casi:
            with self.assertRaisesRegex(S.StatoNonValido, codice, msg=(codice, scopo)):
                S.valida(S.voce(scopo, 1, URL_LISTA), car, ADESSO)
        with self.assertRaisesRegex(S.StatoNonValido, "RANGE_ERROR"):
            S.valida(S.voce("revocation", S.MIN_BIT, URL_LISTA), carica, ADESSO)
        msg = [{"status": hex(i), "message": m} for i, m in enumerate(("in_esame", "accettata", "respinta", "x"))]
        bits2 = bytearray(S.MIN_BIT // 4)
        S.scrivi_bit(bits2, 2 * 5, 2, 2)
        l2 = lista(bits2, "message")
        r = S.valida(S.voce("message", 5, URL_LISTA, dimensione=2, messaggi=msg), lambda u: l2, ADESSO)
        self.assertEqual((r["status"], r["message"], r["valid"]), (2, "respinta", False))
        with self.assertRaisesRegex(S.StatoNonValido, "STATUS_LIST_LENGTH_ERROR"):
            S.valida(S.voce("message", 5, URL_LISTA, dimensione=2, messaggi=msg), lambda u: lista(scopo="message"),
                     ADESSO)


class Credenziale(unittest.TestCase):
    @serve
    def test_forma(self):
        C.controlla(DOC, ADESSO)
        casi = {"@context": [{"@context": "https://www.w3.org/2018/credentials/v1"}, {"@context": []},
                             {"@context": ["https://www.w3.org/ns/credentials/examples/v2", C.CONTESTO]}],
                "type": [{"type": ["AlumniCredential"]}, {"type": []}, {"type": 1}],
                "issuer": [{"issuer": "non url"}, {"issuer": {"name": "x"}}, {"issuer": None}],
                "credentialSubject": [{"credentialSubject": {}}, {"credentialSubject": []}, {"credentialSubject": "x"},
                                      {"credentialSubject": {"id": "non url"}}],
                "validFrom": [{"validFrom": "2023-01-01T00:00:00"}, {"validFrom": "2023-02-30T00:00:00Z"},
                              {"validFrom": "2027-01-01T00:00:00Z"}],
                "validUntil": [{"validUntil": "2024-01-01T00:00:00Z"}, {"validUntil": "2022-01-01T00:00:00Z"}],
                "id": [{"id": "senza schema"}],
                "name": [{"name": 1}, {"name": {"@value": "x", "altro": 1}}],
                "credentialStatus": [{"credentialStatus": {"id": URL_LISTA}}, {"credentialStatus": "x"}],
                "credentialSchema": [{"credentialSchema": {"type": "JsonSchema"}}]}
        for chi, varianti in casi.items():
            for v in varianti:
                with self.assertRaises(C.CredenzialeNonValida, msg=v):
                    C.controlla(dict(DOC, **v), ADESSO)
        C.controlla(dict(DOC, validFrom="2027-01-01T00:00:00Z"), ADESSO, periodo=False)   # chi emette può
        sri = "sha384-l/HrjlBCNWyAX91hr6LFV2Y3heB5Tcr6IeE4/Tje8YyzYBM8IhqjHWiWpr8+ZbYU"
        mh = "u" + __import__("base64").urlsafe_b64encode(bytes([0x12, 32]) + bytes(32)).decode().rstrip("=")
        C.controlla(dict(DOC, relatedResource=[{"id": C.CONTESTO, "digestSRI": sri},
                                               {"id": URL_LISTA, "digestMultibase": mh}]), ADESSO)
        for rr in ([{"digestSRI": sri}], [{"id": C.CONTESTO}], [{"id": C.CONTESTO, "digestSRI": sri}] * 2,
                   {"id": C.CONTESTO, "digestSRI": "sha384-_rCV"}, {"id": C.CONTESTO, "digestMultibase": "u" + "A" * 43},
                   {"id": C.CONTESTO, "digestSRI": sri, "mediaType": "json"},
                   # un elenco vuoto passava, e la risorsa restava senza nessun digest
                   [], {"id": C.CONTESTO, "digestSRI": []}, {"id": C.CONTESTO, "digestMultibase": []},
                   {"id": C.CONTESTO, "digestSRI": sri, "digestMultibase": []}):
            with self.assertRaises(C.CredenzialeNonValida, msg=rr):
                C.controlla(dict(DOC, relatedResource=rr), ADESSO)
        C.controlla(dict(DOC, name=[{"@value": "Laurea", "@language": "it"}, "Degree"]), ADESSO)
        with self.assertRaisesRegex(C.CredenzialeNonValida, "DATA_LOSS_DETECTION_ERROR"):
            C.controlla(dict(DOC, **{"@context": [C.CONTESTO]}), ADESSO)       # alumniOf non definito
        for f in ("2023-01-01T00:00:00.5Z", "2023-01-01T00:00:00.12345Z", "2023-01-01T00:00:00.1234567+01:00"):
            C.controlla(dict(DOC, validFrom=f), ADESSO)                                   # stesso esito su ogni Python

    @serve
    def test_verifica_completa(self):
        bits = bytearray(S.MIN_BIT // 8)
        S.scrivi_bit(bits, 3, 1, 1)
        carica = {URL_LISTA: lista(bits)}.__getitem__
        buona = F.firma(dict(DOC, credentialStatus=S.voce("revocation", 2, URL_LISTA)), seme())
        revocata = F.firma(dict(DOC, credentialStatus=S.voce("revocation", 3, URL_LISTA)), seme())
        self.assertTrue(C.verifica(buona, carica, ADESSO)["verified"])
        r = C.verifica(revocata, carica, ADESSO)
        self.assertEqual((r["verified"], r["errors"]), (False, ["credenziale con stato revocation"]))
        self.assertFalse(C.verifica(buona, None, ADESSO)["verified"])                  # stato non controllato ≠ valido
        self.assertFalse(C.verifica(dict(buona, name="x"), carica, ADESSO)["verified"])
        self.assertFalse(C.verifica(F.firma(DOC, seme()), carica, datetime(2022, 1, 1, tzinfo=timezone.utc))["verified"])


@serve
class Emittente(unittest.TestCase):
    """Rilievi della revisione del 2/12/2026: chi ha firmato, date agli estremi, indice enorme, digest impossibile."""
    ALTRO = bytes(range(1, 33))
    BASE = {"@context": [C.CONTESTO], "id": "urn:uuid:e1", "type": ["VerifiableCredential"],
            "validFrom": "2026-01-01T00:00:00Z", "credentialSubject": {"id": "urn:x:1"}}

    def _lista(self, emittente, seme_firma, revocato=None):
        bits = bytearray(S.MIN_BIT // 8)
        if revocato is not None:
            S.scrivi_bit(bits, revocato, 1, 1)
        return F.firma(S.credenziale_lista(URL_LISTA, emittente, "revocation", bits, "2026-01-01T00:00:00Z"), seme_firma)

    def test_firma_di_un_altro(self):
        io_, altro = F.did_key(seme()), F.did_key(self.ALTRO)
        c = dict(self.BASE, issuer=io_)
        mia, sua = F.firma(c, seme()), F.firma(c, self.ALTRO)
        self.assertEqual(C.verifica(mia, adesso=ADESSO, emittente_firma=True)["verified"], True)
        r = C.verifica(sua, adesso=ADESSO)                         # il modello lo ammette: ma dice chi ha firmato
        self.assertEqual(r["metodi"], [F.metodo(altro)])
        r = C.verifica(sua, adesso=ADESSO, emittente_firma=True)
        self.assertEqual((r["verified"], "issuer" in r["errors"][0]), (False, True), r)
        ogg = F.firma(dict(c, issuer={"id": io_}), seme())          # issuer come oggetto
        self.assertTrue(C.verifica(ogg, adesso=ADESSO, emittente_firma=True)["verified"])

    def test_non_valutati_nominati(self):
        c = dict(self.BASE, issuer=F.did_key(seme()))
        self.assertEqual(C.verifica(F.firma(c, seme()), adesso=ADESSO)["non_valutati"], [])
        pieno = dict(c, credentialSchema={"id": "https://e.example/s", "type": "JsonSchema"}, evidence={"type": "https://e.example/E"},
                     termsOfUse={"type": "https://e.example/T"}, refreshService={"type": "https://e.example/R"})
        for non in (["evidence"], "evidence", None, 1):
            self.assertEqual(C.verifica(non, adesso=ADESSO)["non_valutati"], [], non)
        r = C.verifica(F.firma(pieno, seme()), adesso=ADESSO)
        self.assertEqual((r["errors"], r["non_valutati"]), ([], ["credentialSchema", "evidence", "refreshService", "termsOfUse"]))

    def test_lista_di_un_altro(self):
        io_, altro = F.did_key(seme()), F.did_key(self.ALTRO)
        c = F.firma(dict(self.BASE, issuer=io_, credentialStatus=S.voce("revocation", 5, URL_LISTA)), seme())
        casi = {"vera, non revocata": (self._lista(io_, seme()), True),
                "vera, revocata": (self._lista(io_, seme(), 5), False),
                "di un altro emittente": (self._lista(altro, self.ALTRO), False),
                "a mio nome, firmata da un altro": (self._lista(io_, self.ALTRO), False)}
        for nome, (lista, atteso) in casi.items():
            r = C.verifica(c, lambda u: lista, ADESSO, emittente_firma=True)
            self.assertEqual(r["verified"], atteso, (nome, r))

    def test_date_agli_estremi(self):
        io_ = F.did_key(seme())
        for campo, v in (("validFrom", "0001-01-01T00:00:00+14:00"), ("validUntil", "9999-12-31T23:59:59-13:00")):
            r = C.verifica(F.firma(dict(self.BASE, issuer=io_, **{campo: v}), seme()), adesso=ADESSO)
            self.assertEqual((r["verified"], campo in r["errors"][0]), (False, True), r)
        for v in ("0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-13:00"):
            r = C.verifica(F.firma(dict(self.BASE, issuer=io_), seme(), expires=v), adesso=ADESSO)
            self.assertEqual((r["verified"], r["errors"][0].startswith("MALFORMED_PROOF_ERROR")), (False, True), r)

    def test_indice_enorme(self):
        io_, lista = F.did_key(seme()), self._lista(F.did_key(seme()), seme())
        for indice in ("1" * 5000, "9" * 19, str(S.MIN_BIT)):
            voce = dict(S.voce("revocation", 5, URL_LISTA), statusListIndex=indice)
            r = C.verifica(F.firma(dict(self.BASE, issuer=io_, credentialStatus=voce), seme()), lambda u: lista, ADESSO)
            self.assertEqual((r["verified"], r["errors"][0].startswith("RANGE_ERROR")), (False, True), (len(indice), r))
        voce = dict(S.voce("revocation", 5, URL_LISTA), statusListIndex=str(S.MIN_BIT - 1))
        r = C.verifica(F.firma(dict(self.BASE, issuer=io_, credentialStatus=voce), seme()), lambda u: lista, ADESSO)
        self.assertTrue(r["verified"], r)

    def test_digest_sri_impossibile(self):
        io_ = F.did_key(seme())
        for d, atteso in (("sha256-A", False), ("sha256-" + "A" * 42, False), ("sha256-" + "A" * 43 + "=", True)):
            c = F.firma(dict(self.BASE, issuer=io_, relatedResource=[{"id": "https://e.example/r", "digestSRI": d}]), seme())
            self.assertEqual(C.verifica(c, adesso=ADESSO)["verified"], atteso, d)

    def test_chiavi_di_ordine_piccolo(self):
        self.assertEqual(len(ORDINE_PICCOLO), 14)
        identita = b"\x01" + bytes(31)
        for k in sorted(ORDINE_PICCOLO):
            did = "did:key:z" + F.b58(F.PUB + k)
            prova = {"type": "DataIntegrityProof", "cryptosuite": "eddsa-jcs-2022", "created": "2026-01-01T00:00:00Z",
                     "verificationMethod": F.metodo(did), "proofPurpose": "assertionMethod", "@context": [C.CONTESTO],
                     "proofValue": "z" + F.b58(identita + bytes(32))}
            r = C.verifica(dict(self.BASE, issuer=did, proof=prova), adesso=ADESSO)
            self.assertEqual((r["verified"], "chiave pubblica rifiutata" in r["errors"][0]), (False, True), (k.hex(), r))


@serve
class Confini(unittest.TestCase):
    """I controlli che i mutanti della revisione del 2/12/2026 lasciavano vivi: ognuno con i due lati della soglia."""
    BASE = dict(Emittente.BASE, issuer=DID)

    def _rifiutata(self, c, parola, **k):
        with self.assertRaises(C.CredenzialeNonValida, msg=c) as e:
            C.controlla(c, ADESSO, **k)
        self.assertIn(parola, str(e.exception))

    def test_periodo_ai_due_lati(self):
        ora = "2026-12-02T00:00:00Z"                               # ADESSO
        C.controlla(dict(self.BASE, validFrom=ora, validUntil=ora), ADESSO)             # gli estremi sono compresi
        self._rifiutata(dict(self.BASE, validFrom="2026-12-02T00:00:01Z"), "validFrom")
        C.controlla(dict(self.BASE, validFrom="2026-12-02T00:00:01Z"), ADESSO, periodo=False)
        self._rifiutata(dict(self.BASE, validUntil="2026-12-01T23:59:59Z"), "validUntil")
        self._rifiutata(dict(self.BASE, validFrom="2026-06-01T00:00:00Z", validUntil="2026-05-31T23:59:59Z"),
                        "validUntil prima", periodo=False)

    def test_forma_minima(self):
        self._rifiutata([], "oggetto")
        self._rifiutata(dict(self.BASE, id="non url"), "id")
        self._rifiutata(dict(self.BASE, credentialSubject={"id": "non url"}), "credentialSubject.id")
        self._rifiutata(dict(self.BASE, **{"@context": [C.CONTESTO, 7]}), "@context")
        self._rifiutata(dict(self.BASE, issuer={"id": self.BASE["issuer"], "name": 7}), "issuer.name")
        self._rifiutata(dict(self.BASE, credentialSchema={"type": "JsonSchema"}), "credentialSchema.id")
        C.controlla(dict(self.BASE, evidence={"type": "https://e.example/E"}), ADESSO)   # id facoltativo altrove

    def test_presentazione(self):
        p = {"@context": [C.CONTESTO], "type": ["VerifiablePresentation"]}
        C.controlla_presentazione(dict(p, id="urn:uuid:p", holder="did:example:h", verifiableCredential=[self.BASE]))
        C.controlla_presentazione(dict(p, holder={"id": "did:example:h"}, verifiableCredential=self.BASE))
        for cattiva in ([], dict(p, id="non url"), dict(p, holder="non url"), dict(p, holder={"id": "non url"}),
                        dict(p, holder=7), dict(p, verifiableCredential="urn:x"), dict(p, verifiableCredential=[7]),
                        dict(p, type=["VerifiableCredential"])):
            with self.assertRaises(C.CredenzialeNonValida, msg=cattiva):
                C.controlla_presentazione(cattiva)

    def test_firma_ingressi(self):
        for doc, k in (([], {}), (dict(self.BASE, proof={}), {}), (self.BASE, {"sconosciuta": 1}),
                       (self.BASE, {"cryptosuite": "ecdsa-rdfc-2019"}), (dict(self.BASE, x=float("nan")), {}),
                       (self.BASE, {"created": "2026-12-02"})):
            with self.assertRaises(F.ProvaNonValida, msg=(doc, k)) as e:
                F.firma(doc, seme(), **k)
            self.assertEqual(e.exception.codice, "PROOF_GENERATION_ERROR")
        for cattivo in ("x" * 32, bytes(31), bytes(33)):
            with self.assertRaises(ValueError, msg=cattivo):
                F.did_key(cattivo)
        for cattiva in (7, "Q" + F.b58(F.PRIV + bytes(32)), ""):
            with self.assertRaises(ValueError, msg=cattiva):
                F.seme_da_multibase(cattiva)

    def test_scadenza_della_prova_e_catena(self):
        c = F.firma(self.BASE, seme(), expires="2026-12-02T00:00:00Z")
        self.assertEqual(F.verifica(c, adesso=ADESSO), [c["proof"]["verificationMethod"]])     # all'istante vale ancora
        with self.assertRaises(F.ProvaNonValida) as e:
            F.verifica(c, adesso=datetime(2026, 12, 2, 0, 0, 1, tzinfo=timezone.utc))
        self.assertIn("scaduta", str(e.exception))
        c = F.firma(self.BASE, seme())
        for rif in (7, [], [7], {"a": 1}):
            with self.assertRaises(F.ProvaNonValida, msg=rif) as e:
                F.verifica(dict(c, proof=dict(c["proof"], previousProof=rif)), adesso=ADESSO)
            self.assertEqual(e.exception.codice, "MALFORMED_PROOF_ERROR", rif)

    def test_lista_malformata(self):
        io_ = F.did_key(seme())
        voce = S.voce("revocation", 5, URL_LISTA)
        buona = S.credenziale_lista(URL_LISTA, io_, "revocation", bytearray(S.MIN_BIT // 8), "2026-01-01T00:00:00Z")
        self.assertTrue(S.valida(voce, lambda u: F.firma(buona, seme()), ADESSO)["valid"])
        for cambio in (None, {"statusPurpose": 7}, {"statusPurpose": []}, {"statusPurpose": ["revocation", 7]}):
            sogg = [buona["credentialSubject"]] if cambio is None else dict(buona["credentialSubject"], **cambio)
            lista = F.firma(dict(buona, credentialSubject=sogg), seme())      # None: il soggetto come elenco
            with self.assertRaises(S.StatoNonValido, msg=cambio) as e:
                S.valida(voce, lambda u: lista, ADESSO)
            self.assertEqual(e.exception.codice, "MALFORMED_VALUE_ERROR", cambio)
        for size in (0, 9, True):
            with self.assertRaises(S.StatoNonValido, msg=size):
                S.valida(dict(voce, statusSize=size), lambda u: F.firma(buona, seme()), ADESSO)
        with self.assertRaises(S.StatoNonValido):
            S.voce("revocation", -1, URL_LISTA)
        with self.assertRaises(S.StatoNonValido):
            S.codifica(bytearray(S.MIN_BIT // 8 - 1))
        S.codifica(bytearray(S.MAX_BIT // 8))
        with self.assertRaises(S.StatoNonValido):
            S.codifica(bytearray(S.MAX_BIT // 8 + 1))

    def test_la_libreria_accetta_le_chiavi_di_ordine_piccolo(self):
        from cryptography.hazmat.primitives.asymmetric import ed25519
        universale = b"\x01" + bytes(63)                 # R = identità, S = 0
        for k in sorted(ORDINE_PICCOLO):                          # la misura: la libreria le accetta, per documenti diversi
            buone = 0
            for i in range(256):
                try:
                    ed25519.Ed25519PublicKey.from_public_bytes(k).verify(universale, bytes([i]) * 32)
                    buone += 1
                except Exception:   # InvalidSignature o chiave rifiutata dalla libreria
                    pass
            self.assertGreaterEqual(buone, 2, k.hex())

    def test_scadenza_senza_fuso_e_con_frazione(self):
        dopo = datetime(2026, 12, 2, 0, 0, 1, tzinfo=timezone.utc)
        for expires in ("2026-12-02T00:00:00", "2026-12-02T00:00:00.5Z", "2026-12-02T01:00:00.25+01:00"):
            c = F.firma(self.BASE, seme(), expires=expires)
            self.assertEqual(len(F.verifica(c, adesso=ADESSO)), 1, expires)        # senza fuso: UTC
            with self.assertRaises(F.ProvaNonValida, msg=expires):
                F.verifica(c, adesso=dopo)

    def test_domain_come_insieme(self):
        c = F.firma(self.BASE, seme(), domain=["a.example", "b.example"], challenge="c1")
        F.verifica(c, domain=["b.example", "a.example"], challenge="c1", adesso=ADESSO)
        for domain, challenge, codice in (("a.example", "c1", "INVALID_DOMAIN_ERROR"), (["a.example"], "c1", "INVALID_DOMAIN_ERROR"),
                                          (["a.example", "b.example"], "c2", "INVALID_CHALLENGE_ERROR")):
            with self.assertRaises(F.ProvaNonValida, msg=(domain, challenge)) as e:
                F.verifica(c, domain=domain, challenge=challenge, adesso=ADESSO)
            self.assertEqual(e.exception.codice, codice)
        uno = F.firma(self.BASE, seme(), domain="a.example")
        F.verifica(uno, domain=["a.example"], adesso=ADESSO)                          # un testo vale l'elenco di uno

    def test_voce_e_lista_ai_limiti(self):
        self.assertEqual(S.voce("revocation", 0, URL_LISTA)["statusListIndex"], "0")
        self.assertNotIn("id", S.voce("revocation", 0, URL_LISTA))
        self.assertEqual(S.voce("revocation", 0, URL_LISTA, URL_LISTA + "#0")["id"], URL_LISTA + "#0")
        self.assertNotIn("statusSize", S.voce("revocation", 0, URL_LISTA))
        msg = [{"status": hex(i), "message": str(i)} for i in range(4)]
        self.assertEqual(S.voce("message", 0, URL_LISTA, dimensione=2, messaggi=msg)["statusSize"], 2)
        with self.assertRaises(S.StatoNonValido):
            S.voce("message", 0, URL_LISTA, dimensione=2)                              # senza messaggi
        with self.assertRaises(S.StatoNonValido):
            S.voce("message", 0, URL_LISTA, dimensione=2, messaggi=[dict(msg[0], status=7)] + msg[1:])
        piena = bytearray(S.MAX_BIT // 8)
        self.assertEqual(len(S.espandi(S.codifica(piena))), S.MAX_BIT // 8)            # il limite è compreso
        l1 = S.credenziale_lista(URL_LISTA, DID, "revocation", bytearray(S.MIN_BIT // 8), "2026-01-01T00:00:00Z")
        l2 = S.credenziale_lista(URL_LISTA, DID, "revocation", bytearray(S.MIN_BIT // 8), "2026-01-01T00:00:00Z",
                                 "2027-01-01T00:00:00Z")
        self.assertEqual(("validUntil" in l1, l2["validUntil"]), (False, "2027-01-01T00:00:00Z"))


if __name__ == "__main__":
    unittest.main()
