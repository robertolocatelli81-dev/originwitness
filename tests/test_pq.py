"""Suite post-quantistiche (originwitness/vc/firma.py): mldsa44-*-2024 e slhdsa128-*-2024 della specifica W3C
Quantum-Resistant Cryptosuites v1.0 (FPWD 16/06/2026). I vettori della specifica non stanno nel repo: con
ORIGINWITNESS_PQ_VETTORI (cartella scaricata da norme/scarica_file.py, fonti w3c_pq_*) si provano anche quelli."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, json, os, sys, tempfile, unittest
from unittest import mock

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.vc import firma as F, jsonld as J, uscite as U  # noqa: E402

try:
    F._ed25519()
    J._pyld()
    MANCA = None
except (F.ProvaNonValida, J.JsonLdNonValido) as e:
    MANCA = str(e)
try:
    import slhdsa  # noqa: F401
    SENZA_SLH = None
except ImportError:
    SENZA_SLH = "pacchetto facoltativo SLH-DSA assente"
serve = unittest.skipIf(MANCA, f"dipendenza facoltativa assente ({MANCA})")
serve_slh = unittest.skipIf(MANCA or SENZA_SLH, f"dipendenza facoltativa assente ({MANCA or SENZA_SLH})")
VETTORI = os.environ.get("ORIGINWITNESS_PQ_VETTORI")
con_vettori = unittest.skipUnless(VETTORI, "ORIGINWITNESS_PQ_VETTORI non impostato: vettori W3C non scaricati")
FILE = {"mldsa44-jcs-2024": "w3c_pq_mldsa44_jcs.json", "mldsa44-rdfc-2024": "w3c_pq_mldsa44_rdfc.json",
        "mldsa65-jcs-2024": "w3c_pq_mldsa65_jcs.json", "mldsa65-rdfc-2024": "w3c_pq_mldsa65_rdfc.json",
        "slhdsa128-jcs-2024": "w3c_pq_slhdsa128_jcs.json", "slhdsa128-rdfc-2024": "w3c_pq_slhdsa128_rdfc.json"}
DOC = {"@context": ["https://www.w3.org/ns/credentials/v2"], "type": ["VerifiableCredential"],
       "issuer": "did:example:1", "credentialSubject": {"id": "did:example:2"}}
CITTADINANZA = "https://w3id.org/citizenship/v4rc1"
SEME_ED = bytes(range(32))
SEME_ML = b"\x9a\x26" + bytes(range(1, 33))
SEME_ML65 = b"\x9b\x26" + bytes(range(1, 33))


def vettore(suite):
    with open(os.path.join(VETTORI, FILE[suite]), encoding="utf-8") as fh:
        return json.load(fh)


@serve
@con_vettori
class VettoriW3C(unittest.TestCase):
    """I vettori usano il contesto citizenship v4rc1 (W3C CCG, copia in tests/, vedi NOTICE): solo qui, poi tolto."""
    def setUp(self):
        J.CONTESTI[CITTADINANZA] = (os.path.join(QUI, "contesto_citizenship_v4rc1.jsonld"), None)
        self.addCleanup(J.CONTESTI.pop, CITTADINANZA, None)

    def test_mldsa44_e_mldsa65_jcs_e_rdfc(self):
        for s in ("mldsa44-jcs-2024", "mldsa44-rdfc-2024", "mldsa65-jcs-2024", "mldsa65-rdfc-2024"):
            v = vettore(s)
            self.assertEqual(F.verifica(v), [v["proof"]["verificationMethod"]], s)

    @serve_slh
    def test_slhdsa128_jcs_e_rdfc(self):
        for s in ("slhdsa128-jcs-2024", "slhdsa128-rdfc-2024"):
            v = vettore(s)
            self.assertEqual(F.verifica(v), [v["proof"]["verificationMethod"]], s)

    def test_hash_data_come_la_specifica(self):
        """hashData (configurazione e documento) di ogni vettore = commonAlgs/hashing-combined.json della specifica al
        commit fissato (SHA-384 per mldsa65, anche nelle etichette RDFC-1.0 dei nodi anonimi)."""
        with open(os.path.join(VETTORI, "w3c_pq_hash_data.json"), encoding="utf-8") as fh:
            attesi = json.load(fh)
        for s in FILE:
            v = vettore(s)
            p = {k: x for k, x in v["proof"].items() if k != "proofValue"}
            doc = {k: x for k, x in v.items() if k != "proof"}
            self.assertEqual(F._hash_data(doc, dict(p, **{"@context": doc["@context"]})).hex(), attesi[s], s)
        self.assertEqual(len(attesi["mldsa65-rdfc-2024"]), 2 * 96)

    def test_firma_mldsa_con_la_chiave_della_specifica(self):
        """Con il seme della specifica: stessa did:key, stessa prova al byte tranne proofValue (FIPS 204 con
        casualità), e la nostra firma vale."""
        with open(os.path.join(VETTORI, "w3c_pq_chiavi_mldsa.json"), encoding="utf-8") as fh:
            chiavi = json.load(fh)
        for alg in ("mldsa44", "mldsa65"):
            segreto = F.ALG[alg][4] + bytes.fromhex(chiavi[alg]["secretSeedHex"])
            self.assertEqual(F.did_key(segreto), "did:key:" + chiavi[alg]["publicKeyMultibase"], alg)
            for forma in ("jcs", "rdfc"):
                s = f"{alg}-{forma}-2024"
                v = vettore(s)
                p = v["proof"]
                mia = F.firma({a: b for a, b in v.items() if a != "proof"}, segreto, proofPurpose=p["proofPurpose"],
                              created=p["created"], cryptosuite=s, verificationMethod=p["verificationMethod"])
                self.assertEqual({a: b for a, b in mia["proof"].items() if a != "proofValue"},
                                 {a: b for a, b in p.items() if a != "proofValue"}, s)
                self.assertEqual(F.verifica(mia), [p["verificationMethod"]], s)

    @serve_slh
    def test_firma_con_la_chiave_della_specifica(self):
        """La firma SLH-DSA del vettore usa la casualità di FIPS 205 (non si riproduce al byte); la nostra, con la stessa
        chiave e la stessa configurazione, vale e dà la stessa did:key."""
        with open(os.path.join(VETTORI, "w3c_pq_chiavi_slhdsa.json"), encoding="utf-8") as fh:
            k = json.load(fh)["slh128s"]
        segreto = b"\x9d\x26" + bytes.fromhex(k["secretKeyHex"])
        self.assertEqual(F.did_key(segreto), "did:key:" + k["publicKeyMultibase"])
        for s in ("slhdsa128-jcs-2024", "slhdsa128-rdfc-2024"):
            v = vettore(s)
            senza = {a: b for a, b in v.items() if a != "proof"}
            p = v["proof"]
            mia = F.firma(senza, segreto, proofPurpose=p["proofPurpose"], created=p["created"], cryptosuite=s,
                          verificationMethod=p["verificationMethod"])     # la specifica usa la did senza frammento
            self.assertEqual({a: b for a, b in mia["proof"].items() if a != "proofValue"},
                             {a: b for a, b in p.items() if a != "proofValue"}, s)
            self.assertEqual(F.verifica(mia), [p["verificationMethod"]], s)

    def test_vettori_alterati_rifiutati(self):
        """Controllo negativo: un carattere della firma, del documento o della chiave cambiato = rifiuto."""
        for s in FILE:
            if s.startswith("slh") and SENZA_SLH:
                continue
            v = vettore(s)
            for cambia in (lambda d: d.__setitem__("name", d["name"] + "!"),
                           lambda d: d["proof"].__setitem__("proofValue", d["proof"]["proofValue"][:-2] + (
                               "AA" if d["proof"]["proofValue"][-2:] != "AA" else "BA")),
                           lambda d: d["proof"].__setitem__("cryptosuite", "eddsa-jcs-2022")):
                d = copy.deepcopy(v)
                cambia(d)
                with self.assertRaises(F.ProvaNonValida, msg=s):
                    F.verifica(d)


@serve
class Suite(unittest.TestCase):
    def test_andata_e_ritorno_mldsa44(self):
        for forma in ("jcs", "rdfc"):
            s = F.firma(DOC, SEME_ML, cryptosuite=F.suite("mldsa44", forma))
            self.assertTrue(s["proof"]["proofValue"].startswith("u"))
            self.assertTrue(s["proof"]["verificationMethod"].startswith("did:key:u"))
            self.assertEqual(F.verifica(s), [s["proof"]["verificationMethod"]])

    def test_prova_jcs_della_bozza_di_prima_ancora_valida(self):
        # fino al 07/12/2026 (commit 5eff0a6) la bozza voleva il @context solo nella configurazione firmata: quelle prove valgono ancora
        for seme in (SEME_ML, SEME_ML65):
            v = _a_mano(seme, F.metodo(F.did_key(seme)))
            self.assertNotIn("@context", v["proof"])
            self.assertEqual(F.verifica(v), [v["proof"]["verificationMethod"]])

    def test_andata_e_ritorno_mldsa65(self):
        seme, did = F.chiave_nuova("mldsa65")
        self.assertEqual((len(seme), seme[:2]), (34, b"\x9b\x26"))
        for forma in ("jcs", "rdfc"):
            s = F.firma(DOC, SEME_ML65, cryptosuite=F.suite("mldsa65", forma))
            self.assertEqual(F.verifica(s), [s["proof"]["verificationMethod"]])
            self.assertEqual(len(F._da_multibase(s["proof"]["proofValue"], "u")), 3309)
            self.assertEqual("@context" in s["proof"], forma == "jcs")     # bozza degli editori dal 07/12/2026
        s = F.firma(DOC, seme)
        self.assertEqual((s["proof"]["cryptosuite"], F.verifica(s)), ("mldsa65-jcs-2024", [F.metodo(did)]))
        with self.assertRaises(F.ProvaNonValida):          # firma ML-DSA-65 dichiarata come ML-DSA-44
            F.verifica(dict(s, proof=dict(s["proof"], cryptosuite="mldsa44-jcs-2024")))

    @serve_slh
    def test_andata_e_ritorno_slhdsa128(self):
        seme, did = F.chiave_nuova("slhdsa128")
        self.assertEqual((len(seme), seme[:2]), (66, b"\x9d\x26"))
        s = F.firma(DOC, seme)
        self.assertEqual(s["proof"]["cryptosuite"], "slhdsa128-jcs-2024")
        self.assertEqual(F.verifica(s), [F.metodo(did)])

    def test_segreti(self):
        self.assertEqual(F._segreto(SEME_ED)[0], "eddsa")
        self.assertEqual(F._segreto(SEME_ML)[0], "mldsa44")
        self.assertEqual(F._segreto(SEME_ML65)[0], "mldsa65")
        for male in (b"", bytes(31), bytes(33), b"\x9a\x26" + bytes(31), b"\x9d\x26" + bytes(32), b"\x00\x00" + bytes(32),
                     "testo", None):
            with self.assertRaises(ValueError, msg=male):
                F._segreto(male)
        with self.assertRaises(F.ProvaNonValida):          # suite di un altro algoritmo
            F.firma(DOC, SEME_ED, cryptosuite="mldsa44-jcs-2024")

    def test_confusione_di_chiavi_e_codifiche(self):
        """Una prova ML-DSA con la chiave di un altro algoritmo, una firma in un'altra base o non canonica: rifiuto."""
        s = F.firma(DOC, SEME_ML)
        ed = F.firma(DOC, SEME_ED)
        casi = [dict(s["proof"], verificationMethod=ed["proof"]["verificationMethod"]),
                dict(ed["proof"], cryptosuite="mldsa44-jcs-2024"),
                dict(s["proof"], cryptosuite="eddsa-jcs-2022"),
                dict(s["proof"], proofValue="z" + F.b58(F.da_b64url(s["proof"]["proofValue"]))),
                dict(s["proof"], proofValue=s["proof"]["proofValue"] + "="),
                dict(s["proof"], proofValue=s["proof"]["proofValue"][:-4]),
                dict(s["proof"], proofValue=s["proof"]["proofValue"].replace("-", "+").replace("_", "/")),
                dict(s["proof"], verificationMethod=s["proof"]["verificationMethod"] + "x"),
                dict(s["proof"], verificationMethod=s["proof"]["verificationMethod"].split("#")[0] + "#altro"),
                dict(s["proof"], cryptosuite="mldsa65-jcs-2024")]
        for p in casi:
            with self.assertRaises(F.ProvaNonValida, msg=p):
                F.verifica(dict(DOC, proof=p))

    def test_ultimo_carattere_non_canonico(self):
        """base64url: due stringhe diverse per gli stessi byte (bit di coda) = la seconda è rifiutata."""
        s = F.firma(DOC, SEME_ML)
        pv = s["proof"]["proofValue"]
        alfabeto = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        altra = pv[:-1] + alfabeto[alfabeto.index(pv[-1]) ^ 1]
        with self.assertRaises(F.ProvaNonValida):
            F.verifica(dict(DOC, proof=dict(s["proof"], proofValue=altra)))

    def test_senza_slhdsa_rifiuto_con_motivo(self):
        s = F.firma(DOC, SEME_ML)
        p = dict(s["proof"], cryptosuite="slhdsa128-jcs-2024",
                 verificationMethod="did:key:" + F.multibase_b64url(b"\xa0\x24" + bytes(32)),
                 proofValue=F.multibase_b64url(bytes(7856)))
        with mock.patch.dict(sys.modules, {"slhdsa": None}):
            with self.assertRaises(F.ProvaNonValida) as e:
                F.verifica(dict(DOC, proof=p))
        self.assertIn("SLH-DSA", str(e.exception))


@serve
class Ibrida(unittest.TestCase):
    def credenziale(self):
        from originwitness.legalita import protocolli
        return U.credenziale_di("protocollo", protocolli.tabella()[0], SEME_ED, "urn:uuid:p1", "2026-12-01T00:00:00Z",
                                altri=[SEME_ML])

    def test_due_prove_e_firmatari(self):
        c = self.credenziale()
        self.assertEqual([p["cryptosuite"] for p in c["proof"]], ["eddsa-jcs-2022", "mldsa44-jcs-2024"])
        ed, ml = F.did_key(SEME_ED), F.did_key(SEME_ML)
        r = U.verifica(c, firmatari=[ed, ml])
        self.assertTrue(r["verified"], r)
        self.assertEqual(r["firmatari"], sorted([ed, ml]))

    def test_tolta_la_prova_post_quantistica(self):
        """Il declassamento: chi toglie la prova ML-DSA lascia una credenziale firmata solo Ed25519. Senza
        --firmatario è valida (lo dice "firmatari"); chi esige la chiave post-quantistica la rifiuta."""
        c = self.credenziale()
        sola = dict(c, proof=c["proof"][0])
        ml = F.did_key(SEME_ML)
        self.assertTrue(U.verifica(sola)["verified"])
        r = U.verifica(sola, firmatari=[F.did_key(SEME_ED), ml])
        self.assertFalse(r["verified"])
        self.assertIn(f"firmatario {ml}: nessuna prova valida con questa chiave", r["errors"])

    def test_tolta_la_prova_ed25519(self):
        """L'issuer è la chiave Ed25519: con la sola prova ML-DSA nessuna prova è dell'emittente dichiarato."""
        c = self.credenziale()
        self.assertFalse(U.verifica(dict(c, proof=c["proof"][1]))["verified"])

    def test_prova_post_quantistica_alterata(self):
        c = self.credenziale()
        p = copy.deepcopy(c)
        p["proof"][1]["proofValue"] = F.firma(DOC, SEME_ML)["proof"]["proofValue"]   # firma vera di un altro documento
        self.assertFalse(U.verifica(p)["verified"])

    def test_firmatari_non_validi(self):
        c = self.credenziale()
        for f in ([], ["did:example:1"], ["did:key:u+/"], [1]):
            with self.assertRaises(U.UscitaNonValida, msg=f):
                U.verifica(c, firmatari=f)


@serve
class RigaDiComando(unittest.TestCase):
    def esegui(self, *argv):
        from originwitness.vc import __main__ as M
        import io
        out, err = io.StringIO(), io.StringIO()
        return M.esegui(list(argv), out, err), out.getvalue(), err.getvalue()

    def test_chiave_mldsa_ed_emissione_ibrida(self):
        from originwitness.legalita import protocolli
        with tempfile.TemporaryDirectory() as d:
            ed, ml = os.path.join(d, "ed.bin"), os.path.join(d, "ml.bin")
            rc, out, err = self.esegui("chiave", "--uscita", ed)
            did_ed = json.loads(out)["did"]
            rc2, out2, err2 = self.esegui("chiave", "--uscita", ml, "--algoritmo", "mldsa44")
            self.assertEqual((rc, rc2), (0, 0), err + err2)
            did_ml = json.loads(out2)["did"]
            self.assertTrue(did_ml.startswith("did:key:u"))
            self.assertEqual(os.path.getsize(ml), 34)
            if os.name != "nt":
                self.assertEqual(os.stat(ml).st_mode & 0o777, 0o600)
            doc = os.path.join(d, "p.json")
            with open(doc, "w", encoding="utf-8") as fh:
                json.dump(protocolli.tabella()[0], fh)
            rc, out, err = self.esegui("emetti", "--tipo", "protocollo", "--file", doc, "--seme", ed, "--seme", ml,
                                       "--id", "urn:uuid:p1", "--dal", "2026-12-01T00:00:00Z", "--suite", "rdfc")
            self.assertEqual(rc, 0, err)
            vc = os.path.join(d, "vc.json")
            c = json.loads(out)
            self.assertEqual([p["cryptosuite"] for p in c["proof"]], ["eddsa-rdfc-2022", "mldsa44-rdfc-2024"])
            with open(vc, "w", encoding="utf-8") as fh:
                fh.write(out)
            rc, out, _ = self.esegui("verifica", "--file", vc, "--firmatario", did_ed, "--firmatario", did_ml)
            self.assertEqual((rc, json.loads(out)["verified"]), (0, True))
            with open(vc, "w", encoding="utf-8") as fh:
                json.dump(dict(c, proof=c["proof"][0]), fh)
            rc, out, _ = self.esegui("verifica", "--file", vc, "--firmatario", did_ed, "--firmatario", did_ml)
            self.assertEqual((rc, json.loads(out)["verified"]), (1, False))


def _a_mano(seme, vm, contesto_nella_prova=None):
    """Una prova fatta fuori da F.firma, con il verificationMethod voluto (per le forme che F.firma non emette)."""
    alg, raw = F._segreto(seme)
    p = {"type": "DataIntegrityProof", "cryptosuite": F.suite(alg), "created": "2026-12-01T00:00:00Z",
         "verificationMethod": vm, "proofPurpose": "assertionMethod"}
    cfg = dict(p, **{"@context": DOC["@context"]})
    if alg == "eddsa":
        p = cfg
    sig = F._firma_grezza(alg, raw, F._hash_data(DOC, cfg))
    return dict(DOC, proof=dict(p, proofValue=F._multibase(sig, F.ALG[alg][1])))


@serve
class Revisione(unittest.TestCase):
    """Revisione del 3/12/2026: ogni test era rosso prima della correzione."""
    def test_frammento_vuoto_rifiutato(self):
        for seme in (SEME_ED, SEME_ML):
            did = F.did_key(seme)
            F.verifica(_a_mano(seme, F.metodo(did)))                       # controllo: la forma giusta passa
            with self.assertRaises(F.ProvaNonValida, msg=did[:16]):
                F.verifica(_a_mano(seme, did + "#"))
        with self.assertRaises(F.ProvaNonValida):                         # EdDSA: il frammento è obbligatorio
            F.verifica(_a_mano(SEME_ED, F.did_key(SEME_ED)))

    def test_chiave_di_lunghezza_sbagliata(self):
        """Il motivo è la lunghezza della Multikey, non «firma non valida»."""
        for alg, base in (("eddsa", "z"), ("mldsa44", "u")):
            corta = "did:key:" + F._multibase(F.ALG[alg][0] + bytes(F.ALG[alg][2] - 1), base)
            with self.assertRaises(F.ProvaNonValida) as e:
                F._chiave_pubblica(F.metodo(corta), alg)
            self.assertIn("multikey", str(e.exception))

    def test_eddsa_senza_frammento_non_si_emette(self):
        """F.firma non emette una prova che F.verifica rifiuta."""
        with self.assertRaises(F.ProvaNonValida) as e:
            F.firma(DOC, SEME_ED, verificationMethod=F.did_key(SEME_ED))
        self.assertEqual(e.exception.codice, "PROOF_GENERATION_ERROR")
        F.verifica(F.firma(DOC, SEME_ML, verificationMethod=F.did_key(SEME_ML)))      # come nei vettori W3C

    def test_troppe_prove(self):
        d = F.firma(DOC, SEME_ED)
        F.verifica(dict(d, proof=[d["proof"]] * F.MAX_PROVE))
        with self.assertRaises(F.ProvaNonValida) as e:
            F.verifica(dict(d, proof=[d["proof"]] * (F.MAX_PROVE + 1)))
        self.assertEqual(e.exception.codice, "MALFORMED_PROOF_ERROR")

    def test_libreria_senza_mldsa(self):
        """Una cryptography costruita su una OpenSSL senza ML-DSA: rifiuto con il motivo, non «firma non valida» né
        una traccia d'errore."""
        from cryptography.exceptions import UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric import mldsa
        d = F.firma(DOC, SEME_ML)
        with mock.patch.object(mldsa.MLDSA44PublicKey, "from_public_bytes", side_effect=UnsupportedAlgorithm("x")):
            with self.assertRaises(F.ProvaNonValida) as e:
                F.verifica(d)
        self.assertIn("non ha ML-DSA", str(e.exception))
        with mock.patch.object(mldsa.MLDSA44PrivateKey, "from_seed_bytes", side_effect=UnsupportedAlgorithm("x")):
            for f in (lambda: F.firma(DOC, SEME_ML), lambda: F.did_key(SEME_ML)):
                with self.assertRaises(F.ProvaNonValida) as e:
                    f()
                self.assertEqual(e.exception.codice, "PROOF_GENERATION_ERROR")

    @serve_slh
    def test_segreto_slhdsa_incoerente(self):
        s, _ = F.chiave_nuova("slhdsa128")
        with self.assertRaises(F.ProvaNonValida) as e:
            F.firma(DOC, s[:34] + bytes(16) + s[50:])          # PK.seed che non è quello della radice
        self.assertEqual(e.exception.codice, "PROOF_GENERATION_ERROR")

    def test_stessa_chiave_due_volte(self):
        from originwitness.legalita import protocolli
        with self.assertRaises(U.UscitaNonValida):
            U.credenziale_di("protocollo", protocolli.tabella()[0], SEME_ED, "urn:uuid:p1", "2026-12-01T00:00:00Z",
                             altri=[SEME_ED])

    def test_lista_di_stato_con_la_sola_ed25519(self):
        """Credenziale ibrida revocata: chi falsifica la sola Ed25519 (qui: ha il seme) non toglie la revoca con una
        lista sua, se chi verifica esige i due firmatari."""
        from originwitness.legalita import protocolli
        from originwitness.vc import stato as ST
        url = "https://example.org/lista/1"
        ed, ml = F.did_key(SEME_ED), F.did_key(SEME_ML)
        c = U.credenziale_di("protocollo", protocolli.tabella()[0], SEME_ED, "urn:uuid:p1", "2026-12-01T00:00:00Z",
                             stato=[ST.voce("revocation", 5, url, url + "#5")], altri=[SEME_ML])
        pulita = ST.credenziale_lista(url, ed, "revocation", bytearray(ST.MIN_BIT // 8), "2026-12-03T00:00:00Z")
        sola = F.firma(pulita, SEME_ED)
        ibrida = F.firma(sola, SEME_ML, aggiungi=True)
        self.assertTrue(U.verifica(c, lambda u: ibrida, firmatari=[ed, ml])["verified"])
        self.assertTrue(U.verifica(c, lambda u: sola)["verified"])            # senza firmatari: come prima
        r = U.verifica(c, lambda u: sola, firmatari=[ed, ml])
        self.assertFalse(r["verified"])
        self.assertIn(f"firmatario {ml}: nessuna prova valida con questa chiave", r["errors"][0])

    def test_riga_di_comando_lista_ibrida_e_fifo(self):
        from originwitness.vc import __main__ as M
        import io

        def esegui(*argv):
            out, err = io.StringIO(), io.StringIO()
            return M.esegui(list(argv), out, err), out.getvalue(), err.getvalue()
        with tempfile.TemporaryDirectory() as d:
            ed, ml, l1, l2 = (os.path.join(d, n) for n in ("ed.bin", "ml.bin", "l1.json", "l2.json"))
            self.assertEqual(esegui("chiave", "--uscita", ed)[0], 0)
            self.assertEqual(esegui("chiave", "--uscita", ml, "--algoritmo", "mldsa44")[0], 0)
            rc, _, err = esegui("lista", "nuova", "--id", "https://example.org/l", "--scopo", "revocation", "--seme", ed,
                                "--seme", ml, "--dal", "2026-12-01T00:00:00Z", "--uscita", l1)
            self.assertEqual(rc, 0, err)
            rc, _, err = esegui("lista", "imposta", "--file", l1, "--indice", "5", "--valore", "1", "--seme", ed,
                                "--seme", ml, "--dal", "2026-12-02T00:00:00Z", "--uscita", l2)
            self.assertEqual(rc, 0, err)
            with open(l2, encoding="utf-8") as fh:
                self.assertEqual([p["cryptosuite"] for p in json.load(fh)["proof"]],
                                 ["eddsa-jcs-2022", "mldsa44-jcs-2024"])
            # una lista con la sola prova classica non diventa a doppia firma passando di qui (29/12/2026: rc 0)
            c1, c2 = os.path.join(d, "c1.json"), os.path.join(d, "c2.json")
            rc, _, err = esegui("lista", "nuova", "--id", "https://example.org/c", "--scopo", "revocation", "--solo-classica",
                                "--seme", ed, "--dal", "2026-12-01T00:00:00Z", "--uscita", c1)
            self.assertEqual(rc, 0, err)
            rc, _, err = esegui("lista", "imposta", "--file", c1, "--indice", "5", "--valore", "1", "--seme", ed,
                                "--seme", ml, "--dal", "2026-12-02T00:00:00Z", "--uscita", c2)
            self.assertEqual((rc, "prova valida di ognuna" in err, os.path.exists(c2)), (2, True, False), err)
            rc, _, err = esegui("lista", "imposta", "--file", c1, "--indice", "5", "--valore", "1", "--solo-classica",
                                "--seme", ed, "--dal", "2026-12-02T00:00:00Z", "--uscita", c2)
            self.assertEqual(rc, 0, err)                          # la stessa, con la sola chiave che l'ha firmata
            rc, _, err = esegui("lista", "nuova", "--id", "https://example.org/l", "--scopo", "revocation", "--seme", ed,
                                "--seme", ed, "--dal", "2026-12-01T00:00:00Z", "--uscita", os.path.join(d, "l3.json"))
            self.assertEqual(rc, 2, err)
            if hasattr(os, "mkfifo"):
                fifo = os.path.join(d, "fifo")
                os.mkfifo(fifo, 0o600)
                rc, _, err = esegui("lista", "nuova", "--id", "https://example.org/l", "--scopo", "revocation",
                                    "--seme", fifo, "--dal", "2026-12-01T00:00:00Z", "--uscita",
                                    os.path.join(d, "l4.json"))
                self.assertEqual(rc, 2)
                self.assertIn("not a regular file", err)


if __name__ == "__main__":
    unittest.main()
