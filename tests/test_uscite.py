"""Test di originwitness/vc/uscite.py e della riga di comando python -m originwitness.vc (originwitness/vc/USCITE.md). Dati sintetici."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, hashlib, io, json, os, sys, tempfile, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
sys.path.insert(0, QUI)
from originwitness.vc import credenziale as C, firma as F, jsonld as J, stato as S  # noqa: E402

try:
    F._ed25519()
    J._pyld()
    MANCA = None
except (F.ProvaNonValida, J.JsonLdNonValido) as e:
    MANCA = str(e)
serve = unittest.skipIf(MANCA, f"dipendenza facoltativa assente ({MANCA})")

SEME = bytes(range(32))
DAL = "2026-12-01T10:00:00Z"                                  # passata: il test non dipende dall'ora


def ricevuta(trovata=True):
    from originwitness.legalita import white_list as W
    return W.ricevuta("https://prefettura.interno.gov.it/sites/default/files/99/x.pdf", b"%PDF sint",
                      "2026-11-30T10:00:00Z", {}, None, "iscritti", "12345678903", SEME, trovata, "operatore", "2026-11-30T10:00:00Z")


def scheda():
    from originwitness.bilancio import conserva
    return conserva.scheda("dds", b"<SubmitDdsRequest/>", "2026-11-15", "26BE7XTVCZAQ2S", "SFFCB4Y3", SEME)


def fascicolo_byte():
    import test_fascicolo as T
    return T.nuovo()


def rifirma(c):
    d = {k: v for k, v in c.items() if k != "proof"}
    return F.firma(d, SEME, cryptosuite=c["proof"]["cryptosuite"])


@serve
class Uscite(unittest.TestCase):
    def setUp(self):
        from originwitness.vc import uscite
        self.U = uscite

    def test_tre_uscite_e_due_suite(self):
        for tipo, doc in (("ricevuta", ricevuta()), ("conservazione", scheda()), ("fascicolo", fascicolo_byte())):
            for suite in ("eddsa-jcs-2022", "eddsa-rdfc-2022"):
                c = self.U.credenziale_di(tipo, doc, SEME, f"urn:uuid:{tipo}", DAL, cryptosuite=suite)
                r = self.U.verifica(c, documento_fascicolo=doc if tipo == "fascicolo" else None)
                self.assertEqual((r["verified"], r["tipo"]), (True, tipo), (tipo, suite, r))
                self.assertEqual(c["type"], ["VerifiableCredential", self.U.TIPI[tipo][0]])
        c = self.U.credenziale_di("ricevuta", ricevuta(), SEME, "urn:uuid:1", DAL)
        self.assertNotIn("12345678903", json.dumps(c))                          # la partita IVA mai in chiaro
        self.assertEqual(c["credentialSubject"]["impronta"], __import__("originwitness.legalita.white_list").legalita.white_list.impronta(
            ricevuta()))

    def test_contenuto_ritoccato_e_rifirmato(self):
        # chi rifirma con una chiave valida un soggetto che il documento non dà: firma buona, contenuto respinto
        c = self.U.credenziale_di("ricevuta", ricevuta(), SEME, "urn:uuid:1", DAL)
        for via, valore in ((("esito",), "assente_dichiarata"), (("impronta",), "0" * 64), (("documento", "esito"), "assente_dichiarata"),
                            (("documento", "url"), "https://altro.invalid/x"), (("formato",), "altro")):
            d = copy.deepcopy(c)
            t = d["credentialSubject"]
            for k in via[:-1]:
                t = t[k]
            t[via[-1]] = valore
            r = self.U.verifica(rifirma(d))
            self.assertFalse(r["verified"], via)
        d = copy.deepcopy(c)
        d["relatedResource"][0]["digestSRI"] = "sha384-" + "A" * 64
        self.assertIn("digest del contesto", self.U.verifica(rifirma(d))["errors"][0])
        d = copy.deepcopy(c)
        d["@context"].append("https://www.w3.org/ns/credentials/examples/v2")
        self.assertIn("non è una credenziale di questo progetto", self.U.verifica(rifirma(d))["errors"][0])
        generica = F.firma({"@context": [C.CONTESTO], "type": "VerifiableCredential",
                            "issuer": F.did_key(SEME), "credentialSubject": {"id": "did:example:1"}}, SEME)
        self.assertIn("non è una credenziale di questo progetto", self.U.verifica(generica)["errors"][0])

    def test_fascicolo_confrontato_con_il_file(self):
        f = fascicolo_byte()
        c = self.U.credenziale_di("fascicolo", f, SEME, "urn:uuid:f", DAL)
        self.assertEqual(c["credentialSubject"]["impronta"], hashlib.sha256(f).hexdigest())
        import test_fascicolo as T
        altro = T.nuovo("2026-12-20", prove=())
        self.assertIn("non è quello della credenziale", self.U.verifica(c, documento_fascicolo=altro)["errors"][0])

    def test_ingressi_sbagliati(self):
        for tipo, doc in (("ricevuta", dict(ricevuta(), esito="forse")), ("ricevuta", "x"), ("conservazione", []),
                          ("fascicolo", b"{}"), ("fascicolo", {}), ("altro", ricevuta())):
            with self.assertRaises(self.U.UscitaNonValida, msg=(tipo, str(doc)[:30])):
                self.U.credenziale_di(tipo, doc, SEME, "urn:uuid:1", DAL)
        with self.assertRaises(C.CredenzialeNonValida):
            self.U.credenziale_di("ricevuta", ricevuta(), SEME, "non un url", DAL)

    def test_generativo_sul_soggetto(self):
        c = self.U.credenziale_di("conservazione", scheda(), SEME, "urn:uuid:c", DAL)
        strani = [None, True, 0, "", "x", [], {}, ["a"], {"a": 1}, "0" * 64]
        n = 0

        def percorsi(o, via=()):
            yield via
            if isinstance(o, dict):
                for k in o:
                    yield from percorsi(o[k], via + (k,))
        for via in list(percorsi(c["credentialSubject"]))[1:]:
            for v in strani:
                d = copy.deepcopy(c)
                t = d["credentialSubject"]
                for k in via[:-1]:
                    t = t[k]
                if t[via[-1]] == v:
                    continue
                t[via[-1]] = v
                n += 1
                try:
                    r = self.U.verifica(rifirma(d))
                except (F.ProvaNonValida, C.CredenzialeNonValida, J.JsonLdNonValido):
                    continue                                              # rifiuto già in firma: va bene
                except Exception as e:
                    self.fail(f"{via}={v!r}: {type(e).__name__}: {e}")
                self.assertFalse(r["verified"], (via, v))
        self.assertGreater(n, 100)
        self.assertTrue(self.U.verifica(c)["verified"])                        # controllo positivo


@serve
class Comando(unittest.TestCase):
    def setUp(self):
        from originwitness.vc.__main__ import esegui
        self.esegui = esegui
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        for n in os.listdir(self.d):
            os.remove(os.path.join(self.d, n))
        os.rmdir(self.d)

    def _x(self, *argv):
        import contextlib
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = self.esegui(list(argv), out=out, err=err)
        return rc, out.getvalue(), err.getvalue()

    def p(self, n):
        return os.path.join(self.d, n)

    def test_fascicolo_vuoto_non_e_assente(self):
        with open(self.p("c.json"), "w") as fh:
            fh.write("{}")
        self.assertEqual(self._x("verifica", "--file", self.p("c.json"))[0], 1)
        self.assertEqual(self._x("verifica", "--file", self.p("c.json"), "--fascicolo", "")[0], 2)

    def test_percorso_completo(self):
        rc, out, _ = self._x("chiave", "--uscita", self.p("seme.bin"))
        self.assertEqual(rc, 0)
        if os.name != "nt":
            self.assertEqual(os.stat(self.p("seme.bin")).st_mode & 0o777, 0o600)
        self.assertEqual(self._x("chiave", "--uscita", self.p("seme.bin"))[0], 2)   # mai sopra un file
        from originwitness.legalita import white_list as W
        r = ricevuta()
        with open(self.p("el.json"), "w") as fh:
            json.dump({"ricevuta": r, "impronta": W.impronta(r), "marche": [], "nota": "x"}, fh)
        url = "https://esempio.invalid/status/revocation"
        self.assertEqual(self._x("lista", "nuova", "--id", url, "--scopo", "revocation", "--solo-classica", "--seme", self.p("seme.bin"),
                                 "--dal", DAL, "--uscita", self.p("l1.json"))[0], 0)
        if os.name != "nt":                      # nasceva leggibile da tutti (0644 con la umask comune)
            self.assertEqual(os.stat(self.p("l1.json")).st_mode & 0o777, 0o600)
        rc, out, _ = self._x("emetti", "--tipo", "ricevuta", "--file", self.p("el.json"), "--solo-classica", "--seme", self.p("seme.bin"),
                             "--id", "urn:uuid:wl", "--dal", DAL, "--suite", "rdfc", "--stato", "revocation", url, "7")
        self.assertEqual(rc, 0)
        with open(self.p("vc.json"), "w") as fh:
            fh.write(out)
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l1.json"))
        self.assertEqual((rc, json.loads(out)["verified"]), (0, True))
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"))                    # senza lista: niente rete
        self.assertEqual((rc, json.loads(out)["errors"][0][:22]), (1, "STATUS_RETRIEVAL_ERROR"))
        self.assertEqual(self._x("lista", "imposta", "--file", self.p("l1.json"), "--indice", "7", "--valore", "1",
                                 "--solo-classica", "--seme", self.p("seme.bin"), "--dal", DAL, "--uscita", self.p("l2.json"))[0], 0)
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l2.json"))
        self.assertEqual((rc, json.loads(out)["errors"]), (1, ["credenziale con stato revocation"]))
        # --valore 0 toglie la revoca; --indice è di sole cifre ASCII (int() prenderebbe anche «+7», « 7», «٧»)
        self.assertEqual(self._x("lista", "imposta", "--file", self.p("l2.json"), "--indice", "7", "--valore", "0",
                                 "--solo-classica", "--seme", self.p("seme.bin"), "--dal", DAL, "--uscita", self.p("l4.json"))[0], 0)
        self.assertEqual(self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l4.json"))[0], 0)
        for i in ("+7", " 7", "\u0667", "", "7_0"):
            self.assertEqual(self._x("lista", "imposta", "--file", self.p("l1.json"), "--indice=" + i, "--valore", "1", "--solo-classica", "--seme",
                                     self.p("seme.bin"), "--dal", DAL, "--uscita", self.p("l5.json"))[0], 2, i)
        with open(self.p("altro.bin"), "wb") as fh:
            fh.write(bytes(32))
        os.chmod(self.p("altro.bin"), 0o600)                # un seme leggibile da altri è rifiutato per un altro motivo
        rc, _, err = self._x("lista", "imposta", "--file", self.p("l1.json"), "--indice", "7", "--valore", "1",
                             "--solo-classica", "--seme", self.p("altro.bin"), "--dal", DAL, "--uscita", self.p("l3.json"))
        self.assertEqual((rc, "non è la chiave di chi ha emesso" in err), (2, True), err)
        # una lista che dichiara il nostro issuer ma è firmata da un'altra chiave (file sostituito): prima veniva riletta,
        # cambiata e firmata da noi (rc 0), e la revoca dell'indice 7 non c'era più
        from originwitness.vc import firma, stato
        with open(self.p("l2.json"), encoding="utf-8") as fh:
            vera = json.load(fh)
        falsa = firma.firma(stato.credenziale_lista(vera["id"], vera["issuer"], "revocation", bytearray(stato.MIN_BIT // 8), DAL),
                            bytes(32))
        with open(self.p("falsa.json"), "w", encoding="utf-8") as fh:
            json.dump(falsa, fh)
        rc, _, err = self._x("lista", "imposta", "--file", self.p("falsa.json"), "--indice", "9", "--valore", "1",
                             "--solo-classica", "--seme", self.p("seme.bin"), "--dal", DAL, "--uscita", self.p("l6.json"))
        self.assertEqual((rc, "nessuna prova è fatta con la chiave dell'emittente" in err, os.path.exists(self.p("l6.json"))),
                         (2, True, False), err)

    def test_argomenti_sbagliati(self):
        with open(self.p("seme.bin"), "wb") as fh:
            fh.write(SEME)
        os.chmod(self.p("seme.bin"), 0o600)
        with open(self.p("x.json"), "w") as fh:
            fh.write("[]")
        with open(self.p("sc.json"), "w") as fh:
            json.dump(scheda(), fh)
        rc, out, _ = self._x("emetti", "--tipo", "conservazione", "--file", self.p("sc.json"), "--solo-classica", "--seme",
                             self.p("seme.bin"), "--id", "urn:uuid:1", "--dal", DAL, "--stato", "revocation",
                             "https://e.invalid/l", "7")
        self.assertEqual(rc, 0)                                                          # controllo positivo
        with open(self.p("vc.json"), "w") as fh:
            fh.write(out)
        for argv in (["emetti"], ["altro"], ["emetti", "--tipo", "ricevuta", "--file", self.p("x.json"), "--solo-classica", "--seme",
                                             self.p("seme.bin"), "--id", "urn:uuid:1", "--dal", DAL],
                     ["emetti", "--tipo", "ricevuta", "--file", self.p("x.json"), "--solo-classica", "--seme", self.p("x.json"), "--id",
                      "urn:uuid:1", "--dal", DAL],
                     ["emetti", "--tipo", "ricevuta", "--file", self.p("manca.json"), "--solo-classica", "--seme", self.p("seme.bin"),
                      "--id", "urn:uuid:1", "--dal", DAL],
                     ["emetti", "--tipo", "ricevuta", "--file", self.p("x.json"), "--solo-classica", "--seme", self.p("seme.bin"), "--id",
                      "urn:uuid:1", "--dal", DAL, "--stato", "revocation", "https://e.invalid/l", "-1"],
                     ["emetti", "--tipo", "conservazione", "--file", self.p("sc.json"), "--solo-classica", "--seme", self.p("seme.bin"),
                      "--id", "urn:uuid:1", "--dal", DAL, "--stato", "revocation", "https://e.invalid/l", "+7"],
                     ["verifica", "--file", self.p("vc.json"), "--lista", self.p("x.json")]):
            self.assertEqual(self._x(*argv)[0], 2, argv)


@serve
class FascicoloVecchio(unittest.TestCase):
    def test_credenziale_di_un_fascicolo_0_2_ha_il_motivo_anche_senza_il_file(self):
        from originwitness.vc import uscite as U
        c = U.credenziale_di("fascicolo", fascicolo_byte(), SEME, "urn:uuid:f", DAL)
        nuda = {k: v for k, v in c.items() if k != "proof"}
        nuda["credentialSubject"] = dict(nuda["credentialSubject"], formato="originwitness-fascicolo/0.2")
        r = U.verifica(F.firma(nuda, SEME))
        self.assertEqual((r["verified"], [e for e in r["errors"] if "con la versione 0.2.0" in e] != []), (False, True), r["errors"])
        nuda["credentialSubject"]["formato"] = "altro/0.2"
        r = U.verifica(F.firma(nuda, SEME))
        self.assertEqual((r["verified"], [e for e in r["errors"] if "non ha la forma" in e] != []), (False, True), r["errors"])


@serve
class ChiFirma(unittest.TestCase):
    def test_credenziale_a_nome_di_un_altro(self):
        from originwitness.vc import uscite as U
        c = U.credenziale_di("ricevuta", ricevuta(), SEME, "urn:uuid:1", DAL)
        self.assertTrue(U.verifica(c)["verified"])
        falsa = F.firma({k: v for k, v in c.items() if k != "proof"}, bytes(range(1, 33)))   # issuer resta quello di SEME
        r = U.verifica(falsa)
        self.assertEqual((r["verified"], "issuer" in r["errors"][0]), (False, True), r)

    def test_file_json_chiuso(self):
        from originwitness.vc import uscite as U
        from originwitness.vc.__main__ import esegui
        c = json.dumps(U.credenziale_di("ricevuta", ricevuta(), SEME, "urn:uuid:1", DAL))
        d = tempfile.mkdtemp()
        try:
            casi = {"buona": (c, 0), "chiave ripetuta": (c[:-1] + ', "issuer": "did:key:z6Mk"}', 2),
                    "NaN": (c[:-1] + ', "x": NaN}', 2), "profonda": ("[" * 100 + "]" * 100, 2),
                    "molto profonda": ("[" * 200000 + "]" * 200000, 2)}
            for nome, (testo, atteso) in casi.items():
                f = os.path.join(d, "vc.json")
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(testo)
                out, err = io.StringIO(), io.StringIO()
                self.assertEqual(esegui(["verifica", "--file", f], out, err), atteso, (nome, err.getvalue()[:200]))
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)



@serve
class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026 (sabotaggio): ognuno di questi casi dava «verified: true» prima della correzione."""
    URL = "https://example.org/stato/1"
    ADESSO = __import__("datetime").datetime(2026, 12, 2, 12, tzinfo=__import__("datetime").timezone.utc)

    def setUp(self):
        from originwitness.vc import uscite
        self.U = uscite
        bits = bytearray(S.MIN_BIT // 8)
        self.vecchia = F.firma(S.credenziale_lista(self.URL, F.did_key(SEME), "revocation", bits, "2026-12-01T00:00:00Z"), SEME)
        S.scrivi_bit(bits, 7, 1, 1)
        self.nuova = F.firma(S.credenziale_lista(self.URL, F.did_key(SEME), "revocation", bits, "2026-12-02T00:00:00Z"), SEME)

    def revocata(self, suite):
        return self.U.credenziale_di("ricevuta", ricevuta(), SEME, "urn:uuid:2", DAL,
                                     [S.voce("revocation", 7, self.URL, self.URL + "#7")], cryptosuite=suite)

    def test_stesso_grafo_altro_json(self):
        # con eddsa-rdfc-2022 la firma copre il grafo: lo stato riscritto sotto il suo IRI, in @included o con
        # @reverse ha la stessa firma, e il JSON non mostra più credentialStatus (la revoca spariva)
        iri = "https://www.w3.org/2018/credentials#credentialStatus"
        for suite in ("eddsa-rdfc-2022", "eddsa-jcs-2022"):
            c = self.revocata(suite)
            carica = lambda u: self.nuova  # noqa: E731
            self.assertEqual(self.U.verifica(c, carica, adesso=self.ADESSO)["errors"], ["credenziale con stato revocation"])
            a = copy.deepcopy(c)
            a[iri] = a.pop("credentialStatus")
            b = copy.deepcopy(c)
            b["@included"] = [{"id": "urn:uuid:2", iri: b.pop("credentialStatus")}]
            d = copy.deepcopy(c)
            d["@included"] = [dict(d.pop("credentialStatus")[0], **{"@reverse": {iri: {"id": "urn:uuid:2"}}})]
            e = copy.deepcopy(c)
            e["credentialStatus"] = []                      # elenco vuoto nel JSON, lo stato vero sotto l'IRI
            e[iri] = c["credentialStatus"]
            for nome, x in (("iri", a), ("included", b), ("reverse", d), ("vuoto", e)):
                r = self.U.verifica(x, carica, adesso=self.ADESSO)
                self.assertFalse(r["verified"], (suite, nome, r))
        # la scadenza nascosta allo stesso modo (verifica generica)
        g = {"@context": [C.CONTESTO], "id": "urn:uuid:5", "type": ["VerifiableCredential"], "issuer": F.did_key(SEME),
             "validFrom": "2026-01-01T00:00:00Z", "validUntil": "2026-06-01T00:00:00Z", "credentialSubject": {"id": "urn:uuid:s"}}
        g = F.firma(g, SEME, cryptosuite="eddsa-rdfc-2022")
        self.assertEqual(C.verifica(g, adesso=self.ADESSO)["errors"], ["scaduta (validUntil)"])
        h = copy.deepcopy(g)
        h["https://www.w3.org/2018/credentials#validUntil"] = {"@value": h.pop("validUntil"),
                                                               "@type": "http://www.w3.org/2001/XMLSchema#dateTime"}
        r = C.verifica(h, adesso=self.ADESSO)
        self.assertEqual((r["verified"], "validUntil" in r["errors"][0]), (False, True), r)
        i = {k: v for k, v in g.items() if k != "validUntil"}   # un altro nodo con lo stesso id della credenziale
        i["credentialSubject"] = {"id": "urn:uuid:5", "name": "x"}
        self.assertIn("stesso id", C.verifica(rifirma(i), adesso=self.ADESSO)["errors"][0])
        for dentro in ({"@included": [{"id": "urn:uuid:x", "name": "y"}]}, {"@graph": [{"id": "urn:uuid:x", "name": "y"}]},
                       {"@reverse": {"https://schema.org/name": {"id": "urn:uuid:x"}}}):
            k = {x: v for x, v in g.items() if x not in ("proof", "validUntil")}      # anche non nella radice
            k["credentialSubject"] = dict({"id": "urn:uuid:s"}, **dentro)
            with self.assertRaisesRegex(C.CredenzialeNonValida, "non ammesso", msg=dentro):
                C.controlla(k, periodo=False)
        with self.assertRaisesRegex(J.JsonLdNonValido, "un solo nodo"):
            J.fedele({"@context": [C.CONTESTO]})                                    # niente da dire: nessun nodo
        for chiave in ("@graph", "@included", "@reverse", "@nest", "@type", "@id"):
            j = dict({k: v for k, v in g.items() if k != "proof"}, **{chiave: []})
            with self.assertRaises(C.CredenzialeNonValida, msg=chiave):
                C.controlla(j, periodo=False)

    def test_emittente_nell_esito_e_di_fiducia(self):
        c = self.U.credenziale_di("ricevuta", ricevuta(), SEME, "urn:uuid:1", DAL)
        falso = self.U.credenziale_di("ricevuta", ricevuta(), bytes(range(1, 33)), "urn:uuid:1", DAL)
        mio, suo = F.did_key(SEME), F.did_key(bytes(range(1, 33)))
        self.assertEqual(self.U.verifica(c)["emittente"], mio)
        r = self.U.verifica(falso)                          # una did:key la crea chiunque: valida, ma si vede di chi
        self.assertEqual((r["verified"], r["emittente"]), (True, suo))
        self.assertTrue(self.U.verifica(c, emittenti=[mio])["verified"])
        r = self.U.verifica(falso, emittenti=[mio])
        self.assertEqual((r["verified"], r["emittente"]), (False, suo))
        self.assertIn("si fida", r["errors"][0])
        for cattivi in ([], [""], ["did:web:example.org"], [None], [mio, 3]):
            with self.assertRaises(self.U.UscitaNonValida, msg=cattivi):
                self.U.verifica(c, emittenti=cattivi)
        self.assertIsNone(self.U.verifica(dict(c, id="non url"))["emittente"])          # non verificata: nessuno

    def test_lista_di_stato_vecchia(self):
        c = self.revocata("eddsa-jcs-2022")
        r = self.U.verifica(c, lambda u: self.vecchia, adesso=self.ADESSO)   # la lista di prima della revoca: stessa firma
        self.assertEqual((r["verified"], r["status"][0]["lista_valida_dal"]), (True, "2026-12-01T00:00:00Z"))
        r = self.U.verifica(c, lambda u: self.vecchia, adesso=self.ADESSO, lista_non_prima="2026-12-02T00:00:00Z")
        self.assertEqual((r["verified"], "più vecchia" in r["errors"][0]), (False, True), r)
        r = self.U.verifica(c, lambda u: self.nuova, adesso=self.ADESSO, lista_non_prima="2026-12-02T00:00:00Z")
        self.assertEqual(r["errors"], ["credenziale con stato revocation"])               # al limite: vale
        r = self.U.verifica(c, lambda u: self.nuova, adesso=self.ADESSO, lista_non_prima="2026-12-02T00:00:01Z")
        self.assertIn("più vecchia", r["errors"][0])
        senza = {k: v for k, v in self.nuova.items() if k not in ("proof", "validFrom")}  # lista senza validFrom
        r = self.U.verifica(c, lambda u: F.firma(senza, SEME), adesso=self.ADESSO, lista_non_prima="2026-01-01T00:00:00Z")
        self.assertIn("più vecchia", r["errors"][0])
        r = self.U.verifica(c, lambda u: self.nuova, adesso=self.ADESSO, lista_non_prima="ieri")
        self.assertFalse(r["verified"])

    def test_fascicolo_senza_il_file(self):
        doc = fascicolo_byte()
        c = self.U.credenziale_di("fascicolo", doc, SEME, "urn:uuid:f", DAL)
        self.assertEqual(self.U.verifica(c, documento_fascicolo=doc)["fascicolo"], "confrontato")
        r = self.U.verifica(c)
        self.assertEqual((r["verified"], r["fascicolo"]), (True, "non_confrontato"))
        self.assertNotIn("fascicolo", self.U.verifica(self.U.credenziale_di("ricevuta", ricevuta(), SEME, "urn:uuid:1", DAL)))
        s = c["credentialSubject"]
        cattivi = [{"type": "SupplierDossier", "perTipo": {"white_list": "positivo"}}, dict(s, inventato=1),
                   dict(s, perTipo=dict(s["perTipo"], white_list="ottimo")), dict(s, perTipo=dict(s["perTipo"], white_list=["mancante"])), dict(s, perTipo=dict(s["perTipo"], white_list="positivo")), dict(s, perTipo={"white_list": "positivo"}),
                   dict(s, impresa={"schema": "PIVA_IT", "valore": "00000000001"}), dict(s, impronta="x"),
                   dict(s, validoAl="domani"), dict(s, formato="altro/0.1"), dict(s, impresa="chiunque"),
                   dict(s, documento=dict(s["documento"], registrato_entro="2026-99-99T99:99:99Z")),
                   dict(s, documento=dict(s["documento"], registro=dict(s["documento"]["registro"], eventi=0))),
                   dict(s, documento=dict(s["documento"], registro=dict(s["documento"]["registro"], eventi=True))),
                   dict(s, documento={"registrato_entro": s["documento"]["registrato_entro"]}),
                   dict(s, documento=dict(s["documento"], registro=dict(s["documento"]["registro"], sha256=5))),
                   dict(s, documento=dict(s["documento"], registro=dict(s["documento"]["registro"], ultimo_hash=None)))]
        for x in cattivi:
            r = self.U.verifica(rifirma(dict(c, credentialSubject=x)))
            self.assertFalse(r["verified"], x)
        r = self.U.verifica(rifirma(dict(c, credentialSubject=dict(s, impronta="x"))))
        self.assertIn("forma", r["errors"][0])
        uno = dict(s, documento=dict(s["documento"], registro=dict(s["documento"]["registro"], eventi=1)))
        self.assertTrue(self.U.verifica(rifirma(dict(c, credentialSubject=uno)))["verified"])   # un solo evento: ammesso

    def test_equivalenza_scade_con_il_giorno_italiano(self):
        from datetime import datetime, timezone
        from originwitness.legalita import equivalenza as E, white_list as W
        r = W.ricevuta("https://prefettura.interno.gov.it/x.pdf", b"x", "2026-12-01T10:00:00Z", {}, None, "iscritti",
                       "12345678903", SEME, True, "operatore", "2026-12-01T10:00:00Z")
        c = self.U.credenziale_di("equivalenza", E.scheda(r, "2027-06-30"), SEME, "urn:uuid:e", DAL)
        self.assertEqual(c["validUntil"], "2027-06-30T21:59:59Z")                 # ora legale: UTC+2
        self.assertTrue(self.U.verifica(c, adesso=datetime(2027, 6, 30, 21, 59, 59, tzinfo=timezone.utc))["verified"])
        # le 22:30 UTC del 30 giugno sono le 00:30 del 1° luglio in Italia: l'iscrizione è scaduta
        self.assertFalse(self.U.verifica(c, adesso=datetime(2027, 6, 30, 22, 30, tzinfo=timezone.utc))["verified"])
        self.assertFalse(self.U.verifica(rifirma(dict(c, validUntil="2027-06-30T23:59:59Z")),
                                         adesso=datetime(2027, 6, 1, tzinfo=timezone.utc))["verified"])
        casi = {"2026-03-28": "22", "2026-03-29": "21", "2026-10-24": "21", "2026-10-25": "22", "2027-11-30": "22",
                "2028-02-29": "22", "2027-03-28": "21", "2027-10-31": "22", "2027-10-30": "21"}
        for giorno, ora in casi.items():                    # rifatti con zoneinfo Europe/Rome il 2/12/2026
            self.assertEqual(E.fine_giorno_utc(giorno), f"{giorno}T{ora}:59:59Z")
        for cattivo in ("2027-02-30", "ieri", None, 20270630):
            with self.assertRaises(E.EquivalenzaNonValida, msg=cattivo):
                E.fine_giorno_utc(cattivo)


@serve
class ComandoSabotaggio(Comando):
    def test_percorso_completo(self):
        pass                                                # i test di Comando non si ripetono qui

    def test_argomenti_sbagliati(self):
        pass

    def test_emittente_lista_e_seme(self):
        self.assertEqual(self._x("chiave", "--uscita", self.p("seme.bin"))[0], 0)
        with open(self.p("seme.bin"), "rb") as fh:
            seme = fh.read()
        with open(self.p("r.json"), "w") as fh:
            json.dump(ricevuta(), fh)
        url = "https://example.org/stato/9"
        base = ["--solo-classica", "--seme", self.p("seme.bin"), "--dal", DAL]
        self.assertEqual(self._x("lista", "nuova", "--id", url, "--scopo", "revocation", *base, "--uscita", self.p("l1.json"))[0], 0)
        self.assertEqual(self._x("lista", "imposta", "--file", self.p("l1.json"), "--indice", "5", "--valore", "1",
                                 "--solo-classica", "--seme", self.p("seme.bin"), "--dal", "2026-12-02T10:00:00Z", "--uscita", self.p("l2.json"))[0], 0)
        rc, out, _ = self._x("emetti", "--tipo", "ricevuta", "--file", self.p("r.json"), "--id", "urn:uuid:7", *base,
                             "--stato", "revocation", url, "5")
        self.assertEqual(rc, 0)
        with open(self.p("vc.json"), "w") as fh:
            fh.write(out)
        mio = F.did_key(seme)
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l1.json"))
        self.assertEqual((rc, json.loads(out)["emittente"]), (0, mio))                 # la lista vecchia passa, e si vede
        self.assertEqual(json.loads(out)["status"][0]["lista_valida_dal"], DAL)
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l1.json"),
                             "--lista-non-prima", "2026-12-02T00:00:00Z")
        self.assertEqual((rc, json.loads(out)["verified"]), (1, False))
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l2.json"), "--emittente", mio)
        self.assertEqual((rc, json.loads(out)["errors"]), (1, ["credenziale con stato revocation"]))
        altro = F.did_key(bytes(32))
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l1.json"), "--emittente", altro)
        self.assertEqual((rc, json.loads(out)["verified"]), (1, False))
        rc, out, _ = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l1.json"), "--emittente", altro,
                             "--emittente", mio)
        self.assertEqual(rc, 0)
        for extra in (["--emittente", "chiunque"], ["--lista-non-prima", "ieri"], ["--lista", self.p("l2.json")]):
            rc, out, err = self._x("verifica", "--file", self.p("vc.json"), "--lista", self.p("l1.json"), *extra)
            self.assertEqual((rc, out), (2, ""), (extra, err))                           # due liste con lo stesso id: 2
        if os.name != "nt":                                 # un seme che altri possono leggere non si usa
            os.chmod(self.p("seme.bin"), 0o644)
            rc, out, err = self._x("emetti", "--tipo", "ricevuta", "--file", self.p("r.json"), "--id", "urn:uuid:8", *base)
            self.assertEqual((rc, out, "permissions 644" in err), (2, "", True))
            os.chmod(self.p("seme.bin"), 0o600)
            self.assertEqual(self._x("emetti", "--tipo", "ricevuta", "--file", self.p("r.json"), "--id", "urn:uuid:8", *base)[0], 0)


class Lettura(unittest.TestCase):
    def test_tetto(self):
        from originwitness.base import cli
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "cinque")
            with open(f, "wb", opener=lambda p, x: os.open(p, x, 0o600)) as fh:
                fh.write(b"abcde")
            for leggi in (cli.leggi, cli.leggi_privato):
                self.assertEqual(leggi("--x", f, 5), b"abcde")         # proprio al tetto: si legge
                with self.assertRaisesRegex(cli.ArgomentoNonValido, "--x: over 4 bytes"):
                    leggi("--x", f, 4)


class Indirizzi(unittest.TestCase):
    def test_docs_risponde_agli_indirizzi_del_contesto(self):
        """docs/ è ciò che GitHub Pages serve: il contesto e il vocabolario stanno al percorso scritto nelle credenziali."""
        import re
        from originwitness.vc import uscite as U
        radice = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        base, percorso = U.CONTESTO.split("/contesti/")
        with open(os.path.join(radice, "docs", "contesti", percorso), "rb") as fh:
            servito = fh.read()
        with open(os.path.join(J.QUI, J.CONTESTI[U.CONTESTO][0]), "rb") as fh:
            self.assertEqual(servito, fh.read())
        termini = {v if isinstance(v, str) else v["@id"] for k, v in json.loads(servito)["@context"].items() if k[0] != "@"}
        with open(os.path.join(radice, "docs", "vocab", "index.html"), encoding="utf-8") as fh:
            voci = re.findall('<dt id="([A-Za-z]+)">', fh.read())
        self.assertEqual(sorted(f"{base}/vocab#{v}" for v in voci), sorted(termini))
        self.assertEqual(os.path.basename(base), "originwitness")


if __name__ == "__main__":
    unittest.main()
