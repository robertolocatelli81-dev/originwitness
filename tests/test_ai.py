"""Test di ai/ (originwitness/ai/AI.md): catalogo chiuso, proposte marcate con un client finto (nessuna chiamata vera), ingressi
sensibili rifiutati, e la regola «mai nelle prove»: nessun modulo fuori da ai/ lo importa."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import ast, copy, io, json, os, shutil, sys, tempfile, unittest
from types import SimpleNamespace

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE = os.path.join(QUI, "..")
sys.path.insert(0, RADICE)
from originwitness.ai import proponi as P, spiega as S  # noqa: E402


class Finto:
    """Un client con la stessa forma di anthropic.Anthropic().beta.messages.create; registra la richiesta."""
    def __init__(self, testo, stop="end_turn"):
        self.richieste, self.testo, self.stop = [], testo, stop
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._crea))

    def _crea(self, **k):
        self.richieste.append(k)
        return SimpleNamespace(stop_reason=self.stop, model=k["model"],
                               content=[SimpleNamespace(type="thinking", thinking=""),
                                        SimpleNamespace(type="text", text=self.testo)])


class Catalogo(unittest.TestCase):
    def test_spiega(self):
        r = S.spiega("white_list.assente_dichiarata", "en")
        self.assertEqual((r["stato"], r["lingua"]), ("proposta", "en"))
        self.assertIn("declares", r["testo"])
        for codice, lingua, motivo in (("non.esiste", "it", "non nel catalogo"), ("white_list.assente_dichiarata", "de", "lingua"),
                                       ([], "it", "non nel catalogo"), ("white_list.assente_dichiarata", None, "lingua"),
                                       ("white_list.assente_dichiarata", [], "lingua")):
            with self.assertRaisesRegex(S.CatalogoNonValido, motivo):
                S.spiega(codice, lingua)

    def test_ogni_esito_ha_la_sua_voce(self):
        from originwitness import fascicolo
        from originwitness.legalita import white_list
        for prefisso, esiti in (("white_list.", white_list.STATI), ("per_tipo.", fascicolo.PER_TIPO)):
            self.assertEqual({k for k in S.carica()["voci"] if k.startswith(prefisso)}, {prefisso + e for e in esiti})

    def test_catalogo_chiuso(self):
        vero = S.carica()
        for k in ("white_list.iscritta_dichiarata",):
            casi = [dict(vero["voci"][k], stato="approvato"),                       # approvato senza nome
                    dict(vero["voci"][k], approvato_da="Roberto Locatelli"),         # nome senza approvazione
                    dict(vero["voci"][k], testi={"en": "x"}),                        # manca l'italiano
                    dict(vero["voci"][k], testi={"it": "x" * 401}),
                    dict(vero["voci"][k], testi={"ITA": "x"}), dict(vero["voci"][k], altro=1),
                    dict(vero["voci"][k], stato="approvato", approvato_da="  ")]            # nome vuoto
            for v in casi:
                c = copy.deepcopy(vero)
                c["voci"][k] = v
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
                    json.dump(c, fh)
                try:
                    with self.assertRaises(S.CatalogoNonValido, msg=v):
                        S.carica(fh.name)
                finally:
                    os.remove(fh.name)
        approvata = copy.deepcopy(vero)
        approvata["voci"]["white_list.iscritta_dichiarata"].update(stato="approvato", approvato_da="Roberto Locatelli")
        self.assertEqual(S.spiega("white_list.iscritta_dichiarata", catalogo=approvata)["stato"], "approvato")


MODELLO = "modello-di-prova"            # un nome finto: il progetto non ne ha uno predefinito


class Proposte(unittest.TestCase):
    def setUp(self):
        self.prima = os.environ.get("ORIGINWITNESS_AI_MODELLO")
        os.environ["ORIGINWITNESS_AI_MODELLO"] = MODELLO

    def tearDown(self):
        os.environ.pop("ORIGINWITNESS_AI_MODELLO", None)
        if self.prima is not None:
            os.environ["ORIGINWITNESS_AI_MODELLO"] = self.prima

    def test_senza_modello_niente_parte(self):
        for valore in (None, "", "due parole", "x" * 101, "-x"):
            os.environ.pop("ORIGINWITNESS_AI_MODELLO", None)
            if valore is not None:
                os.environ["ORIGINWITNESS_AI_MODELLO"] = valore
            f = Finto("{}")
            with self.assertRaisesRegex(P.ProposteNonValide, "ORIGINWITNESS_AI_MODELLO", msg=valore):
                P.chiedi("casi", "regola", f)
            self.assertEqual(f.richieste, [], valore)
            err = io.StringIO()
            self.assertEqual(P.esegui(["traduzioni", "--lingua", "de"], f, io.StringIO(), err), 2, valore)
            self.assertIn("ORIGINWITNESS_AI_MODELLO", err.getvalue())
        self.assertFalse(hasattr(P, "MODELLO"))                                      # nessun nome di modello nel codice
        for nome in ("originwitness/ai/proponi.py", "originwitness/ai/AI.md", "README.md"):
            with open(os.path.join(RADICE, nome), encoding="utf-8") as fh:
                testo = fh.read().lower()
            for parola in ("claude", "opus", "sonnet", "haiku", "gpt-", "gemini"):
                self.assertNotIn(parola, testo, (nome, parola))

    def test_correzione_solo_l_uscita_della_sorveglianza(self):
        """Qualunque file del disco partiva verso il modello, se il filtro dei dati sensibili non lo riconosceva."""
        sys.path.insert(0, os.path.join(RADICE, "norme"))
        import sorveglia
        vera = "\n".join(sorveglia.differenze({"eudr": {"amends": []}, "j": 1}, {"eudr": {"amends": ["32027R0001"]}})) + "\n"
        conto = "3 fonti lette su 3, 2 cambiate\n"
        f = Finto(json.dumps({"fonti": [], "file_da_rivedere": [], "nota": ""}))
        d, vecchia = tempfile.mkdtemp(), P.PROPOSTE
        P.PROPOSTE = os.path.join(d, "proposte")
        try:
            for i, (testo, rc) in enumerate(((vera, 0), (vera + conto, 0), (vera.replace("\n", "\r\n"), 0), (conto, 2), ("", 2),
                                             ("appunti riservati della riunione\n", 2), (vera + "altro testo\n", 2),
                                             ("altro\n" + vera, 2), (vera + conto + "coda", 2), (vera.replace("  ora:", "ora:"), 2))):
                p = os.path.join(d, f"{i}.txt")
                with open(p, "w", encoding="utf-8", newline="") as fh:
                    fh.write(testo)
                shutil.rmtree(P.PROPOSTE, ignore_errors=True)
                self.assertEqual(P.esegui(["correzione", "--diff", p], f, io.StringIO(), io.StringIO()), rc, repr(testo))
            self.assertEqual(len(f.richieste), 3)
        finally:
            P.PROPOSTE = vecchia
            shutil.rmtree(d)

    def test_solo_specifiche_del_pacchetto_e_segreti(self):
        f = Finto(json.dumps({"casi": []}))
        d = tempfile.mkdtemp()
        try:
            fuori = os.path.join(d, "fuori.md")
            with open(fuori, "w", encoding="utf-8") as fh:
                fh.write("# una specifica fuori dal pacchetto")
            non_md = os.path.join(RADICE, "originwitness", "ai", "catalogo.json")
            binario = os.path.join(d, "diff.txt")
            with open(binario, "wb") as fh:
                fh.write(b"\xff\xfe non UTF-8")
            for argv in (["casi", "--spec", fuori], ["casi", "--spec", non_md],
                         ["casi", "--spec", os.path.join(RADICE, "originwitness", "ai", "..", "..", "README.md")],
                         ["correzione", "--diff", binario]):
                self.assertEqual(P.esegui(argv, f, io.StringIO(), io.StringIO()), 2, argv)
            self.assertEqual(f.richieste, [])
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)
        for testo in ("-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXk=", "password = tr0ub4dor&3xyz",
                      "API_" + "KEY: " + "abcdefgh" + "12345678"):      # a pezzi: è un segreto finto, non per gitleaks
            with self.assertRaises(P.ProposteNonValide, msg=testo[:20]):
                P.chiedi("casi", testo, f)
        self.assertEqual(f.richieste, [])
        vecchia, P.PROPOSTE = P.PROPOSTE, tempfile.mkdtemp()                           # una specifica vera parte
        try:
            self.assertEqual(P.esegui(["casi", "--spec", os.path.join(RADICE, "originwitness", "ai", "AI.md")], f,
                                      io.StringIO(), io.StringIO()), 0)
            self.assertEqual(len(f.richieste), 1)
        finally:
            for n in os.listdir(P.PROPOSTE):
                os.remove(os.path.join(P.PROPOSTE, n))
            os.rmdir(P.PROPOSTE)
            P.PROPOSTE = vecchia

    def test_proposta_marcata_e_richiesta_giusta(self):
        f = Finto(json.dumps({"casi": [{"descrizione": "d", "ingresso": "i", "esito_atteso": "e", "regola_citata": "r"}]}))
        contenuto, modello = P.chiedi("casi", "# Specifica\nUna regola.", f)
        k = f.richieste[0]
        self.assertEqual((k["model"], k["fallbacks"], k["betas"]), (MODELLO, "default",
                                                                   ["server-side-fallback-2026-07-01"]))
        self.assertEqual(k["output_config"]["format"]["schema"], P.SCHEMI["casi"])
        self.assertNotIn("thinking", k)
        d = tempfile.mkdtemp()
        try:
            percorso = P.salva("casi", "# Specifica", contenuto, modello, cartella=d)
            corpo = json.load(open(percorso, encoding="utf-8"))
            self.assertEqual((corpo["marcatura"], corpo["modello"], corpo["contenuto"]), (P.MARCATURA, modello, contenuto))
            with self.assertRaises(FileExistsError):                                 # mai sopra una proposta
                P.salva("casi", "# Specifica", contenuto, modello, cartella=d,
                        adesso=__import__("datetime").datetime.strptime(os.path.basename(percorso)[:18],
                                                                        "%Y-%m-%dT%H%M%SZ"))
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)

    def test_ingressi_sensibili_e_risposte_cattive(self):
        for testo in ("scrivi a mario.rossi@example.com", "CF RSSMRA80A01H501U", "P.IVA 00123456782",
                      "IBAN IT60X0542811101000000123456", "", "x" * (P.MAX_INGRESSO + 1)):
            f = Finto("{}")
            with self.assertRaises(P.ProposteNonValide, msg=testo[:30]):
                P.chiedi("casi", testo, f)
            self.assertEqual(f.richieste, [])                                         # niente esce
        for finto in (Finto("{}", stop="refusal"), Finto("{}", stop="max_tokens"), Finto("non json")):
            with self.assertRaises(P.ProposteNonValide):
                P.chiedi("casi", "regola", finto)

    def test_modello_locale(self):
        """ORIGINWITNESS_AI_LOCALE: solo questo computer, mai il servizio in rete, e la risposta ha la forma chiesta o non c'è"""
        import http.server
        import threading
        from unittest import mock
        buono = {"casi": [{"descrizione": "d", "ingresso": "i", "esito_atteso": "e", "regola_citata": "r"}]}

        def risposta(testo=json.dumps(buono), fine="stop"):
            return json.dumps({"choices": [{"finish_reason": fine, "message": {"content": testo}}]}).encode()
        visti, casi = [], []

        class Gestore(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                visti.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                stato, corpo, testate = casi[-1]
                self.send_response(stato)
                for k, v in {"Content-Length": str(len(corpo)), **testate}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):                                  # un rinvio seguito si vedrebbe qui
                visti.append((self.path, None))

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), Gestore)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        qui = f"http://127.0.0.1:{srv.server_port}"
        # un proxy che non esiste: se fosse usato la chiamata fallirebbe
        with mock.patch.dict(os.environ, {"ORIGINWITNESS_AI_LOCALE": qui, "http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
            casi.append((200, risposta(), {}))
            self.assertEqual(P.chiedi("casi", "regola"), (buono, MODELLO + " (locale)"))
            percorso, corpo = visti[0]
            self.assertEqual((percorso, corpo["model"], corpo["response_format"]["json_schema"]["schema"]),
                             ("/v1/chat/completions", MODELLO, P.SCHEMI["casi"]))
            self.assertIn("regola", corpo["messages"][1]["content"])
            self.assertIs(corpo["stream"], False)                # una risposta a pezzi non sarebbe il JSON che qui si legge
            for caso in ((200, risposta(fine="length"), {}), (200, risposta("non json"), {}), (200, risposta(None), {}),
                         (200, risposta("null"), {}), (200, risposta("{}"), {}), (200, risposta(json.dumps(dict(buono, altro=1))), {}),
                         (200, risposta('{"casi":[{"descrizione":1}]}'), {}), (200, risposta(json.dumps({"casi": [dict(buono["casi"][0], ingresso=1)]})), {}),
                         (200, risposta(json.dumps({"casi": [dict(buono["casi"][0], ingresso=None)]})), {}),
                         (200, risposta(json.dumps({"casi": [dict(buono["casi"][0], ingresso=["i"])]})), {}),
                         (200, risposta(json.dumps({"casi": buono["casi"][0]})), {}), (200, risposta(json.dumps({"casi": "x"})), {}),
                         (200, risposta('{"casi":[null]}'), {}),
                         (200, b"null", {}), (200, b"[]", {}), (200, b"", {}), (200, b'{"choices":[]}', {}), (500, risposta(), {}),
                         (302, b"", {"Location": qui + "/altrove"}), (200, risposta(), {"Content-Length": str(len(risposta()) + 9)})):
                casi.append(caso)
                with self.assertRaises(P.ProposteNonValide, msg=caso):
                    P.chiedi("casi", "regola")
            self.assertEqual({p for p, _ in visti}, {"/v1/chat/completions"})
            casi.append((200, risposta(), {}))
            with mock.patch.object(P, "MAX_RISPOSTA", len(risposta()) - 1), self.assertRaisesRegex(P.ProposteNonValide, "lunga"):
                P.chiedi("casi", "regola")
            fatte = len(visti)
            with self.assertRaises(P.ProposteNonValide):
                P.chiedi("casi", "scrivi a mario.rossi@example.com")              # il filtro vale anche in locale
            for altro in ("", "http://localhost:11434", "http://127.0.0.1", "https://127.0.0.1:1", "http://127.0.0.1:1/x", qui + "\n",
                          "http://127.0.0.1:80@altrove", "http://127.0.0.1.example.com:80", "http://192.0.2.2:11434"):
                with mock.patch.dict(os.environ, {"ORIGINWITNESS_AI_LOCALE": altro}), self.assertRaisesRegex(P.ProposteNonValide, "LOCALE"):
                    P.chiedi("casi", "regola")
            with mock.patch.dict(os.environ, {"ORIGINWITNESS_AI_LOCALE": "http://127.0.0.1:99999"}), self.assertRaises(P.ProposteNonValide):
                P.chiedi("casi", "regola")
            self.assertEqual(len(visti), fatte)

    def test_riga_di_comando(self):
        f = Finto(json.dumps({"voci": [{"codice": "white_list.assente_dichiarata", "testo": "Nicht in der Liste."}]}))
        vecchia = P.PROPOSTE
        d = tempfile.mkdtemp()
        P.PROPOSTE = d
        try:
            import contextlib
            out = io.StringIO()
            # salva() prende la cartella al momento della chiamata
            with contextlib.redirect_stderr(io.StringIO()):
                rc = P.esegui(["traduzioni", "--lingua", "de"], f, out, io.StringIO())
            self.assertEqual(rc, 0)
            self.assertIn("Lingua: de", f.richieste[0]["messages"][0]["content"])
            prima = len(f.richieste)
            for lg in ("it", "IT", "deu", "d1"):                                     # niente parte verso il modello
                self.assertEqual(P.esegui(["traduzioni", "--lingua", lg], f, io.StringIO(), io.StringIO()), 2, lg)
            self.assertEqual(len(f.richieste), prima)
            self.assertEqual(P.esegui(["casi", "--spec", os.path.join(d, "manca.md")], f, io.StringIO(), io.StringIO()), 2)
        finally:
            P.PROPOSTE = vecchia
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)


class MaiNelleProve(unittest.TestCase):
    def test_nessun_modulo_importa_ai(self):
        trovati = []
        for cartella, sotto, file in os.walk(RADICE):
            sotto[:] = [s for s in sotto if s not in (".git", "__pycache__", "ai", "tests", "_nucleo")]
            for n in file:
                if n.endswith(".py"):
                    p = os.path.join(cartella, n)
                    for nodo in ast.walk(ast.parse(open(p, encoding="utf-8").read())):
                        nomi = [a.name for a in nodo.names] if isinstance(nodo, ast.Import) else \
                            [nodo.module or ""] + [f"{nodo.module or ''}.{a.name}".lstrip(".") for a in nodo.names] \
                            if isinstance(nodo, ast.ImportFrom) else []
                        if any(x in ("ai", "originwitness.ai") or x.startswith(("ai.", "originwitness.ai.")) for x in nomi):
                            trovati.append(p)
        self.assertEqual(trovati, [])
        self.assertGreater(sum(1 for _ in os.walk(RADICE)), 5)                         # il giro ha visto il progetto


if __name__ == "__main__":
    unittest.main()
