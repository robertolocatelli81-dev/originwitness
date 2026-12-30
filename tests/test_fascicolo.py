"""Test di fascicolo/ (FASCICOLO.md). Registro e prove sintetici; partite IVA e LEI inventati (tests/aiuti.py)."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import base64, contextlib, hashlib, io, json, os, random, sys, tempfile, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
import aiuti  # noqa: E402
from aiuti import privato  # noqa: E402
from originwitness import fascicolo as F  # noqa: E402
from originwitness.fascicolo.__main__ import esegui  # noqa: E402
from originwitness.base import registro as R  # noqa: E402
from originwitness.base._nucleo.canonical import canonical_json_jcs  # noqa: E402
from originwitness.bilancio import conserva, risposta_traces as T  # noqa: E402
import test_risposta_traces as TR  # noqa: E402
from originwitness.legalita import marca, white_list as W  # noqa: E402

(PIVA, ALTRA), LEI = aiuti.PIVA, aiuti.LEI[0]
CHIAVE = bytes(range(32))
URL = "https://prefettura.interno.gov.it/sites/default/files/99/2026-11/elenco-iscritti.pdf"


def ricevuta(piva=PIVA, trovata=True):
    return canonical_json_jcs(W.ricevuta(URL, b"%PDF-1.4 sintetico", "2026-11-30T10:00:00Z", {}, None, "iscritti",
                                         piva, CHIAVE, trovata, "operatore", "2026-11-30T10:00:00Z"))


def rn(c):
    return F.RICEVUTA, c


def de(c):
    return F.DOCUMENTO, c


SCHEDA = canonical_json_jcs(conserva.scheda("dds", b"<SubmitDdsRequest/>", "2026-11-15", "26BE7XTVCZAQ2S",
                                            "SFFCB4Y3", CHIAVE))
SCHEDA_FORMATO = conserva.FORMATO
SENZA_NUMERO = canonical_json_jcs(conserva.scheda("informazioni_art9", b"zip", "2026-11-15"))


def risposta(scheda=SCHEDA, result="EXISTING_USABLE", status="AVAILABLE", il="2026-12-02T10:00:00Z"):
    """La ricevuta della risposta del sistema UE sul numero di quella scheda."""
    return canonical_json_jcs(T.ricevuta(json.loads(scheda), TR.verifica(result, status, "2026-12-01T09:00:00Z"), TR.richiesta(), CHIAVE,
                                         "operatore", il))


PDF = b"%PDF-1.4 protocollo di legalita sintetico"
WL, PDF_H, SCH = hashlib.sha256(ricevuta()).hexdigest(), hashlib.sha256(PDF).hexdigest(), hashlib.sha256(SCHEDA).hexdigest()


def imp(schema="PIVA_IT", valore=PIVA):
    return {"schema": schema, "valore": valore}


def att(tipo, fonte, esito="positivo", dal="2026-11-01", fino="2027-10-31", impresa=None):
    return {"evento": "attestazione", "impresa": impresa or imp(), "tipo": tipo, "valido_dal": dal, "valido_fino": fino,
            "esito": esito, "fonte_sha256": fonte, "riferimento": "R-1", "dichiarante": "operatore"}


def catena(eventi):
    out, prev = [], R.ZERO
    for n, e in enumerate(eventi, 1):
        ev = dict(e, formato=R.FORMATO, seq=n, registrato=f"2026-11-30T10:00:{n:02d}Z", prev=prev)
        ev["hash"] = R._hash(ev)
        prev = ev["hash"]
        out.append(canonical_json_jcs(ev) + b"\n")
    return b"".join(out)


EVENTI = [
    {"evento": "iscrizione", "impresa": imp()},                                        # 1
    {"evento": "iscrizione", "impresa": imp("LEI", LEI)},                              # 2 un'altra impresa
    att("white_list", WL),                                                             # 3
    att("dds_eudr", SCH),                                                              # 4
    att("documento", PDF_H, impresa=imp("LEI", LEI)),                                  # 5 dell'altra
    att("protocollo_legalita", PDF_H, esito="negativo"),                               # 6
    att("documento", "b" * 64),                                                        # 7 senza file
    {"evento": "revoca", "impresa": imp(), "revoca_seq": 7, "dal": "2026-12-15"},       # 8
]
REG = catena(EVENTI)


def nuovo(al="2026-12-02", prove=(rn(ricevuta()), rn(SCHEDA), de(PDF)), **k):
    return F.crea(REG, "PIVA_IT", PIVA, al, list(prove), **k)


class Crea(unittest.TestCase):
    def test_fascicolo_e_verifica(self):
        corpo = nuovo()
        f = F.verifica(corpo, REG, CHIAVE)
        self.assertEqual(f["per_tipo"], {"white_list": "positivo_dichiarato", "dds_eudr": "numero_dichiarato_non_confermato",
                                         "protocollo_legalita": "negativo_dichiarato", "documento": "non_documentato"})
        self.assertEqual([e["seq"] for e in f["eventi"]], [1, 3, 4, 6, 7, 8])          # mai gli eventi dell'altra
        self.assertEqual({a["seq"]: (a["prova"], a["controllo"]) for a in f["attestazioni"]},
                         {3: ("ricevuta_nostra", "white_list_ricevuta"), 4: ("ricevuta_nostra", "scheda_conservazione"),
                          6: ("documento_esterno", "solo_impronta"), 7: ("non_allegata", None)})
        self.assertEqual(f["registro"]["eventi"], 8)
        self.assertNotIn(PIVA.encode(), base64.b64decode(f["prove"][WL]["contenuto"]))             # la ricevuta: solo l'impronta
        self.assertEqual(nuovo(), corpo)                                                # stesso ingresso, stessi byte

    def test_revoca_e_date(self):
        f = F.verifica(nuovo("2026-12-20", prove=()))
        self.assertEqual(f["per_tipo"]["documento"], "mancante")                        # revocata dal 15/12
        f = F.verifica(nuovo("2027-11-01", prove=()))
        self.assertEqual(set(f["per_tipo"].values()), {"mancante"})
        f = F.verifica(nuovo(prove=(), registrato_entro="2026-11-30T10:00:03Z"))         # il registro sapeva meno
        self.assertEqual([a["seq"] for a in f["attestazioni"]], [3])

    def test_rifiuti_in_creazione(self):
        casi = [((), {"prove": (de(PDF), de(PDF))}, "ripetuta"),
                ((), {"prove": (de(b"altro"),)}, "nessuna attestazione"),
                ((), {"prove": (rn(ricevuta(trovata=False)),)}, "nessuna attestazione"),
                (("2026-02-30",), {}, "inesistente"),
                ((), {"registrato_entro": "ieri"}, "registrato_entro")]
        for args, k, motivo in casi:
            with self.assertRaisesRegex(F.FascicoloNonValido, motivo, msg=motivo):
                nuovo(*args, **k)
        with self.assertRaisesRegex(F.FascicoloNonValido, "non iscritta"):
            F.crea(REG, "PIVA_IT", ALTRA, "2026-12-02")
        with self.assertRaisesRegex(F.FascicoloNonValido, "non iscritta"):
            F.crea(REG, "PIVA_IT", PIVA, "2026-12-02", registrato_entro="2026-11-29T00:00:00Z")
        with self.assertRaisesRegex(F.FascicoloNonValido, "registro"):
            F.crea(REG[:-1], "PIVA_IT", PIVA, "2026-12-02")

    def test_prove_riconosciute_ma_sbagliate(self):
        assente = ricevuta(trovata=False)
        reg = catena(EVENTI[:2] + [att("white_list", hashlib.sha256(assente).hexdigest())])
        with self.assertRaisesRegex(F.FascicoloNonValido, "assente"):
            F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [rn(assente)])
        reg = catena(EVENTI[:2] + [att("dds_eudr", WL)])
        with self.assertRaisesRegex(F.FascicoloNonValido, "solo un'attestazione white_list"):
            F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [rn(ricevuta())])
        reg = catena(EVENTI[:2] + [att("white_list", SCH)])
        with self.assertRaisesRegex(F.FascicoloNonValido, "sostiene documento"):
            F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [rn(SCHEDA)])
        storta = json.dumps(json.loads(ricevuta()), indent=1).encode()                   # stessa ricevuta, non JCS
        reg = catena(EVENTI[:2] + [att("white_list", hashlib.sha256(storta).hexdigest())])
        with self.assertRaisesRegex(F.FascicoloNonValido, "canonica"):
            F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [rn(storta)])
        rotta = canonical_json_jcs(dict(json.loads(ricevuta()), esito="forse"))
        reg = catena(EVENTI[:2] + [att("white_list", hashlib.sha256(rotta).hexdigest())])
        with self.assertRaisesRegex(F.FascicoloNonValido, "non valida"):
            F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [rn(rotta)])
        assente_negativa = catena(EVENTI[:2] + [att("white_list", hashlib.sha256(assente).hexdigest(), "negativo")])
        f = F.verifica(F.crea(assente_negativa, "PIVA_IT", PIVA, "2026-12-02", [rn(assente)]))
        self.assertEqual(f["per_tipo"]["white_list"], "negativo_dichiarato")                       # controllo positivo

    def test_chiave_di_un_altra_partita_iva(self):
        altra = ricevuta(piva=ALTRA)
        reg = catena(EVENTI[:2] + [att("white_list", hashlib.sha256(altra).hexdigest())])
        corpo = F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [rn(altra)])
        F.verifica(corpo)                                                               # senza chiave non si vede
        with self.assertRaisesRegex(F.FascicoloNonValido, "altra partita IVA"):
            F.verifica(corpo, chiave=CHIAVE)
        with self.assertRaisesRegex(F.FascicoloNonValido, "chiave"):
            F.verifica(nuovo(), chiave=b"corta")
        lei = F.crea(REG, "LEI", LEI, "2026-12-02", [de(PDF)])
        with self.assertRaisesRegex(F.FascicoloNonValido, "PIVA_IT"):
            F.verifica(lei, chiave=CHIAVE)


def _rifai(f):
    return canonical_json_jcs(f)


class Verifica(unittest.TestCase):
    def test_revoca_tolta(self):
        # chi toglie la revoca e rifà tutto in modo coerente passa senza il registro (limite scritto in §3), non con
        f = json.loads(nuovo("2026-12-20", prove=()))
        f["eventi"] = [e for e in f["eventi"] if e["evento"] != "revoca"]
        f["attestazioni"].append({"seq": 7, "tipo": "documento", "esito": "non_documentato", "riferimento": "R-1",
                                  "dichiarante": "operatore", "dichiarato_il": "2026-11-30T10:00:07Z",
                                  "valido_dal": "2026-11-01", "valido_fino": "2027-10-31", "fonte_sha256": "b" * 64,
                                  "prova": "non_allegata", "controllo": None, "risposta": None})
        f["attestazioni"].sort(key=lambda a: a["seq"])
        f["per_tipo"]["documento"] = "non_documentato"
        corpo = _rifai(f)
        F.verifica(corpo)
        with self.assertRaisesRegex(F.FascicoloNonValido, "tutti e soli"):
            F.verifica(corpo, REG)
        with self.assertRaisesRegex(F.FascicoloNonValido, "non è quello"):
            F.verifica(nuovo(), catena(EVENTI + [{"evento": "iscrizione", "impresa": imp("PIVA_IT", ALTRA)}]))

    def test_senza_registro(self):
        f = json.loads(nuovo("2026-12-20", prove=()))
        f["eventi"] = [e for e in f["eventi"] if e["seq"] != 7]                        # revoca di un evento tolto
        with self.assertRaisesRegex(F.FascicoloNonValido, "revoca"):
            F.verifica(_rifai(f))
        f = json.loads(nuovo())
        f["registrato_entro"] = f["eventi"][-2]["registrato"]                           # la revoca resta fuori tempo
        with self.assertRaisesRegex(F.FascicoloNonValido, "istante"):
            F.verifica(_rifai(f))
        f = json.loads(nuovo())
        f["registro"]["ultimo_hash"] = "a" * 64
        with self.assertRaisesRegex(F.FascicoloNonValido, "ultimo_hash"):
            F.verifica(_rifai(f))
        f = json.loads(nuovo())
        f["eventi"] = f["eventi"][1:] + f["eventi"][:0]
        with self.assertRaises(F.FascicoloNonValido):
            F.verifica(_rifai(f))

    def test_esiti_misti_dello_stesso_tipo(self):
        reg = catena(EVENTI[:2] + [att("documento", PDF_H), att("documento", "c" * 64, "negativo")])
        f = F.verifica(F.crea(reg, "PIVA_IT", PIVA, "2026-12-02"))
        self.assertEqual(f["per_tipo"]["documento"], "negativo_non_documentato")                         # uno negativo basta

    def test_esiti_ritoccati(self):
        for cambia in (lambda f: f["per_tipo"].update(protocollo_legalita="positivo_dichiarato"),
                       lambda f: f["attestazioni"].pop(),
                       lambda f: f["attestazioni"][0].update(controllo="solo_impronta"),
                       lambda f: f["attestazioni"][3].update(prova="documento_esterno"),
                       lambda f: f["prove"].pop(PDF_H),
                       lambda f: f["eventi"].pop(3),
                       lambda f: f["eventi"][2].update(esito="negativo"),
                       lambda f: f.update(valido_al="2027-11-01")):
            f = json.loads(nuovo())
            cambia(f)
            with self.assertRaises(F.FascicoloNonValido):
                F.verifica(_rifai(f))

    def test_generativo_chiuso(self):
        base = json.loads(nuovo(prove=(rn(ricevuta()), rn(SCHEDA), rn(risposta()), de(PDF))))
        self.assertEqual(base["per_tipo"]["dds_eudr"], "positivo_con_risposta")
        strani = [None, True, 0, -1, 1.5, "", "x", [], {}, ["a"], {"a": 1}, "a" * 64, "2026-12-30",
                  "2026-11-30T10:00:01Z", "PIVA_IT", "positivo", "AAAA", *F.PER_TIPO, F.RICEVUTA, F.DOCUMENTO, "documento_inventato"]
        casi = 0

        def percorsi(o, via=()):
            yield via
            if isinstance(o, dict):
                for k in o:
                    yield from percorsi(o[k], via + (k,))
            elif isinstance(o, list):
                for i, x in enumerate(o):
                    yield from percorsi(x, via + (i,))

        def metti(o, via, v):
            o = json.loads(json.dumps(o))
            if not via:
                return v
            t = o
            for k in via[:-1]:
                t = t[k]
            t[via[-1]] = v
            return o

        for via in list(percorsi(base)):
            t = base
            for k in via:
                t = t[k]
            prove = [metti(base, via, v) for v in strani]
            if isinstance(t, dict):
                prove.append(metti(base, via, dict(t, ignota=1)))                          # chiave nuova a ogni livello
                for k in t:
                    prove.append(metti(base, via, {x: y for x, y in t.items() if x != k}))  # chiave tolta
            if isinstance(t, list):
                prove += [metti(base, via, t + t[:1]), metti(base, via, t[::-1]), metti(base, via, t[1:])]
            for m in prove:
                if m == base:
                    continue
                for registro in (REG, None):                    # anche senza il registro intero (§3)
                    casi += 1
                    try:
                        F.verifica(canonical_json_jcs(m), registro, CHIAVE)
                    except F.FascicoloNonValido:
                        continue
                    except Exception as e:                                                  # mai un'altra eccezione
                        self.fail(f"{via}: {type(e).__name__}: {e}")
                    if registro is None and via == ("registro", "sha256"):
                        continue                    # senza il registro la sua impronta non si confronta (§3)
                    self.fail(f"{via}: accettato un fascicolo diverso da quello vero")
        self.assertGreater(casi, 2000)
        F.verifica(nuovo(), REG, CHIAVE)                                                    # controllo positivo

    def test_byte_mutati(self):
        corpo = nuovo(prove=(rn(ricevuta()), rn(SCHEDA)))
        rnd = random.Random(20261202)
        for _ in range(3000):
            b = bytearray(corpo)
            for _ in range(rnd.randint(1, 3)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
            if bytes(b) == corpo:
                continue
            try:
                f = F.verifica(bytes(b))
            except F.FascicoloNonValido:
                continue
            f["registro"]["sha256"] = json.loads(corpo)["registro"]["sha256"]      # senza il registro non si confronta (§3)
            self.assertEqual(canonical_json_jcs(f), corpo, "byte mutati accettati")
        for x in (b"", b"[]", b"{}", b"\xff", b'{"a":NaN}', b"{" * 100000, corpo + b" ", b" " + corpo, "x"):
            with self.assertRaises(F.FascicoloNonValido, msg=x[:20]):
                F.verifica(x)
        doppia = corpo.replace(b'{"attestazioni":', b'{"formato":"x","attestazioni":', 1)
        with self.assertRaisesRegex(F.FascicoloNonValido, "duplicate_key"):
            F.verifica(doppia)
        F._json(b"[" * 16 + b"]" * 16, "x")
        with self.assertRaisesRegex(F.FascicoloNonValido, "too_deep"):
            F._json(b"[" * 17 + b"]" * 17, "x")


class Comando(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.reg = os.path.join(self.d, "r.jsonl")
        with open(self.reg, "wb") as fh:
            fh.write(REG)
        self.prove = []
        for n, c in (("r.json", ricevuta()), ("s.json", SCHEDA)):
            self.prove += ["--ricevuta", os.path.join(self.d, n)]
            with open(os.path.join(self.d, n), "wb") as fh:
                fh.write(c)
        self.k = os.path.join(self.d, "k.bin")
        with open(self.k, "wb", opener=privato) as fh:
            fh.write(CHIAVE)

    def tearDown(self):
        for n in os.listdir(self.d):
            os.remove(os.path.join(self.d, n))
        os.rmdir(self.d)

    def _esegui(self, argv, **k):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):                                            # argparse scrive lì
            rc = esegui(argv, out=out, err=err, **k)
        return rc, out.getvalue(), err.getvalue()

    def test_crea_e_verifica(self):
        f = os.path.join(self.d, "f.json")
        argv = ["crea", "--registro", self.reg, "--impresa", f"PIVA_IT:{PIVA}", "--al", "2026-12-02", "--uscita", f]
        rc, out, _ = self._esegui(argv + self.prove)
        self.assertEqual(rc, 0)
        with open(f, "rb") as fh:
            self.assertEqual(json.loads(out)["impronta"], hashlib.sha256(fh.read()).hexdigest())
        if os.name != "nt":                      # ha dentro i documenti allegati: nasceva leggibile da tutti
            self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
        rc, _, err = self._esegui(argv + self.prove)
        self.assertEqual((rc, "File exists" in err or "exist" in err), (2, True))         # mai sopra un file
        rc, out, _ = self._esegui(["verifica", f, "--registro", self.reg, "--chiave-file", self.k])
        self.assertEqual((rc, json.loads(out)["esito"], json.loads(out)["registro"]), (0, "valido", "confrontato"))
        self.assertEqual(json.loads(out)["partita_iva"], "confrontata")
        with open(f, "r+b") as fh:
            fh.seek(30)
            fh.write(b"#")
        rc, out, _ = self._esegui(["verifica", f])
        self.assertEqual((rc, json.loads(out)["esito"]), (1, "non_valido"))

    def test_il_tipo_lo_dice_l_opzione(self):
        pdf, ric = os.path.join(self.d, "p.pdf"), os.path.join(self.d, "r.json")
        with open(pdf, "wb") as fh:
            fh.write(PDF)

        def crea(nome, *prove):
            return self._esegui(["crea", "--registro", self.reg, "--impresa", f"PIVA_IT:{PIVA}", "--al", "2026-12-02",
                                 "--uscita", os.path.join(self.d, nome), *prove])
        rc, out, err = crea("a.json", "--ricevuta", ric, "--documento", pdf)
        self.assertEqual((rc, json.loads(out)["per_tipo"]["protocollo_legalita"]), (0, "negativo_dichiarato"), err)
        for nome, prove, motivo in (("e.json", ("--ricevuta", ric, "--ricevuta", pdf + "manca"), "--ricevuta (n. 2)"),
                                    ("b.json", ("--documento", ric), "ricevuta"), ("c.json", ("--ricevuta", pdf), "non è JSON"),
                                    ("d.json", ("--prova", pdf), "")):
            rc, _, err = crea(nome, *prove)
            self.assertEqual((rc, motivo in err, os.path.exists(os.path.join(self.d, nome))), (2, True, False), (prove, err))

    def test_opzione_vuota_non_e_assente(self):
        # --registro "" (o --chiave-file, --controllo-file) non salta il controllo: è un file che non si legge
        f = os.path.join(self.d, "f.json")
        argv = ["crea", "--registro", self.reg, "--impresa", f"PIVA_IT:{PIVA}", "--al", "2026-12-02", "--uscita", f]
        self.assertEqual(self._esegui(argv + self.prove)[0], 0)
        self.assertEqual(self._esegui(["verifica", f])[0], 0)
        for opz in ("--registro", "--chiave-file", "--controllo-file"):
            self.assertEqual(self._esegui(["verifica", f, opz, ""])[0], 2, opz)

    def test_argomenti_e_marche(self):
        f = os.path.join(self.d, "g.json")
        base = ["crea", "--registro", self.reg, "--impresa", f"PIVA_IT:{PIVA}", "--al", "2026-12-02", "--uscita", f]
        for argv in (base[:-2], base[:4] + ["PIVA_IT"] + base[5:], ["verifica"], ["altro"],
                     ["verifica", os.path.join(self.d, "manca.json")]):
            self.assertEqual(self._esegui(argv)[0], 2, argv)
        self.assertFalse(os.path.exists(f))

        def niente(_):
            raise marca.MarcaNonOttenuta("prova")
        rc, out, err = self._esegui(base + ["--marca"], marca_rfc3161=niente,
                                    marca_ots=lambda h: {"tipo": "opentimestamps", "impronta": h})
        self.assertEqual((rc, len(json.loads(out)["marche"]), "marca non ottenuta" in err), (4, 1, True))
        self.assertTrue(os.path.exists(f))



ESITI_ATTESI = {("positivo", None): "non_documentato", ("negativo", None): "negativo_non_documentato",
                ("positivo", "documento"): "positivo_dichiarato", ("negativo", "documento"): "negativo_dichiarato",
                ("positivo", "ricevuta"): "positivo_dichiarato", ("negativo", "ricevuta"): "negativo_dichiarato",
                ("positivo", "scheda"): "numero_dichiarato_non_confermato", ("negativo", "scheda"): "negativo_dichiarato",
                ("positivo", "senza_numero"): "positivo_con_scheda", ("negativo", "senza_numero"): "negativo_dichiarato"}


def alterate(base):
    """(nome, byte) di ogni alterazione di una ricevuta canonica: nessuna è più la ricevuta."""
    t = base.decode()
    out = [(f"tagliata a {k}", base[:k]) for k in range(1, len(base))]
    codifiche = ("utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be", "utf-8-sig")
    out += [(c, t.encode(c)) for c in codifiche]
    out += [(f"{c} tagliata a {k}", t.encode(c)[:k]) for c in codifiche for k in range(5, len(t.encode(c)), 7)]
    out += [("BOM " + c, ("\ufeff" + t).encode(c)) for c in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")]
    out += [(repr(p), p + base) for p in (b" ", b"\n", b"\r\n", b"\t", b"\xef\xbb\xbf", b"\xef\xbb\xbf\n", b"[", b"x", b"\0")]
    out += [("coda " + repr(p), base + p) for p in (b" ", b"\n", b"\0", b"}", b",", base)]
    o = json.loads(base)
    chiavi = sorted(o)
    for k in chiavi:
        k0 = f"\\u{ord(k[0]):04x}" + k[1:]
        out += [("\\u in " + k, t.replace(f'"{k}"', f'"{k0}"', 1).encode()),
                ("\\U in " + k, t.replace(f'"{k}"', f'"{k0.upper()[:2].lower() + k0[2:6].upper() + k0[6:]}"', 1).encode()),
                ("spazio dopo " + k, t.replace(f'"{k}":', f'"{k}": ', 1).encode()),
                ("chiave doppia " + k, t.replace(f'"{k}":', f'"{k}":null,"{k}":', 1).encode()),
                ("doppia in fondo " + k, (t[:-1] + f',"{k}":null}}').encode()),
                ("tolta " + k, canonical_json_jcs({x: y for x, y in o.items() if x != k}) if k != "formato" else base[:-1]),
                ("null " + k, canonical_json_jcs(dict(o, **{k: None})) if o[k] is not None and k != "formato" else base[:-1])]
    out += [("ignota", canonical_json_jcs(dict(o, zzz=1))), ("versione", canonical_json_jcs(dict(o, formato=o["formato"][:-3] + "9.9"))),
            ("barra", t.replace("/", "\\/").encode()), ("tutto in \\u", "".join(
                f"\\u{ord(c):04x}" if c.isalpha() else c for c in t).encode()),
            ("rientrata", json.dumps(o, indent=1).encode()), ("dentro un oggetto", canonical_json_jcs({"ricevuta": o})),
            ("in un elenco", canonical_json_jcs([o])), ("dentro un PDF", b"%PDF-1.7\n" + base + b"\n%%EOF")]
    s = "{" + "".join(f"\\u{ord(c):04x}" if c.isalpha() else c for c in t[1:])
    return out + [(f"in \\u tagliata a {k}", s[:k].encode()) for k in range(1, 40)]


class Allegati(unittest.TestCase):
    """FASCICOLO.md, 2.1-2.5: il tipo di un allegato è dichiarato; «provato» solo con una scheda di conservazione valida."""

    def fa(self, tipo, esito, allegato=None, fonte=None, **k):
        """Il fascicolo con una sola attestazione, riletto da `verifica`; None se è rifiutato (sia creato sia riscritto a mano)."""
        fonte = hashlib.sha256(allegato[1] if allegato else b"x").hexdigest() if fonte is None else fonte
        reg = catena([EVENTI[0], dict(att(tipo, fonte, esito), **k)])
        try:
            corpo = F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [allegato] if allegato else [])
        except F.FascicoloNonValido:
            if allegato and isinstance(allegato[1], bytes):         # e chi lo scrive a mano, senza `crea`, non passa da `verifica`
                f = json.loads(F.crea(reg, "PIVA_IT", PIVA, "2026-12-02"))
                f["prove"] = {fonte: {"tipo": allegato[0], "contenuto": base64.b64encode(allegato[1]).decode()}}
                for controllo in ("solo_impronta", "white_list_ricevuta", "scheda_conservazione"):
                    for e in ("positivo_dichiarato", "positivo_con_scheda"):
                        f["attestazioni"][0].update(prova=allegato[0], controllo=controllo, esito=e)
                        f["per_tipo"][tipo] = e
                        with self.assertRaises(F.FascicoloNonValido):
                            F.verifica(canonical_json_jcs(f))
            return None        # classe-ok: C9 qui None vuol dire «rifiutato», ed è ciò che i test si aspettano
        f = F.verifica(corpo, reg)
        self.assertEqual(f["attestazioni"][0]["esito"], f["per_tipo"][tipo])
        return f["per_tipo"][tipo]

    def test_tabella_intera(self):
        """Ogni tipo di attestazione × esito × allegato: la tabella scritta qui a mano, senza il codice."""
        assente = ricevuta(trovata=False)
        non_letta = canonical_json_jcs(W.ricevuta(URL, b"%PDF", "2026-11-30T10:00:00Z", {}, None, "iscritti", PIVA, CHIAVE))
        richiede = canonical_json_jcs(W.ricevuta(URL, b"%PDF", "2026-11-30T10:00:00Z", {}, None, "richiedenti", PIVA, CHIAVE, True,
                                                 "revisore", "2026-11-30T10:00:00Z"))
        semplificata = canonical_json_jcs(conserva.scheda("dichiarazione_semplificata", b"<x/>", "2026-11-15", "ABC123"))
        visti = set()
        for tipo in R.TIPI_ATTESTAZIONE:
            for esito in ("positivo", "negativo"):
                positivo = esito == "positivo"
                ammesse = {("ricevuta", ricevuta()): tipo == "white_list", ("ricevuta", richiede): tipo == "white_list",
                           ("ricevuta", assente): tipo == "white_list" and not positivo, ("ricevuta", non_letta): False,
                           ("scheda", SCHEDA): tipo in ("dds_eudr", "documento"),
                           ("scheda", semplificata): tipo in ("dds_eudr", "documento"), ("senza_numero", SENZA_NUMERO): tipo == "documento",
                           ("documento", PDF): True, ("documento", b"<SubmitDdsRequest/>"): True,
                           ("documento", b"{\\rtf1 testo}"): True, ("documento", b'{"altro":1}'): True,
                           ("documento", b'{"ocid":"x"}\n{"ocid":"y"}\n'): True, ("documento", b'{"url":"https://x.example"}'): True,
                           ("documento", b"\xff\xfe{\0}\0"): True, ("documento", b"{}"): True}
                for (che, corpo), ok in ammesse.items():
                    r = self.fa(tipo, esito, (de if che == "documento" else rn)(corpo))
                    atteso = ESITI_ATTESI[esito, che]
                    if (tipo, esito, che) == ("dds_eudr", "positivo", "documento"):        # l'XML o il PDF di una DDS: un numero non confermato
                        atteso = "numero_dichiarato_non_confermato"
                    self.assertEqual(r, atteso if ok else None, (tipo, esito, che, corpo[:80]))
                    visti.add(r)
                    if che == "documento":                                 # un documento non diventa una ricevuta, né il contrario
                        self.assertIsNone(self.fa(tipo, esito, rn(corpo)), corpo[:40])
                    else:
                        self.assertIsNone(self.fa(tipo, esito, de(corpo)), corpo[:40])
                self.assertEqual(self.fa(tipo, esito), ESITI_ATTESI[esito, None])
                self.assertIsNone(self.fa(tipo, esito, de(b"")))
                visti.add(self.fa(tipo, esito))
        # ogni esito della lista chiusa è uscito, salvo i tre che vogliono una risposta (test_risposta_e_scheda)
        self.assertEqual(visti, {*F.PER_TIPO, None} - {"mancante", *F.CON_RISPOSTA.values()})

    def test_ogni_alterazione_di_una_ricevuta(self):
        """Generativo: tutti i tipi di attestazione × ogni alterazione di quattro ricevute × i due tipi dichiarabili. Mai
        accettata, né come ricevuta né come documento esterno. Sul codice di prima, che indovinava il tipo dal contenuto,
        una scheda in UTF-16 o tagliata prima del nome del formato passava sotto dds_eudr, documento e protocollo_legalita."""
        casi = 0
        for base, casa in ((ricevuta(), "white_list"), (ricevuta(trovata=False), "white_list"), (SCHEDA, "dds_eudr"), (risposta(), None)):
            if casa:
                self.assertEqual(self.fa(casa, "negativo", rn(base)), "negativo_dichiarato")    # controllo: intera passa
            for nome, corpo in alterate(base):
                if corpo == base:
                    self.fail(nome)
                for tipo in R.TIPI_ATTESTAZIONE:
                    for dichiarato in (rn, de):
                        # `crea` e `verifica` rifanno lo stesso _costruisci: il giro lungo da `fa` è nella tabella intera
                        a = {"tipo": tipo, "esito": "positivo_dichiarato", "seq": 2, "fonte_sha256": "a" * 64,
                             "dichiarato_il": "2026-12-01T00:00:00Z"}
                        t, c = dichiarato(corpo)
                        casi += 1
                        try:
                            o = (F._ricevuta if t == F.RICEVUTA else F._documento)(c, "prova")
                            r = F._esito(a, t, o)
                        except F.FascicoloNonValido:
                            continue
                        self.fail(f"{tipo}, {t}, {nome}: {r}")
        self.assertGreater(casi, 15000)

    def test_tipi_inventati(self):
        self.assertEqual(self.fa("documento", "positivo", de(PDF)), "positivo_dichiarato")       # controllo
        reg = catena([EVENTI[0], att("documento", PDF_H)])
        for tipo in ("ricevuta_inventata", "", None, [], "Documento_esterno", "allegata", "solo_impronta"):
            with self.assertRaisesRegex(F.FascicoloNonValido, "tipo", msg=tipo):
                F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [(tipo, PDF)])
            f = json.loads(F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [de(PDF)]))
            f["prove"][PDF_H]["tipo"] = tipo
            with self.assertRaisesRegex(F.FascicoloNonValido, "tipo", msg=tipo):
                F.verifica(canonical_json_jcs(f))
        for prova in (PDF, (F.DOCUMENTO,), (F.DOCUMENTO, PDF, 1), [F.DOCUMENTO, PDF], None, (F.DOCUMENTO, "testo")):
            with self.assertRaises(F.FascicoloNonValido, msg=prova):
                F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", [prova])
        for k, v in (("tipo", "certificazione_inventata"), ("dichiarante", "Mario Rossi"), ("dichiarante", None),
                     ("esito", "positivo_con_scheda"), ("esito", "positivo_dichiarato")):
            storto = catena([EVENTI[0], dict(att("documento", PDF_H), **{k: v})])                 # hash giusti, valore fuori lista
            with self.assertRaisesRegex(F.FascicoloNonValido, "registro", msg=(k, v)):
                F.crea(storto, "PIVA_IT", PIVA, "2026-12-02")
            f = json.loads(F.crea(reg, "PIVA_IT", PIVA, "2026-12-02"))
            f["eventi"] = [json.loads(x) for x in storto.splitlines()]
            f["registro"] = {"sha256": hashlib.sha256(storto).hexdigest(), "eventi": 2, "ultimo_hash": f["eventi"][1]["hash"]}
            with self.assertRaisesRegex(F.FascicoloNonValido, "eventi", msg=(k, v)):
                F.verifica(canonical_json_jcs(f))
        inventata = canonical_json_jcs({"formato": SCHEDA_FORMATO.replace("conservazione", "inventata"), "x": 1})
        self.assertIsNone(self.fa("documento", "positivo", rn(inventata)))
        for formato in ([], {}, None, 1):                      # non un testo: rifiuto, mai TypeError
            self.assertIsNone(self.fa("documento", "positivo", rn(canonical_json_jcs({"formato": formato}))), formato)

    def test_json_rotto_di_altri_ammesso(self):
        """un file di altri che non è JSON intero si conserva: conta solo se comincia come una nostra ricevuta"""
        for corpo, ok in ((b'{"pippo', True), (b'{"pippo":1} e altro', True), (b'{"esit":1} e altro', True), (b'{"es', False), (b'{"esito":1} e altro', False)):
            self.assertEqual(self.fa("documento", "positivo", de(corpo)), "positivo_dichiarato" if ok else None, corpo)
        for corpo, ok in ((b'{"data":1}\n{"data":2}\n', True), (b'{"stato":', True), (b'{"avvertenza":"La ris', False), (risposta()[:40], False)):
            self.assertEqual(self.fa("documento", "positivo", de(corpo)), "positivo_dichiarato" if ok else None, corpo)

    def test_risposta_e_scheda(self):
        """Il numero di una DDS: senza risposta del sistema UE mai «positivo»; con la risposta, ciò che la risposta dice."""
        def per_tipo(tipi, prove, esito="positivo"):
            reg = catena([EVENTI[0], *(att(t, hashlib.sha256(c).hexdigest(), esito) for t, c in tipi)])
            f = F.verifica(F.crea(reg, "PIVA_IT", PIVA, "2026-12-02", prove), reg)
            return f["per_tipo"][tipi[0][0]], [a["risposta"] for a in f["attestazioni"]]
        semplice = canonical_json_jcs(conserva.scheda("dichiarazione_semplificata", b"<x/>", "2026-11-15", "26BE7XTVCZAQ2S"))
        for tipo in ("dds_eudr", "documento"):
            for scheda in (SCHEDA, semplice):
                self.assertEqual(per_tipo([(tipo, scheda)], [rn(scheda)]), ("numero_dichiarato_non_confermato", [None]))
                for result, status, atteso in (("EXISTING_USABLE", "AVAILABLE", "positivo_con_risposta"),
                                               ("EXISTING_NON_USABLE", "WITHDRAWN", "numero_non_utilizzabile"),
                                               ("NON_EXISTENT", None, "numero_inesistente")):
                    if scheda is semplice and status is None:
                        continue                                # senza numero di verifica in scheda è un rifiuto (RISPOSTA_TRACES.md §3)
                    r = risposta(scheda, result, status)
                    h = hashlib.sha256(r).hexdigest()
                    self.assertEqual(per_tipo([(tipo, scheda)], [rn(scheda), rn(r)]), (atteso, [h]))
                    self.assertEqual(per_tipo([(tipo, scheda)], [rn(r), rn(scheda)], "negativo"), ("negativo_dichiarato", [h]))
        due = [("dds_eudr", SCHEDA), ("dds_eudr", semplice)]                                 # la risposta dell'una non copre l'altra
        self.assertEqual(per_tipo(due, [rn(SCHEDA), rn(risposta()), rn(semplice)])[0], "numero_dichiarato_non_confermato")
        self.assertEqual(per_tipo(due, [rn(SCHEDA), rn(risposta()), rn(semplice), rn(risposta(semplice))])[0], "positivo_con_risposta")
        inesistente = risposta(result="NON_EXISTENT", status=None)
        self.assertEqual(per_tipo(due, [rn(SCHEDA), rn(inesistente), rn(semplice), rn(risposta(semplice))])[0], "numero_inesistente")
        for motivo, tipi, prove in (
                ("due risposte", due[:1], [rn(SCHEDA), rn(risposta()), rn(inesistente)]),
                ("scheda che non è allegata", due[:1], [rn(risposta())]),
                ("scheda che non è allegata", due[:1], [rn(SCHEDA), rn(risposta(semplice))]),
                ("non è la fonte di un'attestazione", [("dds_eudr", risposta())], [rn(risposta())]),
                ("nomina il formato", [("dds_eudr", risposta())], [de(risposta())])):
            with self.assertRaisesRegex(F.FascicoloNonValido, motivo):
                per_tipo(tipi, prove)
        # una ricevuta scritta a mano che non va con la scheda: numero di un'altra, verifica che la scheda non ha
        for cambia, motivo in (({"riferimento": "26BEZZZZZZZZZZ"}, "riferimento"), ({"verifica": "non_in_scheda"}, "verifica"),
                               ({"data": "2026-11-01T00:00:00Z"}, "prima della presentazione"), ({"esito": "inesistente"}, "non vanno insieme")):
            storta = canonical_json_jcs(dict(json.loads(risposta()), **cambia))
            with self.assertRaisesRegex(F.FascicoloNonValido, motivo):
                per_tipo(due[:1], [rn(SCHEDA), rn(storta)])

    def test_formato_di_prima(self):
        f = json.loads(nuovo())
        f["formato"] = "originwitness-fascicolo/0.2"
        with self.assertRaisesRegex(F.FascicoloNonValido, "con la versione 0.2.0"):
            F.verifica(canonical_json_jcs(f))

    def test_il_piu_debole_e_la_negativa(self):
        doc = [att("documento", hashlib.sha256(c).hexdigest(), e) for c, e in ((SENZA_NUMERO, "positivo"), (PDF, "positivo"), (b"n", "negativo"))]

        def per_tipo(eventi, prove):
            return F.verifica(F.crea(catena([EVENTI[0], *eventi]), "PIVA_IT", PIVA, "2026-12-02", prove))["per_tipo"]["documento"]
        self.assertEqual(per_tipo(doc[:1], [rn(SENZA_NUMERO)]), "positivo_con_scheda")
        self.assertEqual(per_tipo(doc[:2], [rn(SENZA_NUMERO), de(PDF)]), "positivo_dichiarato")
        self.assertEqual(per_tipo(doc[:2], [rn(SENZA_NUMERO)]), "non_documentato")             # la prova dell'una non copre l'altra
        self.assertEqual(per_tipo(doc, [rn(SENZA_NUMERO), de(PDF)]), "negativo_non_documentato")
        self.assertEqual(per_tipo(doc, [de(b"n")]), "negativo_dichiarato")
        self.assertEqual(per_tipo([*doc, att("documento", "b" * 64, "negativo")], [de(b"n")]), "negativo_dichiarato")
        self.assertEqual(per_tipo([], []), "mancante")

    def test_chi_dichiara_e_quando(self):
        f = F.verifica(nuovo())
        a = f["attestazioni"][2]
        self.assertEqual((a["prova"], a["dichiarante"], a["dichiarato_il"]), (F.DOCUMENTO, "operatore", "2026-11-30T10:00:06Z"))
        # una ricevuta dichiarata dopo che l'attestazione la cita non può averla retta (2026-11-30T10:00:02Z)
        for il, esito in (("2026-11-30T10:00:02Z", "positivo_dichiarato"), ("2026-11-30T10:00:03Z", None)):
            r = canonical_json_jcs(W.ricevuta(URL, b"%PDF", "2026-11-30T10:00:00Z", {}, None, "iscritti", PIVA, CHIAVE, True, "revisore", il))
            self.assertEqual(self.fa("white_list", "positivo", rn(r)), esito, il)


class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026 (privacy): chi verifica da fuori riceve il «controllo» della partita IVA, mai la chiave
    dell'operatore (con la chiave proverebbe tutte le partite IVA e leggerebbe ogni altra impronta)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        for n in os.listdir(self.d):
            os.remove(os.path.join(self.d, n))
        os.rmdir(self.d)

    def test_controllo_al_posto_della_chiave(self):
        f = nuovo()
        controllo = W.chiave_di_controllo(PIVA, CHIAVE)
        self.assertEqual(F.verifica(f, controllo=controllo)["impresa"]["valore"], PIVA)
        altra = "00123456782"
        for cattivo in (W.chiave_di_controllo(altra, CHIAVE), W.chiave_di_controllo(PIVA, bytes(32)), "x", "0" * 64):
            with self.assertRaises(F.FascicoloNonValido, msg=cattivo):
                F.verifica(f, controllo=cattivo)
        with self.assertRaisesRegex(F.FascicoloNonValido, "non tutti e due"):
            F.verifica(f, chiave=CHIAVE, controllo=controllo)

    def test_riga_di_comando_controllo(self):
        k, c, fa = (os.path.join(self.d, n) for n in ("k.bin", "controllo.txt", "f.json"))
        with open(k, "wb", opener=privato) as fh:
            fh.write(CHIAVE)
        with open(fa, "wb") as fh:
            fh.write(nuovo())
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(esegui(["controllo", "--impresa", f"PIVA_IT:{PIVA}", "--chiave-file", k, "--uscita", c], out=out, err=err), 0)
        with open(c) as fh:
            self.assertEqual(fh.read(), W.chiave_di_controllo(PIVA, CHIAVE) + "\n")
        if os.name != "nt":
            self.assertEqual(os.stat(c).st_mode & 0o777, 0o600)
        self.assertNotIn(W.chiave_di_controllo(PIVA, CHIAVE), out.getvalue())           # il controllo non va a schermo
        for argv in (["controllo", "--impresa", f"PIVA_IT:{PIVA}", "--chiave-file", k, "--uscita", c],     # mai sopra un file
                     ["controllo", "--impresa", "LEI:" + "5" * 20, "--chiave-file", k, "--uscita", c + "2"],
                     ["controllo", "--impresa", "PIVA_IT:123", "--chiave-file", k, "--uscita", c + "2"],
                     ["controllo", "--impresa", f"PIVA_IT:{PIVA}", "--chiave-file", c + "manca", "--uscita", c + "2"]):
            self.assertEqual(esegui(argv, out=io.StringIO(), err=io.StringIO()), 2, argv)
        grande = os.path.join(self.d, "grande.bin")
        with open(grande, "wb", opener=privato) as fh:
            fh.write(b"k" * 4097)
        for argv in (["controllo"], ["controllo", "--impresa", f"PIVA_IT:{PIVA}", "--chiave-file", k],
                     ["controllo", "--impresa", f"PIVA_IT:{PIVA}", "--uscita", c + "2"], ["controllo", "--chiave-file", k, "--uscita", c + "2"],
                     ["controllo", "--impresa", f"ALTRO:{PIVA}", "--chiave-file", k, "--uscita", c + "2"],
                     ["controllo", "--impresa", f"PIVA_IT:{PIVA}", "--chiave-file", grande, "--uscita", c + "2"]):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(esegui(argv, out=io.StringIO(), err=io.StringIO()), 2, argv)
        self.assertFalse(os.path.exists(c + "2"))
        out = io.StringIO()
        self.assertEqual(esegui(["verifica", fa], out=out, err=io.StringIO()), 0)
        self.assertEqual(json.loads(out.getvalue())["partita_iva"], "non_confrontata")
        self.assertEqual(esegui(["verifica", fa, "--controllo-file", grande], out=io.StringIO(), err=io.StringIO()), 2)
        out = io.StringIO()
        self.assertEqual(esegui(["verifica", fa, "--controllo-file", c], out=out, err=io.StringIO()), 0)
        self.assertEqual(json.loads(out.getvalue())["partita_iva"], "confrontata")
        with open(fa + "2", "wb") as fh:                         # senza ricevute white list non c'è niente da confrontare
            fh.write(nuovo(prove=(rn(SCHEDA), de(PDF))))
        out = io.StringIO()
        self.assertEqual(esegui(["verifica", fa + "2", "--controllo-file", c], out=out, err=io.StringIO()), 0)
        self.assertEqual(json.loads(out.getvalue())["partita_iva"], "nessuna_ricevuta")
        with open(c + "3", "w", opener=privato) as fh:
            fh.write(W.chiave_di_controllo("00123456782", CHIAVE) + "\n")
        out = io.StringIO()
        self.assertEqual(esegui(["verifica", fa, "--controllo-file", c + "3"], out=out, err=io.StringIO()), 1)
        self.assertEqual(json.loads(out.getvalue())["esito"], "non_valido")


if __name__ == "__main__":
    unittest.main()
