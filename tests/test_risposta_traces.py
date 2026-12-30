"""Test di bilancio/risposta_traces.py (RISPOSTA_TRACES.md). La forma viene dagli schemi V4 e dagli esempi pubblicati nella
documentazione del sistema EUDR 8.2.4.1 (letti il 30/12/2026); nessuna risposta vera è qui dentro."""
# Dati di prova inventati: numeri, date, nomi, comunicazioni. Il numero 26BE7XTVCZAQ2S è quello dell'esempio pubblicato.
import contextlib, io, itertools, json, os, random, sys, tempfile, unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from aiuti import privato  # noqa: E402
from originwitness.base._nucleo.canonical import canonical_json_jcs  # noqa: E402
from originwitness.bilancio import conserva, dds, risposta_traces as T, sd  # noqa: E402

CHIAVE, NUMERO, VERIFICA, IL = bytes(range(32)), "26BE7XTVCZAQ2S", "SFFCB4Y3", "2026-12-30T10:00:00Z"
DDS = conserva.scheda("dds", b"<SubmitDdsRequest/>", "2026-11-15", NUMERO, VERIFICA, CHIAVE)
SD = conserva.scheda("dichiarazione_semplificata", b"<x/>", "2026-11-15", NUMERO)
SD_CON = conserva.scheda("dichiarazione_semplificata", b"<x/>", "2026-11-15", NUMERO, VERIFICA, CHIAVE)
PERSONA = "Persona Inventata"


def busta(dentro, testa=""):
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<S:Envelope xmlns:S="{T.NS_SOAP}">{testa}<S:Body>{dentro}</S:Body></S:Envelope>').encode()


def richiesta(numero=NUMERO, verifica=VERIFICA):
    return busta(f'<v:VerifyDeclarationRequest xmlns:v="{T.NS_VER}"><v:referenceNumber>{numero}</v:referenceNumber>'
                 f'<v:verificationNumber>{verifica}</v:verificationNumber></v:VerifyDeclarationRequest>')


def verifica(result="EXISTING_USABLE", status="AVAILABLE", quando="2026-12-29T09:55:01.000Z"):
    stato = "" if status is None else f"<v:status>{status}</v:status>"
    return busta(f'<v:VerifyDeclarationResponse xmlns:v="{T.NS_VER}"><v:result>{result}</v:result>{stato}'
                 f'<v:dateTime>{quando}</v:dateTime></v:VerifyDeclarationResponse>',
                 '<S:Header><m:EudrUserMessage xmlns:m="%s">avviso</m:EudrUserMessage></S:Header>' % dds.NS_COM)


def voce(numero=NUMERO, ver=VERIFICA, status="AVAILABLE", lista="ddsOverviewList", dopo=""):
    def c(n, v):
        return "" if v is None else f"<c:{n}>{v}</c:{n}>"
    return (f"<d:{lista}>" + c("uuid", "071874bd-8c62-4cac-8eb6-b2fbe003410c") + c("internalReferenceNumber", "INT-1") + c("referenceNumber", numero)
            + c("referenceNumberInfo", "Assigned") + c("verificationNumber", ver) + c("status", status) + dopo
            + c("date", "2026-05-20T09:55:01.000Z") + c("updatedBy", PERSONA) + c("version", "1") + f"</d:{lista}>")


def elenco(*voci, nome="GetDdsResponse"):
    ns = dds.NS_DDS if "Dds" in nome else sd.NS_SD
    return busta(f'<d:{nome} xmlns:d="{ns}" xmlns:c="{dds.NS_COM}">{"".join(voci)}</d:{nome}>')


def fa(scheda, risposta, ric=None, chiave=CHIAVE):
    return T.ricevuta(scheda, risposta, ric, chiave, "operatore", IL)


class Risposta(unittest.TestCase):
    def rifiuta(self, motivo, *a, **k):
        with self.assertRaises(ValueError, msg=motivo) as e:
            fa(*a, **k)
        self.assertIn(motivo, str(e.exception))
        self.assertNotIn(VERIFICA, str(e.exception))
        self.assertNotIn(PERSONA, str(e.exception))

    def test_verifica(self):
        for result, status, esito in (("EXISTING_USABLE", "AVAILABLE", "utilizzabile"), ("EXISTING_USABLE", None, "utilizzabile"),
                                      ("EXISTING_NON_USABLE", "WITHDRAWN", "non_utilizzabile"), ("NON_EXISTENT", None, "inesistente")):
            r = fa(DDS, verifica(result, status), richiesta())
            self.assertEqual((r["esito"], r["stato"], r["verifica"], r["risposta"]), (esito, status, "uguale", "VerifyDeclarationResponse"))
            self.assertEqual(T.della_scheda(json.loads(canonical_json_jcs(r)), DDS), r)
        self.assertEqual(fa(SD, verifica(), richiesta())["verifica"], "non_in_scheda")
        self.assertEqual(fa(DDS, verifica(quando="2026-11-14T00:00:00"), richiesta())["esito"], "utilizzabile")      # il fuso: un giorno

        for quando in ("9999-12-31T23:59:59Z", "9999-12-31T23:59:59-14:00", "0001-01-01T00:00:00+14:00", "2026-12-29T24:00:00Z"):
            try:                                                                                       # agli estremi un motivo, mai un'altra eccezione
                fa(DDS, verifica(quando=quando), richiesta())
            except T.RispostaNonValida:
                pass

    def test_elenco(self):
        altra = voce("26BEZZZZZZZZZZ", "ALTRO123")
        for status in T.STATI:
            r = fa(DDS, elenco(altra, voce(status=status)))
            self.assertEqual(r["esito"], "utilizzabile" if status in ("AVAILABLE", "ARCHIVED") else "non_utilizzabile", status)
        self.assertEqual(fa(DDS, elenco(voce(ver=None)))["verifica"], "non_nella_risposta")
        for nome in ("GetSdResponse", "GetSdByInternalReferenceResponse"):
            self.assertEqual(fa(SD, elenco(voce(lista="sdOverviewList"), nome=nome))["verifica"], "non_in_scheda")
            self.assertEqual(fa(SD_CON, elenco(voce(lista="sdOverviewList"), nome=nome))["verifica"], "uguale")
        nudo = elenco(voce()).split(b"<S:Body>")[1].split(b"</S:Body>")[0]
        self.assertEqual(fa(DDS, nudo)["esito"], "utilizzabile")                                       # senza la busta

    def test_cronologia_e_numero_scritto_in_altro_modo(self):
        """Una risposta non si salva prima che il sistema l'abbia data; il numero della scheda con uno spazio è una seconda voce."""
        self.assertEqual(fa(DDS, verifica(quando="2026-12-31T09:00:00Z"), richiesta())["esito"], "utilizzabile")     # un giorno: il fuso
        self.rifiuta("dopo l'istante in cui è detta salvata", DDS, verifica(quando="2027-01-02T00:00:00Z"), richiesta())
        self.rifiuta("dopo l'istante in cui è detta salvata", DDS, elenco(voce().replace("2026-05-20", "2027-05-20")))
        buona = fa(DDS, verifica(), richiesta())
        with self.assertRaisesRegex(T.RispostaNonValida, "dopo l'istante"):
            T.controlla(dict(buona, dichiarato={"ruolo": "operatore", "il": "2026-11-20T00:00:00Z"}))
        for altro in (NUMERO + " ", " " + NUMERO, "\n" + NUMERO, NUMERO.lower()):
            self.rifiuta("scritto in un altro modo", DDS, elenco(voce(), voce(numero=altro, status="REJECTED")))
        self.assertEqual(fa(DDS, elenco(voce(), voce(numero="26BEAAAAAAAAAA", status="REJECTED")))["esito"], "utilizzabile")

    def test_contenitore_dell_elenco_e_data_della_voce(self):
        """Ciascuna delle tre cose che l'elenco non può avere è un rifiuto da sola; la data della voce manca o è un istante."""
        pulito = elenco(voce())
        self.assertEqual(fa(DDS, pulito)["esito"], "utilizzabile")
        apre, chiude = b'"><d:ddsOverviewList>', b"</d:ddsOverviewList>"
        self.assertEqual((pulito.count(apre), pulito.count(chiude)), (1, 1))
        for rotto in (pulito.replace(apre, b'" altro="1"><d:ddsOverviewList>'), pulito.replace(apre, b'">testo<d:ddsOverviewList>'),
                      pulito.replace(chiude, chiude + b"testo"), pulito.replace(chiude, chiude + b"<d:altro/>")):
            self.rifiuta("solo elementi ddsOverviewList", DDS, rotto)
        data = b"<c:date>2026-05-20T09:55:01.000Z</c:date>"
        self.assertEqual(pulito.count(data), 1)
        senza = fa(DDS, pulito.replace(data, b""))
        self.assertEqual((senza["esito"], senza["data"]), ("utilizzabile", None))
        self.rifiuta("risposta.date", DDS, pulito.replace(data, b"<c:date>ieri</c:date>"))

    def test_niente_di_riservato_nella_ricevuta(self):
        com = "<c:communicationToOperator><c:date>2026-05-20T09:55:01Z</c:date><c:content>testo riservato</c:content></c:communicationToOperator>"
        for r in (fa(DDS, elenco(voce("26BEZZZZZZZZZZ", "ALTRO123"), voce(dopo=com))), fa(DDS, verifica(), richiesta())):
            t = canonical_json_jcs(r).decode()
            for segreto in (VERIFICA, PERSONA, "riservato", "071874bd", "INT-1", "26BEZZZZZZZZZZ", "ALTRO123", DDS["verifica_hmac"]):
                self.assertNotIn(segreto, t)
            self.assertIn("vale quanto chi l'ha salvata", r["avvertenza"])

    def test_rifiuti_col_motivo(self):
        senza = conserva.scheda("informazioni_art9", b"z", "2026-11-15")
        ok, ric = verifica(), richiesta()
        for motivo, *a in (
                ("non ha un numero del sistema", senza, ok, ric), ("serve anche la richiesta", DDS, ok),
                ("va data solo con", DDS, elenco(voce()), ric), ("il numero non è quello della scheda", DDS, ok, richiesta("26BEZZZZZZZZZZ")),
                ("numero di verifica: non è quello della scheda", DDS, ok, richiesta(verifica="SBAGLIATO")),
                ("numero di verifica: non è quello della scheda", DDS, elenco(voce(ver="SBAGLIATO"))),
                ("numero di verifica: non è quello della scheda", DDS, ok, ric, bytes(32)),
                ("non parla del numero", DDS, elenco()), ("non parla del numero", DDS, elenco(voce(None))),
                ("più voci", DDS, elenco(voce(), voce())), ("più di 100 voci", DDS, elenco(*[voce("A")] * 101)),
                ("non sono la stessa cosa", SD, elenco(voce())),
                ("non sono la stessa cosa", DDS, elenco(voce(lista="sdOverviewList"), nome="GetSdResponse")),
                ("esito, stato e verifica", DDS, verifica("NON_EXISTENT", "AVAILABLE"), ric),
                ("esito, stato e verifica", DDS, verifica("EXISTING_USABLE", "WITHDRAWN"), ric),
                ("coppia dei numeri", SD, verifica("NON_EXISTENT", None), ric),
                ("prima della presentazione", DDS, verifica(quando="2026-11-13T23:59:59Z"), ric),
                ("risposta.result", DDS, verifica("FORSE"), ric), ("risposta.result", DDS, verifica("EXISTING_USABLE "), ric),
                ("risposta.status", DDS, verifica(status="available"), ric), ("status: uno di", DDS, elenco(voce("X", status="BOH"), voce())),
                ("data e ora", DDS, verifica(quando="2026-02-30T00:00:00Z"), ric), ("data e ora", DDS, verifica(quando="ieri"), ric),
                ("Fault", DDS, busta("<S:Fault><faultcode>x</faultcode></S:Fault>"), ric),
                ("l'elemento è uno di", DDS, busta("<x/>"), ric), ("l'elemento è uno di", DDS, ok.replace(b"/v4", b"/v3"), ric),
                ("l'elemento è VerifyDeclarationRequest", DDS, ok, ok), ("un solo elemento", DDS, busta("<x/><x/>"), ric),
                ("un solo elemento", DDS, busta(""), ric), ("una busta SOAP", DDS, ok.replace(b"S:Header", b"S:Testa"), ric),
                ("DOCTYPE", DDS, b"<!DOCTYPE a [<!ENTITY b 'c'>]>" + ok.split(b"?>")[1], ric),
                ("nessun'altra codifica", DDS, ok.replace(b"UTF-8", b"ISO-8859-1"), ric), ("nessun'altra codifica", DDS, b"\xef\xbb\xbf" + ok, ric),
                ("non è UTF-8", DDS, ok.decode().encode("utf-16"), ric), ("ben formato", DDS, ok[:-3], ric), ("ben formato", DDS, ok + b"x", ric),
                ("non vuoto", DDS, b"", ric), ("non vuoto", DDS, ok + b" " * T.MAX_XML, ric)):
            self.rifiuta(motivo, *a)
        self.assertEqual(fa(DDS, ok, ric)["esito"], "utilizzabile")                                     # controllo positivo

    def test_chiuso_generativo(self):
        """Ogni elemento tolto, doppio, scambiato, rinominato, con un attributo, un commento, un figlio, un testo in coda."""
        import re
        casi = 0
        for base, ric, obbligatori in ((elenco(voce(dopo="<c:rejectionReason>r</c:rejectionReason>")).decode(), None, {"uuid", "internalReferenceNumber", "referenceNumber", "status"}),
                                       (verifica().decode(), richiesta(), {"result", "dateTime"})):
            fa(DDS, base.encode(), ric)
            corpo = base[base.index("<S:Body>"):]
            pezzi = re.findall(r"<([cv]):(\w+)>([^<]*)</\1:\2>", corpo)
            interi = [f"<{p}:{n}>{t}</{p}:{n}>" for p, n, t in pezzi]
            for (p, n, t), x in zip(pezzi, interi):
                cattivi = [x + x, x.replace(n, "ignoto"), x.replace(f"<{p}:{n}>", f'<{p}:{n} a="1">'), x + "testo", f"<{n}>{t}</{n}>",
                           x.replace(f"</{p}", f"<!--x--></{p}"), x.replace(f"</{p}", f"<{p}:x/></{p}"), x + "<!--x-->", x + "<?pi x?>",
                           x + f"<{p}:ignoto>1</{p}:ignoto>"] + ([""] if n in obbligatori else [])
                for m in cattivi:
                    casi += 1
                    with self.assertRaises(T.RispostaNonValida, msg=m):
                        fa(DDS, base.replace(x, m).encode(), ric)
            for a, b in itertools.combinations(interi, 2):
                casi += 1
                with self.assertRaises(T.RispostaNonValida, msg=(a, b)):
                    fa(DDS, base.replace(a, "@@").replace(b, a).replace("@@", b).encode(), ric)
        self.assertGreater(casi, 130)

    def test_byte_mutati(self):
        rnd, base = random.Random(20261230), elenco(voce())
        for _ in range(3000):
            b = bytearray(base)
            for _ in range(rnd.randint(1, 4)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
            try:
                r = fa(DDS, bytes(b))
            except (T.RispostaNonValida, conserva.SchedaNonValida):
                continue
            self.assertEqual((r["riferimento"], r["verifica"]), (NUMERO, "uguale"))
        fondo = busta("<a>" * 100_000 + "</a>" * 100_000)
        self.rifiuta("l'elemento è uno di", DDS, fondo)

    def test_ricevuta_chiusa(self):
        base = fa(DDS, verifica(), richiesta())
        strani = [None, True, 0, -1, 1.5, "", "x", [], {}, "a" * 64, "utilizzabile", "inesistente", "GetSdResponse", "GetDdsResponse", "REJECTED", "2026-01-01T00:00:00Z"]
        for k in base:
            for v in strani:
                r = dict(base, **{k: v})
                if r == base:
                    continue
                try:
                    T.della_scheda(r, DDS)
                except T.RispostaNonValida:
                    continue
                self.assertIn((k, v if isinstance(v, str) else None), {("sha256", "a" * 64), ("richiesta_sha256", "a" * 64), ("stato", None)})
            with self.assertRaises(T.RispostaNonValida):
                T.controlla({x: y for x, y in base.items() if x != k})
        for r in (dict(base, ignota=1), [base], None, dict(base, dichiarato=dict(base["dichiarato"], nome="x")),
                  dict(base, dichiarato={"ruolo": PERSONA, "il": IL})):
            with self.assertRaises(T.RispostaNonValida):
                T.controlla(r)
        lista = fa(DDS, elenco(voce()))
        T.controlla(dict(lista, data=None))                                                             # nell'elenco la data è facoltativa
        for k, v in (("stato", None), ("data", "ieri"), ("data", 5), ("richiesta_sha256", "a" * 64), ("esito", "inesistente")):
            for esito in ("utilizzabile", "non_utilizzabile"):
                with self.assertRaises(T.RispostaNonValida, msg=(k, v)):
                    T.controlla({**lista, "esito": esito, k: v})
        senza = dict(base, scheda_sha256=conserva.impronta(SD))                                         # la scheda non ha il numero di verifica
        with self.assertRaisesRegex(T.RispostaNonValida, "la scheda non dice così"):
            T.della_scheda(senza, SD)
        T.della_scheda(dict(senza, verifica="non_in_scheda"), SD)
        with self.assertRaisesRegex(T.RispostaNonValida, "un'altra scheda"):
            T.della_scheda(base, SD_CON)


    def test_limiti_esatti(self):
        for numero, ver, ok in (("A", "12345", True), ("A" * 14, "V" * 35, True), ("A" * 15, "12345", False), ("A", "1234", False), ("A", "V" * 36, False)):
            s = conserva.scheda("dds", b"x", "2026-11-15", numero, ver, CHIAVE) if ok else DDS
            for a in ((verifica(), richiesta(numero, ver)), (elenco(voce(numero if ok else NUMERO, ver)),)):
                if ok:
                    self.assertEqual(fa(s, *a)["verifica"], "uguale")
                elif len(a) == 2 or len(numero) == 1:
                    self.rifiuta("caratteri ASCII", s, *a)
        self.assertEqual(fa(DDS, elenco(voce(), *[voce("A")] * 99))["esito"], "utilizzabile")               # 100 voci: il massimo dello schema


class Comando(unittest.TestCase):
    def test_riga_di_comando(self):
        with tempfile.TemporaryDirectory() as d:
            def f(nome, dati):
                with open(os.path.join(d, nome), "wb", opener=privato) as fh:
                    fh.write(dati)
                return os.path.join(d, nome)
            argv = ["--scheda", f("s.json", canonical_json_jcs(DDS)), "--risposta", f("r.xml", verifica()), "--richiesta", f("q.xml", richiesta()),
                    "--chiave-file", f("k", CHIAVE), "--ruolo", "operatore", "--salva", os.path.join(d, "fuori.json")]

            def va(argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stderr(err):
                    rc = T.esegui(argv, adesso=datetime(2026, 12, 30, 10, tzinfo=timezone.utc), out=out, err=err)
                return rc, out.getvalue(), err.getvalue()
            rc, out, err = va(argv)
            self.assertEqual((rc, err), (0, ""))
            with open(argv[-1], "rb") as fh:
                salvata = fh.read()
            self.assertEqual((json.loads(out), salvata), (fa(DDS, verifica(), richiesta()), canonical_json_jcs(json.loads(out))))
            self.assertTrue(out.isascii())
            self.assertEqual(va(argv)[0], 2)                                                           # mai sopra un file
            for togli in range(0, len(argv), 2):
                rc, _, err = va(argv[:togli] + argv[togli + 2:])
                self.assertEqual((rc, VERIFICA in err), (2, False))
            for i, v in ((1, f("n.json", b"{")), (3, os.path.join(d, "manca")), (9, PERSONA), (5, "")):
                rc, out, err = va([*argv[:i], v, *argv[i + 1:-1], os.path.join(d, "altro.json")])
                self.assertEqual((rc, out, PERSONA in err, os.path.exists(os.path.join(d, "altro.json"))), (2, "", False, False), err)


if __name__ == "__main__":
    unittest.main()
