"""Test di originwitness/legalita/ocds.py (originwitness/legalita/OCDS.md). File OCDS sintetici con la forma misurata sui dati ANAC."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, gzip, io, json, os, sys, tempfile, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from aiuti import privato  # noqa: E402
from originwitness.legalita import ocds as O  # noqa: E402

K = bytes(range(32))
URL = "https://data.open-contracting.org/en/publication/117/download?name=2025.jsonl.gz"
LETTO = "2026-12-02T05:28:25Z"
IMPRESA, PERSONA = "12345678903", "RSSMRA80A01H501U"  # inventate, con la cifra di controllo giusta


def release(n, cig, fornitori=(IMPRESA,), data="2025-03-06T12:00:00Z", **cambi):
    r = {"id": f"ocds-hu01ve-{n}-x", "tag": ["compiled"], "date": data, "ocid": f"ocds-hu01ve-{n}",
         "initiationType": "tender", "buyer": {"id": "99999985007", "name": "COMUNE"},
         "tender": {"id": str(n), "lots": [{"id": cig, "value": {"amount": 51000, "currency": "EUR"}}]},
         "awards": [{"id": "a", "value": {"amount": 45900.5, "currency": "EUR"}, "status": "active",
                     "suppliers": [{"id": f, "name": "NOME"} for f in fornitori], "relatedLots": [cig]}]}
    r.update(cambi)
    return r


def file_(*rel, gz=True):
    dati = b"".join(json.dumps(r).encode() + b"\n" for r in rel)
    return gzip.compress(dati, mtime=0) if gz else dati


class Cerca(unittest.TestCase):
    def test_ricevuta(self):
        f = file_(release(1, "AAAAAAAAA1"), release(2, "A00000001B", (IMPRESA, PERSONA)))
        for corpo in (f, gzip.decompress(f)):                   # .jsonl.gz e .jsonl
            r = O.cerca(corpo, "A00000001B", URL, LETTO, K)
            self.assertEqual((r["ocid"], r["ente_appaltante"], r["importo_lotto"], r["fonte"]["release"]),
                             ("ocds-hu01ve-2", "99999985007", "51000.00", 2))
            self.assertEqual(r["aggiudicazioni"][0]["importo"], "45900.50")
            self.assertTrue(O.aggiudicataria(r, IMPRESA, K) and O.aggiudicataria(r, PERSONA, K))
            self.assertFalse(O.aggiudicataria(r, "00123456782", K))
            self.assertFalse(O.aggiudicataria(r, IMPRESA, bytes(32)))          # altra chiave
            testo = json.dumps(r)
            self.assertNotIn(PERSONA, testo)                                  # mai la persona in chiaro
            self.assertNotIn(IMPRESA, testo)
            self.assertNotIn("NOME", testo)
            self.assertEqual(r["controlli_ocds"], [])

    def test_controlli_ocds(self):
        r = O.cerca(file_(release(3, "A00000001B", data="2025-03-06 17:30:57.020T12:00:00Z")), "A00000001B", URL,
                    LETTO, K)
        self.assertEqual(r["controlli_ocds"], ["date: non è un date-time RFC 3339"])
        rel = release(4, "A00000001B")
        del rel["initiationType"]
        self.assertIn("initiationType: assente (obbligatorio)", O.controlli_ocds(rel))
        self.assertIn("ocid: senza il prefisso ocds-hu01ve-", O.controlli_ocds(dict(rel, ocid="ocds-abcdef-1")))
        nan = release(7, "A00000001B")
        nan["tender"]["lots"][0]["value"] = {"amount": float("nan"), "currency": "EUR"}
        nan["awards"][0]["value"] = {"amount": 10, "currency": "USD"}
        r = O.cerca(file_(nan), "A00000001B", URL, LETTO, K)
        self.assertEqual((r["importo_lotto"], r["aggiudicazioni"][0]["importo"]), (None, None))
        self.assertEqual(len([p for p in r["controlli_ocds"] if "importo" in p]), 2)     # corrotto non è assente
        p = []
        self.assertEqual([O._importo({"amount": x, "currency": "EUR"}, "v", p) for x in (1, 2.5, 1.005, 1e300)],
                         ["1.00", "2.50", None, None])                          # 1,005 non diventa 1,00
        self.assertEqual(len(p), 2)
        senza = release(8, "A00000001B")
        del senza["tender"]["lots"][0]["value"]
        self.assertEqual(O.cerca(file_(senza), "A00000001B", URL, LETTO, K)["controlli_ocds"], [])

    def test_rifiuti(self):
        f = file_(release(1, "A00000001B"))
        casi = [((f, "A00000001C"), "non presente"), ((f, "A00000"), "10 caratteri"), ((f, "a00000001b"), "10 caratteri"),
                ((file_(release(1, "A00000001B"), release(2, "A00000001B")), "A00000001B"), "non univoca"),
                ((b"\x1f\x8b rotto", "A00000001B"), "non leggibile"),
                # intestazione gzip buona e flusso deflate rotto: zlib.error, che prima usciva come eccezione non prevista
                ((f[:10] + bytes(60) + f[70:], "A00000001B"), "non leggibile"),
                ((b'{"tender": A00000001B\n', "A00000001B"), "non è JSON")]
        for (corpo, cig), motivo in casi:
            with self.assertRaisesRegex(O.OcdsNonValido, motivo, msg=motivo):
                O.cerca(corpo, cig, URL, LETTO, K)
        for url, letto, chiave in (("http://x", LETTO, K), (URL, "ieri", K), (URL, LETTO, b"corta")):
            with self.assertRaises(O.OcdsNonValido):
                O.cerca(f, "A00000001B", url, letto, chiave)
        with self.assertRaisesRegex(O.OcdsNonValido, "chiave"):             # la chiave prima di leggere il file
            O.cerca(f, "A00000001C", URL, LETTO, b"corta")
        persona = release(6, "A00000001B", buyer={"id": PERSONA, "name": "NOME"})
        r = O.cerca(file_(persona), "A00000001B", URL, LETTO, K)
        self.assertIsNone(r["ente_appaltante"])                                   # non un ente: fuori
        self.assertNotIn(PERSONA, json.dumps(r))
        altro_lotto = release(5, "A00000001B")
        altro_lotto["awards"][0]["relatedLots"] = ["BBBBBBBBB2"]          # aggiudicazione di un altro lotto
        self.assertEqual(O.cerca(file_(altro_lotto), "A00000001B", URL, LETTO, K)["aggiudicazioni"], [])

    def test_ogni_riga_e_letta(self):
        """29/12/2026: le righe senza il CIG nei byte non si leggevano: una riga tagliata o un CIG scritto con \\u
        davano «non presente», e una seconda release con lo stesso CIG passava per unica."""
        cig = "A00000001B"
        altra, mia = file_(release(1, "AAAAAAAAA1"), gz=False), file_(release(2, cig), gz=False)
        con_u = mia.replace(cig.encode(), b"\\u0041" + cig[1:].encode())
        self.assertEqual(O.cerca(altra + con_u, cig, URL, LETTO, K)["ocid"], "ocds-hu01ve-2")
        with self.assertRaisesRegex(O.OcdsNonValido, "non univoca"):
            O.cerca(mia + con_u, cig, URL, LETTO, K)
        self.assertEqual(O.cerca(altra + mia, cig, URL, LETTO, K)["fonte"]["release"], 2)             # controllo
        # malformata e col CIG scritto con \\u: la nomina lo stesso; senza lotti, il CIG in un altro campo non dice niente
        storta = file_(release(2, cig, tender={"lots": 7}, awards=[], id=cig), gz=False).replace(cig.encode(), b"\\u0041" + cig[1:].encode())
        with self.assertRaisesRegex(O.OcdsNonValido, "nomina il CIG, ma"):
            O.cerca(mia + storta, cig, URL, LETTO, K)
        self.assertEqual(O.cerca(file_(release(2, cig, tender={"id": cig})) + gzip.compress(mia), cig, URL, LETTO, K)["ocid"], "ocds-hu01ve-2")
        for k in range(1, len(altra) - 1):
            for corpo in (mia + altra[:k], altra[:k] + b"\n" + mia, altra[:k]):
                with self.assertRaisesRegex(O.OcdsNonValido, "non è JSON"):
                    O.cerca(corpo, cig, URL, LETTO, K)

    def test_forme_inattese_mai_in_silenzio(self):
        cig = "A00000001B"

        def leggi(**cambi):
            r = release(1, cig)
            r["awards"][0].update(cambi)
            return O.cerca(file_(r), cig, URL, LETTO, K)
        self.assertEqual((len(leggi()["aggiudicazioni"]), leggi()["controlli_ocds"]), (1, []))         # controllo
        self.assertEqual((len(leggi(relatedLots=None)["aggiudicazioni"]), leggi(relatedLots=[])["controlli_ocds"]), (1, []))
        for v in ("BBBBBBBBB2", cig, 7, {}, {"id": cig}, True, [7], [cig, None], [[cig]]):      # il testo di un altro lotto valeva
            r = leggi(relatedLots=v)
            self.assertEqual(r["aggiudicazioni"], [], v)
            self.assertIn("relatedLots non è un elenco", " ".join(r["controlli_ocds"]), v)
        self.assertEqual(leggi(suppliers=None)["controlli_ocds"], [])                                 # assenti: niente da dire
        self.assertEqual(leggi(suppliers=[{"id": "9" * 64}])["controlli_ocds"], [])
        self.assertEqual(len(O.cerca(file_(release(1, cig, awards=[None, None])), cig, URL, LETTO, K)["controlli_ocds"]), 1)   # detto una volta
        for v in ("x", 7, {}, [None], [{}], [{"id": 3}], [{"id": ""}], [{"id": IMPRESA}, {"name": "NOME"}], [{"id": "9" * 65}]):
            r = leggi(suppliers=v)
            self.assertIn("senza identificativo leggibile", " ".join(r["controlli_ocds"]), v)
            self.assertEqual(O.aggiudicataria(r, IMPRESA, K), v == [{"id": IMPRESA}, {"name": "NOME"}], v)
        for v in ("x", {}, 7, False, [None], ["x"], [[]]):
            r = O.cerca(file_(release(1, cig, awards=v)), cig, URL, LETTO, K)
            self.assertEqual((r["aggiudicazioni"], len(r["controlli_ocds"])), ([], 1), v)
        for lotti in ({"id": cig}, cig, [cig], [{"id": cig}, 7], [{"id": cig}, {"id": None}], [{"id": [cig]}]):
            for riga in (release(1, cig, tender={"lots": lotti}), [cig], release(1, cig, tender=[lotti])):
                with self.assertRaisesRegex(O.OcdsNonValido, "nomina il CIG, ma", msg=lotti):
                    O.cerca(file_(riga), cig, URL, LETTO, K)
        # un'altra gara malformata, che il CIG non lo nomina, non impedisce di leggere questa
        self.assertEqual(O.cerca(file_(release(2, "AAAAAAAAA1", tender={"lots": 7}, awards=[]), release(1, cig)), cig, URL, LETTO, K)
                         ["ocid"], "ocds-hu01ve-1")

    def test_dati_strani_non_fanno_cadere(self):
        strani = [None, True, 1, "x", [], {}, [1], {"a": 1}, -1.5]
        base = release(1, "A00000001B")
        n = 0
        for chiave in ("buyer", "tender", "awards", "ocid", "id", "date"):
            for v in strani:
                r = dict(base, **{chiave: v})
                try:
                    O.cerca(file_(r), "A00000001B", URL, LETTO, K)
                except O.OcdsNonValido:
                    pass
                except Exception as e:                                         # mai un'altra eccezione
                    self.fail(f"{chiave}={v!r}: {type(e).__name__}: {e}")
                n += 1
        for v in strani:
            r = copy.deepcopy(base)
            r["tender"]["lots"] = v
            try:
                O.cerca(file_(r), "A00000001B", URL, LETTO, K)
            except O.OcdsNonValido:
                pass
            except Exception as e:
                self.fail(f"tender.lots={v!r}: {type(e).__name__}: {e}")
            for k in ("value", "status", "suppliers", "relatedLots"):
                r = copy.deepcopy(base)
                r["awards"][0][k] = v
                try:
                    O.cerca(file_(r), "A00000001B", URL, LETTO, K)
                except O.OcdsNonValido:
                    pass
                except Exception as e:
                    self.fail(f"awards.{k}={v!r}: {type(e).__name__}: {e}")
        self.assertGreater(n, 50)

    def test_ricevuta_chiusa(self):
        r = O.cerca(file_(release(1, "A00000001B")), "A00000001B", URL, LETTO, K)
        for k in sorted(O.CHIAVI):
            for v in (None, 1, "x", [], {}):
                d = dict(r, **{k: v})
                if d == r or (k in ("ocid", "ente_appaltante", "release_id", "release_date", "importo_lotto") and v is None) \
                        or (k in ("release_id", "release_date") and v == "x") or (k in ("aggiudicazioni", "controlli_ocds") and v == []):
                    continue
                with self.assertRaises(O.OcdsNonValido, msg=(k, v)):
                    O.controlla(d)
        d = copy.deepcopy(r)
        d["aggiudicazioni"][0]["fornitori_hmac"] = ["f" * 64, "0" * 64]        # non ordinate
        with self.assertRaises(O.OcdsNonValido):
            O.controlla(d)
        self.assertIs(O.controlla(r), r)


class Credenziale(unittest.TestCase):
    def test_procurement_link(self):
        from originwitness.vc import firma, jsonld
        try:
            firma._ed25519()
            jsonld._pyld()
        except ValueError as e:
            self.skipTest(f"dipendenza facoltativa assente ({e})")
        from originwitness.vc import uscite
        r = O.cerca(file_(release(1, "A00000001B", (IMPRESA, PERSONA))), "A00000001B", URL, LETTO, K)
        c = uscite.credenziale_di("ocds", r, K, "urn:uuid:o", LETTO, cryptosuite="eddsa-rdfc-2022")
        self.assertTrue(uscite.verifica(c)["verified"])
        self.assertNotIn(PERSONA, json.dumps(c))


class Comando(unittest.TestCase):
    def test_riga_di_comando(self):
        d = tempfile.mkdtemp()
        try:
            f, k = os.path.join(d, "a.jsonl.gz"), os.path.join(d, "k.bin")
            with open(f, "wb") as fh:
                fh.write(file_(release(1, "A00000001B")))
            with open(k, "wb", opener=privato) as fh:
                fh.write(K)
            base = ["--file", f, "--url", URL, "--chiave-file", k, "--letto-il", LETTO]
            out = io.StringIO()
            self.assertEqual(O.esegui(base + ["--cig", "A00000001B", "--impresa", IMPRESA], out, io.StringIO()), 0)
            self.assertTrue(json.loads(out.getvalue())["aggiudicataria"])
            out = io.StringIO()
            self.assertEqual(O.esegui(base + ["--cig", "A00000001C"], out, io.StringIO()), 3)
            self.assertEqual(json.loads(out.getvalue())["stato"], "non_trovato")
            import contextlib
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(O.esegui(["--cig", "x"], io.StringIO(), io.StringIO()), 2)
            self.assertEqual(O.esegui(base + ["--cig", "corto"], io.StringIO(), io.StringIO()), 2)
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)


class Revisione(unittest.TestCase):
    def test_surrogato_isolato_e_impresa_non_valida(self):
        corpo = (json.dumps(release(1, "A00000001B", fornitori=("\ud800", IMPRESA))) + "\n").encode()
        r = O.cerca(corpo, "A00000001B", URL, LETTO, K)
        self.assertEqual((len(r["aggiudicazioni"][0]["fornitori_hmac"]), O.aggiudicataria(r, IMPRESA, K)), (2, True))
        d = tempfile.mkdtemp()
        try:
            f, k = os.path.join(d, "a.jsonl"), os.path.join(d, "k.bin")
            with open(f, "wb") as fh:
                fh.write(corpo)
            with open(k, "wb", opener=privato) as fh:
                fh.write(K)
            base = ["--file", f, "--url", URL, "--chiave-file", k, "--letto-il", LETTO, "--cig", "A00000001B"]
            for impresa, atteso in ((IMPRESA, 0), ("", 2), ("x" * 65, 2)):
                self.assertEqual(O.esegui(base + ["--impresa", impresa], io.StringIO(), io.StringIO()), atteso, impresa)
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)



class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026 (sabotaggio e privacy)."""
    CIG = "A00000001B"

    def cerca(self, r, cig=CIG):
        return O.cerca(file_(r), cig, URL, LETTO, K)

    def test_solo_aggiudicazioni_attive(self):
        for stato in ("cancelled", "unsuccessful", "pending", None):
            a = {"id": "a", "status": stato, "suppliers": [{"id": IMPRESA}], "relatedLots": [self.CIG]}
            if stato is None:
                del a["status"]
            self.assertFalse(O.aggiudicataria(self.cerca(release(1, self.CIG, awards=[a])), IMPRESA, K), stato)   # prima: True
        self.assertTrue(O.aggiudicataria(self.cerca(release(1, self.CIG)), IMPRESA, K))

    def test_gara_a_piu_lotti_senza_relatedlots(self):
        lotti = {"id": "1", "lots": [{"id": self.CIG}, {"id": "A000000022"}]}
        senza = [{"id": "a", "status": "active", "suppliers": [{"id": IMPRESA}]}]
        r = self.cerca(release(1, self.CIG, tender=lotti, awards=senza))
        self.assertEqual((r["aggiudicazioni"], O.aggiudicataria(r, IMPRESA, K)), ([], False))      # prima: attribuita, True
        self.assertEqual(len([p for p in r["controlli_ocds"] if "relatedLots" in p]), 1)
        con = [dict(senza[0], relatedLots=[self.CIG])]
        self.assertTrue(O.aggiudicataria(self.cerca(release(1, self.CIG, tender=lotti, awards=con)), IMPRESA, K))
        un_lotto = self.cerca(release(1, self.CIG, awards=senza))                                    # un solo lotto: è il suo
        self.assertEqual((O.aggiudicataria(un_lotto, IMPRESA, K), un_lotto["controlli_ocds"]), (True, []))

    def test_riga_chiusa(self):
        buona = json.dumps(release(1, self.CIG)).encode()
        doppia = buona[:-1] + b',"awards":[]}'                                   # json.loads terrebbe l'ultima: nessun vincitore
        fonda = b'{"tender":{"lots":[{"id":"' + self.CIG.encode() + b'"}]},"x":' + b"[" * 100000 + b"]" * 100000 + b"}"
        for nome, riga in (("chiave doppia", doppia), ("annidamento", fonda)):
            with self.assertRaisesRegex(O.OcdsNonValido, "riga 1", msg=nome):
                O.cerca(riga + b"\n", self.CIG, URL, LETTO, K)

    def test_argomento_sbagliato_non_e_non_trovato(self):
        d = tempfile.mkdtemp()
        try:
            f, k = os.path.join(d, "a.jsonl"), os.path.join(d, "k.bin")
            with open(f, "wb") as fh:
                fh.write(file_(release(1, self.CIG), gz=False))
            with open(k, "wb", opener=privato) as fh:
                fh.write(K)
            for extra in (["--url", "ftp://x/y", "--letto-il", LETTO], ["--url", URL, "--letto-il", "ieri"],
                          ["--url", URL, "--letto-il", "2026-02-30T10:00:00Z"]):
                out, err = io.StringIO(), io.StringIO()
                rc = O.esegui(["--file", f, "--chiave-file", k, "--cig", self.CIG] + extra, out, err)
                self.assertEqual((rc, out.getvalue()), (2, ""), extra)             # prima: 3 e «non_trovato»
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)

    def test_file_che_non_sta_in_memoria(self):
        from unittest import mock
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as d:
            k = os.path.join(d, "k")
            with open(k, "wb", opener=privato) as fh:
                fh.write(K)
            with mock.patch("builtins.open", side_effect=MemoryError()):
                rc = O.esegui(["--file", k, "--url", URL, "--cig", self.CIG, "--chiave-file", k], io.StringIO(), err)
        self.assertEqual((rc, err.getvalue()), (2, "errore: MemoryError\n"))        # prima: traceback

    def test_controllo_al_posto_della_chiave(self):
        r = self.cerca(release(1, self.CIG, fornitori=(IMPRESA, PERSONA)))
        c = O.controllo_fornitore(PERSONA, K)
        self.assertTrue(O.aggiudicataria(r, PERSONA, controllo=c))
        self.assertFalse(O.aggiudicataria(r, IMPRESA, controllo=c))                # il controllo di uno non apre l'altro
        self.assertEqual(O.impronta_fornitore(PERSONA, K), O.impronta_fornitore(PERSONA, controllo=c))
        import hashlib, hmac
        self.assertNotIn(hmac.new(K, O.CONTESTO_HMAC + PERSONA.encode(), hashlib.sha256).hexdigest(),
                         json.dumps(r))                                            # non più l'impronta a un livello
        for kw in ({}, {"chiave": K, "controllo": c}, {"controllo": "x"}, {"chiave": b"corta"}):
            with self.assertRaises(O.OcdsNonValido, msg=kw):
                O.impronta_fornitore(PERSONA, **kw)

    def test_valido_vuol_dire_con_impronta(self):
        r = self.cerca(release(1, self.CIG))
        for cambio in ({"fonte": dict(r["fonte"], release=2 ** 53)}, {"release_id": "a\ud800"},
                       {"controlli_ocds": ["\udfff"]}):
            with self.assertRaisesRegex(O.OcdsNonValido, "JCS", msg=cambio):
                O.controlla(dict(r, **cambio))                                     # prima: valida, e impronta() cadeva


if __name__ == "__main__":
    unittest.main()
