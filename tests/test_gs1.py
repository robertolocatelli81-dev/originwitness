"""Test di originwitness/bilancio/gs1.py e dei GLN/GTIN di originwitness/base/identificativi.py (originwitness/bilancio/GS1.md). Lo schema GS1 ufficiale non sta
nel repo: con ORIGINWITNESS_GS1_SCHEMA (scaricato da norme/scarica_file.py con lo sha256 accettato) si prova anche quello."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, json, os, random, sys, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.base import identificativi as I  # noqa: E402
from originwitness.bilancio import gs1 as G  # noqa: E402

SCHEMA_FILE = os.environ.get("ORIGINWITNESS_GS1_SCHEMA")
SCHEMA = json.load(open(SCHEMA_FILE, encoding="utf-8")) if SCHEMA_FILE else None
con_schema = unittest.skipUnless(SCHEMA, "ORIGINWITNESS_GS1_SCHEMA non impostato: schema GS1 ufficiale non scaricato")

GLN_A, GLN_B, GTIN = "9506000134352", "9506000134376", "09506000134352"      # inventati, cifra giusta (prefisso 950: esempi GS1)
DDS = {"riferimento": "26BE7XTVCZAQ2S", "verifica": "SFFCB4Y3", "prodotti": [{"gtin": GTIN, "lotto": "L-2026/7"}],
       "dal": "2026-12-01", "al": "2027-12-01"}


class Identificativi(unittest.TestCase):
    def test_cifra_di_controllo(self):
        for v in (GLN_A, GLN_B):
            self.assertTrue(I.gln_valido(v) and I.gtin_valido(v))
        self.assertTrue(I.gtin_valido(GTIN))
        for i in range(13):                                          # ogni cifra cambiata rompe la cifra di controllo
            for d in "0123456789":
                v = GLN_A[:i] + d + GLN_A[i + 1:]
                if v != GLN_A:
                    self.assertFalse(I.gln_valido(v), v)
        for v in (None, 13, "", "950600013435", "95060001343522", "950600013435a", "٩٥٠٦٠٠٠١٣٤٣٥٢"):
            self.assertFalse(I.gln_valido(v), v)
        self.assertIsNone(I.controlla("GLN", GLN_A))
        self.assertIn("non valido", I.controlla("GLN", "9506000134353"))


class Messaggio(unittest.TestCase):
    def test_costruito_e_riletto(self):
        m = G.messaggio(GLN_A, GLN_B, [DDS, dict(DDS, riferimento="26IT000000001X", fornitore=GLN_B)],
                        [{"tipo": "invoice", "id": "F-2026-1", "data": "2026-12-02"}])
        self.assertEqual((m["@context"], m["type"]), (G.CONTESTO, "RegulatoryNotification"))
        r = G.leggi(m)
        self.assertEqual((r["profilo"], r["mittente"], r["destinatario"], len(r["dds"])), ("gs1-eudr-p2", GLN_A, GLN_B, 2))
        self.assertEqual(r["dds"][0]["prodotti"], [{"gtin": GTIN, "lotto": "L-2026/7"}])
        self.assertEqual(r["dds"][1]["fornitore"], GLN_B)

    def test_contesti_con_versione(self):
        # P-3 (dicembre 2026) ha lo stesso contesto di P-2: si legge; una versione non ancora letta (p.4.0) no
        for v in ("p.0.0", "p.2.0", "p.3.0"):
            m = dict(G.messaggio(GLN_A, GLN_B, [DDS]), **{"@context": f"https://ref.gs1.org/standards/eudr/{v}/context.jsonld"})
            self.assertEqual(G.leggi(m)["profilo"], "gs1-eudr-p2", v)
        m = dict(G.messaggio(GLN_A, GLN_B, [DDS]), **{"@context": "https://ref.gs1.org/standards/eudr/p.4.0/context.jsonld"})
        with self.assertRaises(G.Gs1NonValido):
            G.leggi(m)

    def test_link_digitali(self):
        m = G.messaggio(GLN_A, GLN_B, [DDS])
        m["messageSender"] = f"https://id.gs1.org/417/{GLN_A}"
        m["regulatoryInformation"][0]["regulatoryIdentifier"][0]["applicableProducts"] = \
            f"https://id.gs1.org/01/{GTIN}/10/LOTTO1"
        r = G.leggi(m)
        self.assertEqual((r["mittente"], r["dds"][0]["prodotti"]), (GLN_A, [{"gtin": GTIN, "lotto": "LOTTO1"}]))

    def test_lotto_con_percento(self):
        """29/12/2026: «AB%2F1» in un Digital Link usciva come lotto «AB%2F1», che è un altro lotto."""
        from urllib.parse import quote
        for lotto in ("AB/1", "A%B", "A?B", 'A"B', "%2F", "/" * 20, "LOTTO1"):
            m = G.messaggio(GLN_A, GLN_B, [DDS])
            m["regulatoryInformation"][0]["regulatoryIdentifier"][0]["applicableProducts"] = \
                f"https://id.gs1.org/01/{GTIN}/10/{quote(lotto, safe='')}/21/{quote(lotto, safe='')}"
            self.assertEqual(G.leggi(m)["dds"][0]["prodotti"], [{"gtin": GTIN, "lotto": lotto, "seriale": lotto}])
        for scritto in ("%20A", "%C3%A8", "A%00", "%0A", "%FF", "A" * 21, "%41" * 20 + "B"):
            m["regulatoryInformation"][0]["regulatoryIdentifier"][0]["applicableProducts"] = f"https://id.gs1.org/01/{GTIN}/10/{scritto}"
            with self.assertRaises(G.Gs1NonValido, msg=scritto):
                G.leggi(m)

    def test_proprieta_non_lette_nominate(self):
        m = G.messaggio(GLN_A, GLN_B, [DDS])
        self.assertEqual(G.leggi(m)["avvisi"], [])
        info = m["regulatoryInformation"][0]
        for o, dove in ((m, "messaggio"), (info, "regulatoryInformation"), (info["regulatoryIdentifier"][0], "regulatoryIdentifier")):
            o["revocata"] = True
            avvisi = G.leggi(m)["avvisi"]
            del o["revocata"]
            self.assertEqual((len(avvisi), avvisi[0].startswith(dove + ":"), "revocata" in avvisi[0]), (1, True, True), avvisi)

    def test_rifiuti_piu_stretti_dello_schema(self):
        casi = [(lambda: G.messaggio("9506000134353", GLN_B, [DDS]), "cifra di controllo"),
                (lambda: G.messaggio(GLN_A, GLN_B, [dict(DDS, riferimento="A" * 15)]), "14"),
                (lambda: G.messaggio(GLN_A, GLN_B, [dict(DDS, verifica="ABCD")]), "da 5 a 35"),
                (lambda: G.messaggio(GLN_A, GLN_B, [dict(DDS, prodotti=[{"gtin": GLN_A}])]), "GTIN-14"),
                (lambda: G.messaggio(GLN_A, GLN_B, [dict(DDS, prodotti=[{"gtin": GTIN, "lotto": "x" * 21}])]), "20"),
                (lambda: G.messaggio(GLN_A, GLN_B, [dict(DDS, dal="2026-02-30")]), "data"),
                (lambda: G.messaggio(GLN_A, GLN_B, [dict(DDS, al="2026-11-30")]), "prima di dal"),
                (lambda: G.messaggio(GLN_A, GLN_B, [dict(DDS, ignota=1)]), "chiavi"),
                (lambda: G.messaggio(GLN_A, GLN_B, []), "almeno una"),
                (lambda: G.messaggio(GLN_A, GLN_B, [DDS], [{"tipo": "x"}]), "transazioni")]
        for f, motivo in casi:
            with self.assertRaisesRegex(G.Gs1NonValido, motivo, msg=motivo):
                f()

    def test_lettura_chiusa(self):
        m = G.messaggio(GLN_A, GLN_B, [DDS])
        m["regulatoryInformation"][0]["regulatoryIdentifier"] = []
        with self.assertRaisesRegex(G.Gs1NonValido, "almeno una"):
            G.leggi(m)
        m = G.messaggio(GLN_A, GLN_B, [DDS])
        m["messageSender"] = {"partyGLN": "9506000134353"}
        with self.assertRaisesRegex(G.Gs1NonValido, "cifra di controllo"):
            G.leggi(m)

    def test_validatore_su_schemi_piccoli(self):
        base = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
        uno_solo = dict(base, oneOf=[{"type": "string"}, {"type": "string"}])
        self.assertTrue(G.valida_schema("x", uno_solo)[0])                 # due rami validi: oneOf fallisce
        self.assertFalse(G.valida_schema("x", dict(base, anyOf=uno_solo["oneOf"]))[0])
        se_allora = dict(base, type="object", **{"if": {"required": ["a"]}, "then": {"required": ["b"]}})
        self.assertTrue(G.valida_schema({"a": 1}, se_allora)[0])
        self.assertFalse(G.valida_schema({"a": 1, "b": 2}, se_allora)[0])
        self.assertFalse(G.valida_schema({"c": 1}, se_allora)[0])

    def test_generativo_in_lettura(self):
        base = G.messaggio(GLN_A, GLN_B, [DDS])
        strani = [None, True, 0, "", "x", [], {}, ["a"], {"a": 1}, "x1234567890128x"]

        def percorsi(o, via=()):
            yield via
            if isinstance(o, dict):
                for k in o:
                    yield from percorsi(o[k], via + (k,))
            elif isinstance(o, list):
                for i, x in enumerate(o):
                    yield from percorsi(x, via + (i,))
        n = 0
        for via in list(percorsi(base))[1:]:
            for v in strani:
                d = copy.deepcopy(base)
                t = d
                for k in via[:-1]:
                    t = t[k]
                if t[via[-1]] == v:
                    continue
                t[via[-1]] = v
                try:
                    G.leggi(d)
                except G.Gs1NonValido:
                    n += 1
                    continue
                except Exception as e:                                  # mai un'altra eccezione
                    self.fail(f"{via}={v!r}: {type(e).__name__}: {e}")
                # accettato solo se il valore è ammesso: un elenco al posto di un oggetto singolo, o un oggetto lotto
                grammatica = {"regulatoryReferenceNumber": G.RIFERIMENTO, "regulatoryVerificationNumber": G.VERIFICA,
                              "hasBatchLotNumber": G.LOTTO}.get(via[-1])
                self.assertTrue(isinstance(v, (dict, list)) or (grammatica is not None and isinstance(v, str)
                                                                 and grammatica.fullmatch(v)), (via, v))
        self.assertGreater(n, 150)
        self.assertEqual(G.leggi(base)["mittente"], GLN_A)                # controllo positivo


@con_schema
class SchemaUfficiale(unittest.TestCase):
    def test_i_nostri_messaggi_sono_validi(self):
        rnd = random.Random(20261202)
        for _ in range(50):
            n = rnd.randint(1, 3)
            dds = [dict(DDS, riferimento="".join(rnd.choice("ABC0123456789") for _ in range(14)),
                        prodotti=[{"gtin": GTIN, **({"seriale": "S" + str(rnd.randint(1, 999))} if rnd.random() < .5
                                                    else {})}]) for _ in range(n)]
            m = G.messaggio(GLN_A, GLN_B, dds, [{"tipo": "despatchAdvice", "id": str(rnd.randint(1, 9999))}])
            errori, avvisi = G.valida_schema(m, SCHEMA)
            self.assertEqual((errori, avvisi), ([], []), m)
            G.leggi(m, SCHEMA)

    def test_lo_schema_sa_rifiutare(self):
        m = G.messaggio(GLN_A, GLN_B, [DDS])
        for cambia, cosa in ((lambda d: d.pop("messageSender"), "manca"),
                             (lambda d: d.update(type="Altro"), "valore non tra"),
                             (lambda d: d["regulatoryInformation"][0].update(regulatoryAct="EU 2099/1"), "valore non tra"),
                             (lambda d: d["regulatoryInformation"][0]["regulatoryIdentifier"][0].pop("regulatoryVerificationNumber"), "manca"),
                             (lambda d: d["messageSender"].update(partyGLN="123"), "pattern")):
            d = copy.deepcopy(m)
            cambia(d)
            errori, _ = G.valida_schema(d, SCHEMA)
            self.assertTrue(any(cosa in e for e in errori), (cosa, errori))

    def test_dove_lo_schema_e_piu_largo(self):
        # pattern non ancorati: lo schema GS1 accetta un GLN dentro altro testo; noi no (originwitness/bilancio/GS1.md, §3)
        m = G.messaggio(GLN_A, GLN_B, [DDS])
        m["messageSender"] = {"partyGLN": "x" + GLN_A + "x"}
        self.assertEqual(G.valida_schema(m, SCHEMA)[0], [])
        with self.assertRaises(G.Gs1NonValido):
            G.leggi(m, SCHEMA)
        # cifre non ASCII: \d di ECMAScript è solo 0-9 (re.ASCII); senza, Python le accetterebbe
        m["messageSender"] = {"partyGLN": "٩٥٠٦٠٠٠١٣٤٣٥٢"}
        self.assertTrue(G.valida_schema(m, SCHEMA)[0])
        # format è un'annotazione: una data falsa è un avviso dello schema e un rifiuto nostro
        m = G.messaggio(GLN_A, GLN_B, [DDS])
        m["regulatoryInformation"][0]["regulatoryIdentifier"][0]["regulatoryReferenceApplicabilityStartDate"] = "2026-02-30"
        errori, avvisi = G.valida_schema(m, SCHEMA)
        self.assertEqual((errori, len(avvisi)), ([], 1))
        with self.assertRaisesRegex(G.Gs1NonValido, "data"):
            G.leggi(m, SCHEMA)

    def test_validatore_chiuso(self):
        s = copy.deepcopy(SCHEMA)
        s["$defs"]["TransactionObject"]["minProperties"] = 1             # parola chiave non supportata
        with self.assertRaisesRegex(G.Gs1NonValido, "non supportate"):
            G.valida_schema(G.messaggio(GLN_A, GLN_B, [DDS]), s)
        s = copy.deepcopy(SCHEMA)
        s["properties"]["messageSender"]["$ref"] = "#/$defs/Manca"
        with self.assertRaisesRegex(G.Gs1NonValido, "non risolvibile"):
            G.valida_schema(G.messaggio(GLN_A, GLN_B, [DDS]), s)


if __name__ == "__main__":
    unittest.main()
