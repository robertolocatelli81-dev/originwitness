"""Test di originwitness/legalita/white_list.py. Le partite IVA sono inventate, con la cifra di controllo
giusta; i documenti letti sono byte sintetici."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import copy, hashlib, os, random, sys, unittest
from datetime import timedelta

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
from originwitness.legalita import white_list as W  # noqa: E402

ENTE = "99999995006"      # inventata, con la cifra di controllo
SPA = "00123456782"       # inventata: ha la forma di quella di una società per azioni
URL = "https://prefettura.interno.gov.it/sites/default/files/99/2026-11/elenco-iscritti.pdf"
GIORNO = timedelta(days=1)
CHIAVE = bytes(range(32))     # chiave di prova dell'operatore


def ric(letto_il="2026-11-30T10:00:00Z", elenco="iscritti", piva=ENTE, trovata=True, il=None, **cambi):
    r = W.ricevuta(URL, b"%PDF-1.4 sintetico", letto_il, {"etag": '"abc"'}, "2026-11-01", elenco, piva, CHIAVE,
                   trovata, *(() if trovata is None else ("operatore", il or letto_il)))
    r.update(cambi)
    return r


class Ricevuta(unittest.TestCase):
    def test_valida_e_impronta_stabile(self):
        r = ric()
        self.assertEqual(r["esito"], "iscritta_dichiarata")
        self.assertEqual(r["sha256"], hashlib.sha256(b"%PDF-1.4 sintetico").hexdigest())
        self.assertEqual(W.impronta(r), W.impronta(copy.deepcopy(r)))
        self.assertNotEqual(W.impronta(r), W.impronta(ric(trovata=False)))

    def test_esiti_per_elenco(self):
        self.assertEqual(ric(elenco="richiedenti")["esito"], "richiedente_dichiarata")
        self.assertEqual(ric(trovata=False)["esito"], "assente_dichiarata")
        with self.assertRaises(W.RicevutaNonValida):
            W.controlla(ric(esito="richiedente_dichiarata"))          # esito di un altro elenco
        with self.assertRaises(W.RicevutaNonValida):
            ric(elenco="neri")
        for v in ([], {}, ["iscritti"]):                    # non hashable: rifiuto, non TypeError
            with self.assertRaises(W.RicevutaNonValida, msg=v):
                W.controlla(dict(ric(), elenco=v))

    def test_url_solo_sito_delle_prefetture(self):
        for u in ("http://prefettura.interno.gov.it/x.pdf", "https://prefettura.interno.gov.it.esempio.org/x.pdf",
                  "https://utente@prefettura.interno.gov.it/x.pdf", "https://prefettura.interno.gov.it:8443/x.pdf",
                  "https://esempio.org/prefettura.interno.gov.it/x.pdf", "https://prefettura.interno.gov.it/a b.pdf",
                  "https://PREFETTURA.interno.gov.it/x.pdf", "", None, 5,
                  # fuori dalla lista dei siti istituzionali (WHITE_LIST.md 2.7), o non in https
                  "https://www.utgpotenza.it/_whitelist.php", "https://docs.google.com/spreadsheets/d/x/edit",
                  "http://whitelist.prefmi.it/elenco/elenco_iscritte.php", "https://prefmi.it/x",
                  "https://whitelist.prefmi.it.esempio.org/x", "https://prefettura.it/x"):
            with self.assertRaises(W.RicevutaNonValida, msg=repr(u)):
                W.controlla(ric(url=u))
        for u in ("https://whitelist.prefmi.it/elenco/elenco_iscritte.php", "https://www1.prefettura.it/biella/x.pdf"):
            self.assertEqual(W.controlla(ric(url=u))["url"], u)                 # controllo positivo

    def test_campi(self):
        casi = [("letto_il", "2026-11-30 10:00:00"), ("letto_il", "2026-02-30T10:00:00Z"), ("sha256", "A" * 64),
                ("sha256", "0" * 63), ("byte", 0), ("byte", True), ("byte", 1.0), ("http", {"server": "x"}),
                ("http", {"etag": ""}), ("http", {"etag": "a\nb"}), ("http", {"etag": "a\x7fb"}), ("http", []), ("aggiornato_al", "2026-12-01"),
                ("aggiornato_al", "2026-13-01"), ("piva_hmac", "A" * 64), ("piva_hmac", ENTE), ("formato", "altro"),
                ("elenco", None), ("esito", None)]
        for k, v in casi:
            with self.assertRaises(W.RicevutaNonValida, msg=f"{k}={v!r}"):
                W.controlla(ric(**{k: v}))

    def test_chiavi_ignote_o_mancanti_rifiutate_a_caso(self):
        rnd = random.Random(20261130)
        base = ric()
        for _ in range(400):
            r = copy.deepcopy(base)
            if rnd.random() < 0.5:
                r["".join(rnd.choice("abcdefghijklmnopqrstuvwxyz_") for _ in range(rnd.randint(1, 12)))] = rnd.choice(
                    [None, 1, "x", [], {}])
                if set(r) == W.CHIAVI:
                    continue
            else:
                del r[rnd.choice(sorted(r))]
            with self.assertRaises(W.RicevutaNonValida):
                W.controlla(r)
        for non in (None, [], "x", 1, b"{}"):
            with self.assertRaises(W.RicevutaNonValida):
                W.controlla(non)

    def test_corpo_vuoto_o_non_byte(self):
        for c in (b"", "testo", None):
            with self.assertRaises(W.RicevutaNonValida):
                W.ricevuta(URL, c, "2026-11-30T10:00:00Z", {}, None, "iscritti", ENTE, CHIAVE, True, "operatore", "2026-11-30T10:00:00Z")
        with self.assertRaises(W.RicevutaNonValida):
            W.ricevuta(URL, b"x", "2026-11-30T10:00:00Z", {}, None, "iscritti", ENTE, CHIAVE, 1, "operatore", "2026-11-30T10:00:00Z")
        for chi in (("operatore", None), (None, "2026-11-30T10:00:00Z")):            # chi dichiara, ma niente di letto
            with self.assertRaisesRegex(W.RicevutaNonValida, "solo con trovata"):
                W.ricevuta(URL, b"x", "2026-11-30T10:00:00Z", {}, None, "iscritti", ENTE, CHIAVE, None, *chi)

    def test_partita_iva_mai_in_chiaro(self):
        import json
        r = ric()
        self.assertNotIn(ENTE, json.dumps(r))
        self.assertEqual(r["piva_hmac"], W.impronta_piva(ENTE, CHIAVE))
        # vettore fisso dell'impronta a due livelli di base/impronte.py (HMAC-SHA-256 due volte, con l'etichetta)
        self.assertEqual(W.impronta_piva(ENTE, CHIAVE), "907af280a52a3958a9019a74c6a6cdd7d668b335537b0e5c004ddeed6c165758")
        self.assertNotEqual(W.impronta_piva(ENTE, CHIAVE), W.impronta_piva(ENTE, CHIAVE[:-1] + b"\xff"))
        self.assertNotEqual(W.impronta_piva(ENTE, CHIAVE), W.impronta_piva(SPA, CHIAVE))
        self.assertNotEqual(W.impronta_piva(ENTE, CHIAVE), hashlib.sha256(ENTE.encode()).hexdigest())
        for piva, chiave in (("99999995007", CHIAVE), (99999995006, CHIAVE), (ENTE, CHIAVE[:31]), (ENTE, "x" * 32),
                             (ENTE, None)):
            with self.assertRaises(W.RicevutaNonValida):
                W.impronta_piva(piva, chiave)


class Stato(unittest.TestCase):
    QUANDO = "2026-11-30T12:00:00Z"

    def test_iscritta_con_lettura_fresca(self):
        s, _, r = W.stato([ric()], ENTE, CHIAVE, self.QUANDO, GIORNO)
        self.assertEqual(s, "iscritta_dichiarata")
        self.assertIsNotNone(r)

    def test_lettura_vecchia_non_vale(self):
        s, motivo, r = W.stato([ric(letto_il="2026-11-20T10:00:00Z")], ENTE, CHIAVE, self.QUANDO, GIORNO)
        self.assertEqual((s, r), ("non_verificato", None))
        self.assertIn("freschezza", motivo)

    def test_lettura_dopo_la_data_non_conta(self):
        s, _, _ = W.stato([ric(letto_il="2026-12-01T10:00:00Z")], ENTE, CHIAVE, self.QUANDO, GIORNO)
        self.assertEqual(s, "non_verificato")

    def test_ultima_lettura_vince(self):
        letture = [ric(letto_il="2026-11-30T09:00:00Z"), ric(letto_il="2026-11-30T11:00:00Z", trovata=False)]
        self.assertEqual(W.stato(letture, ENTE, CHIAVE, self.QUANDO, GIORNO)[0], "assente_dichiarata")
        self.assertEqual(W.stato(list(reversed(letture)), ENTE, CHIAVE, self.QUANDO, GIORNO)[0], "assente_dichiarata")
        self.assertEqual(W.stato(letture, ENTE, CHIAVE, "2026-11-30T10:00:00Z", GIORNO)[0], "iscritta_dichiarata")

    def test_richiedente_e_assente(self):
        letture = [ric(trovata=False), ric(elenco="richiedenti")]
        self.assertEqual(W.stato(letture, ENTE, CHIAVE, self.QUANDO, GIORNO)[0], "richiedente_dichiarata")
        self.assertEqual(W.stato([ric(trovata=False)], ENTE, CHIAVE, self.QUANDO, GIORNO)[0], "assente_dichiarata")
        # solo l'elenco dei richiedenti letto, e lì non c'è: non si può dire «assente» dagli iscritti
        self.assertEqual(W.stato([ric(elenco="richiedenti", trovata=False)], ENTE, CHIAVE, self.QUANDO, GIORNO)[0],
                         "non_verificato")

    def test_altra_chiave_non_ritrova_l_impresa(self):
        self.assertEqual(W.stato([ric()], ENTE, b"k" * 32, self.QUANDO, GIORNO)[0], "non_verificato")

    def test_altra_impresa_non_conta(self):
        self.assertEqual(W.stato([ric(piva=SPA)], ENTE, CHIAVE, self.QUANDO, GIORNO)[0], "non_verificato")

    def test_scadenza(self):
        self.assertEqual(W.stato([ric()], ENTE, CHIAVE, self.QUANDO, GIORNO, scadenza="2026-11-29")[0], "non_verificato")
        self.assertEqual(W.stato([ric()], ENTE, CHIAVE, self.QUANDO, GIORNO, scadenza="2026-11-30")[0], "iscritta_dichiarata")

    def test_argomenti_chiusi(self):
        for kw in ({"piva": "123"}, {"chiave": b"corta"}, {"chiave": None}, {"quando": "2026-11-30"}, {"freschezza": 1}, {"freschezza": timedelta(0)},
                   {"scadenza": "30/11/2026"}):
            a = {"ricevute": [ric()], "piva": ENTE, "chiave": CHIAVE, "quando": self.QUANDO, "freschezza": GIORNO}
            a.update(kw)
            with self.assertRaises(ValueError, msg=repr(kw)):
                W.stato(**a)
        with self.assertRaises(W.RicevutaNonValida):
            W.stato([dict(ric(), extra=1)], ENTE, CHIAVE, self.QUANDO, GIORNO)

    def test_mai_iscritta_senza_lettura_fresca_generativo(self):
        rnd = random.Random(1130)
        for _ in range(300):
            n = rnd.randint(0, 6)
            letture = [ric(letto_il=f"2026-11-{rnd.randint(1, 30):02d}T{rnd.randint(0, 23):02d}:00:00Z",
                           elenco=rnd.choice(["iscritti", "richiedenti"]), piva=rnd.choice([ENTE, SPA]),
                           trovata=rnd.random() < 0.5) for _ in range(n)]
            s, _, r = W.stato(letture, ENTE, CHIAVE, self.QUANDO, GIORNO)
            if s in ("iscritta_dichiarata", "richiedente_dichiarata", "assente_dichiarata"):
                self.assertIsNotNone(r)
                self.assertEqual(r["piva_hmac"], W.impronta_piva(ENTE, CHIAVE))
                eta = W._istante(self.QUANDO, "") - W._istante(r["letto_il"], "")
                self.assertTrue(timedelta(0) <= eta <= GIORNO)
            else:
                self.assertIsNone(r)


class Revisione(unittest.TestCase):
    def test_url_e_byte_fuori_forma(self):
        buona = W.ricevuta("https://prefettura.interno.gov.it/x.pdf", b"%PDF", "2026-11-30T10:00:00Z", {}, None,
                           "iscritti", "00123456782", bytes(range(32)), True, "operatore", "2026-11-30T10:00:00Z")
        W.impronta(buona)
        for cambio in ({"url": "https://["}, {"url": "https://[::1]/x"}, {"byte": 2 ** 53}, {"byte": 10 ** 30}):
            with self.assertRaises(W.RicevutaNonValida, msg=cambio):
                W.impronta(dict(buona, **cambio))
        W.impronta(dict(buona, byte=2 ** 53 - 1))

    def test_stato_ai_due_lati_delle_soglie(self):
        k, piva = bytes(range(32)), "00123456782"
        r = W.ricevuta("https://prefettura.interno.gov.it/x.pdf", b"%PDF", "2026-11-30T10:00:00Z", {}, None, "iscritti",
                       piva, k, True, "operatore", "2026-11-30T10:00:00Z")
        un_secondo, un_giorno = timedelta(seconds=1), timedelta(days=1)
        self.assertEqual(W.stato([r], piva, k, "2026-11-30T10:00:00Z", un_secondo)[0], "iscritta_dichiarata")       # letta in quell'istante
        self.assertEqual(W.stato([r], piva, k, "2026-11-30T09:59:59Z", un_giorno)[:2], ("non_verificato", "nessuna lettura"))
        self.assertEqual(W.stato([r], piva, k, "2026-12-01T10:00:00Z", un_giorno)[0], "iscritta_dichiarata")        # età = freschezza
        self.assertEqual(W.stato([r], piva, k, "2026-12-01T10:00:01Z", un_giorno)[0], "non_verificato")
        dopo = W.ricevuta("https://prefettura.interno.gov.it/x.pdf", b"%PDF 2", "2026-11-30T12:00:00Z", {}, None,
                          "iscritti", piva, k, False, "operatore", "2026-11-30T12:00:00Z")
        for ordine in ([r, dopo], [dopo, r]):                                                             # vale la più recente
            self.assertEqual(W.stato(ordine, piva, k, "2026-11-30T13:00:00Z", un_giorno)[0], "assente_dichiarata")



class Sabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026 (sabotaggio e privacy)."""

    def test_impronta_a_due_livelli(self):
        import hmac
        # rifatta qui senza il modulo: controllo = HMAC(chiave, etichetta || "controllo" || NUL || piva)
        et = b"originwitness-white-list/piva/0.1\x00"
        controllo = hmac.new(CHIAVE, et + b"controllo\x00" + ENTE.encode(), hashlib.sha256).hexdigest()
        attesa = hmac.new(bytes.fromhex(controllo), et + ENTE.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(W.chiave_di_controllo(ENTE, CHIAVE), controllo)
        self.assertEqual(W.impronta_piva(ENTE, CHIAVE), attesa)
        self.assertEqual(attesa, "907af280a52a3958a9019a74c6a6cdd7d668b335537b0e5c004ddeed6c165758")
        # chi controlla riceve la partita IVA e il suo controllo, non la chiave: ricalcola l'impronta della ricevuta
        self.assertEqual(W.impronta_da_controllo(ENTE, controllo), ric()["piva_hmac"])
        # il controllo di una partita IVA non apre le altre, e non è la vecchia impronta a un livello
        self.assertNotEqual(W.impronta_da_controllo(SPA, controllo), W.impronta_piva(SPA, CHIAVE))
        self.assertNotEqual(W.chiave_di_controllo(SPA, CHIAVE), controllo)
        self.assertNotEqual(attesa, hmac.new(CHIAVE, et + ENTE.encode(), hashlib.sha256).hexdigest())
        for piva, c in ((ENTE, "x"), (ENTE, controllo.upper()), (ENTE, None), ("123", controllo), (ENTE, controllo[:-1])):
            with self.assertRaises(W.RicevutaNonValida, msg=(piva, c)):
                W.impronta_da_controllo(piva, c)
        for piva, k in ((ENTE, b"corta"), ("123", CHIAVE), (ENTE, "testo" * 8)):
            with self.assertRaises(W.RicevutaNonValida):
                W.chiave_di_controllo(piva, k)
        from originwitness.base import impronte                    # il modulo comune, chiamato da solo
        for k in (b"x" * 31, "x" * 32, None):
            with self.assertRaisesRegex(ValueError, "almeno 32", msg=k):
                impronte.controllo(k, et, b"dato")
        self.assertEqual(len(impronte.controllo(b"x" * 32, et, b"dato")), 64)
        for c in ("X" * 64, "a" * 63, "a" * 65, 5, None):
            with self.assertRaisesRegex(ValueError, "64 cifre", msg=c):
                impronte.da_controllo(c, et, b"dato")

    def test_stato_con_elenchi_di_indirizzi_diversi(self):
        quando = "2026-12-01T11:00:00Z"
        torino, cuneo = URL, URL.replace("/99/", "/12/")
        archivio = URL.replace("elenco-iscritti", "elenco-iscritti-2025")
        a = ric(letto_il="2026-12-01T10:00:00Z")                                  # iscritta a Torino
        b = ric(letto_il="2026-12-01T10:05:00Z", trovata=False, url=cuneo)        # assente nell'elenco di un'altra prefettura
        s, motivo, r = W.stato([a, b], ENTE, CHIAVE, quando, GIORNO)
        self.assertEqual((s, r, "discordanti" in motivo), ("non_verificato", None, True))   # prima: «assente»
        self.assertEqual(W.stato([a, b], ENTE, CHIAVE, quando, GIORNO, url=torino)[0], "iscritta_dichiarata")
        self.assertEqual(W.stato([a, b], ENTE, CHIAVE, quando, GIORNO, url=cuneo)[0], "assente_dichiarata")
        # tolta dall'elenco, poi letta una copia d'archivio dove c'era ancora: prima «iscritta»
        tolta = ric(letto_il="2026-12-01T10:06:00Z", trovata=False)
        vecchia = ric(letto_il="2026-12-01T10:07:00Z", url=archivio)
        self.assertEqual(W.stato([a, tolta, vecchia], ENTE, CHIAVE, quando, GIORNO)[0], "non_verificato")
        self.assertEqual(W.stato([a, tolta, vecchia], ENTE, CHIAVE, quando, GIORNO, url=torino)[0], "assente_dichiarata")
        # due indirizzi che dicono la stessa cosa non sono discordanti; uno solo: come prima
        s, _, r = W.stato([a, ric(letto_il="2026-12-01T10:07:00Z", url=cuneo), ric(letto_il="2026-12-01T10:03:00Z", url=archivio)],
                          ENTE, CHIAVE, quando, GIORNO)
        self.assertEqual((s, r["letto_il"], r["url"]), ("iscritta_dichiarata", "2026-12-01T10:07:00Z", cuneo))   # la più recente
        self.assertEqual(W.stato([a, tolta], ENTE, CHIAVE, quando, GIORNO)[0], "assente_dichiarata")
        # una lettura discordante ma non più fresca non conta
        self.assertEqual(W.stato([ric(letto_il="2026-11-20T10:00:00Z", trovata=False, url=cuneo), a], ENTE, CHIAVE, quando, GIORNO)[0],
                         "iscritta_dichiarata")
        for cattivo in ("http://prefettura.interno.gov.it/x", "https://altro.example/x", 3):
            with self.assertRaises(W.RicevutaNonValida, msg=cattivo):
                W.stato([a], ENTE, CHIAVE, quando, GIORNO, url=cattivo)

    def test_stesso_istante_l_ordine_non_decide(self):
        """29/12/2026: due ricevute dello stesso indirizzo e dello stesso secondo, una «iscritta» e una «assente»: vinceva
        la prima dell'elenco. Generativo: ogni permutazione dà lo stesso stato, e se discordano non c'è un esito."""
        import itertools
        quando, il = "2026-11-30T12:00:00Z", "2026-11-30T10:30:00Z"
        si, no, non_letta = ric(), ric(trovata=False), ric(trovata=None)
        altri_byte = dict(non_letta, sha256="0" * 64)
        attesi = [
            ((si, no), "non_verificato"), ((si, copy.deepcopy(si)), "iscritta_dichiarata"), ((no, no), "assente_dichiarata"),
            ((si, non_letta), "iscritta_dichiarata"),            # gli stessi byte, poi letti da una persona
            ((si, altri_byte), "non_verificato"),                # nello stesso secondo un altro documento, non letto
            ((si, no, non_letta), "non_verificato"), ((si, ric(il=il)), "iscritta_dichiarata"),
            ((non_letta, altri_byte), "non_verificato")]
        for letture, atteso in attesi:
            esiti = {W.stato(p, ENTE, CHIAVE, quando, GIORNO)[0] for p in itertools.permutations(letture)}
            usate = {str(W.stato(p, ENTE, CHIAVE, quando, GIORNO)) for p in itertools.permutations(letture)}
            self.assertEqual((esiti, len(usate)), ({atteso}, 1), letture)
        for minuto in range(31, 40):              # tra uguali si cita la dichiarazione più recente, qualunque sia la sua impronta
            tardi = ric(il=f"2026-11-30T10:{minuto}:00Z")
            for p in ((si, tardi), (tardi, si)):
                self.assertEqual(W.stato(p, ENTE, CHIAVE, quando, GIORNO)[2], tardi)
        s, motivo, usata = W.stato([si, no], ENTE, CHIAVE, quando, GIORNO)
        self.assertEqual((usata, "stesso istante" in motivo), (None, True))
        # una discordanza vecchia, dello stesso indirizzo, non conta più dopo una lettura nuova
        dopo = ric(letto_il="2026-11-30T11:00:00Z")
        self.assertEqual(W.stato([no, si, dopo], ENTE, CHIAVE, quando, GIORNO)[0], "iscritta_dichiarata")
        # iscritti discordanti: l'elenco dei richiedenti non li scavalca; richiedenti discordanti: contano solo se servono
        chiede, non_chiede = ric(elenco="richiedenti"), ric(elenco="richiedenti", trovata=False)
        self.assertEqual(W.stato([si, no, chiede], ENTE, CHIAVE, quando, GIORNO)[0], "non_verificato")
        self.assertEqual(W.stato([si, chiede, non_chiede], ENTE, CHIAVE, quando, GIORNO)[0], "iscritta_dichiarata")
        self.assertEqual(W.stato([no, chiede, non_chiede], ENTE, CHIAVE, quando, GIORNO)[0], "non_verificato")
        rnd = random.Random(20261229)
        for _ in range(200):
            letture = [ric(letto_il=f"2026-11-30T1{rnd.randint(0, 1)}:00:00Z", trovata=rnd.choice([True, False, None]),
                           elenco=rnd.choice(sorted(W.ELENCHI)), url=rnd.choice([URL, URL.replace("/99/", "/12/")]))
                       for _ in range(rnd.randint(2, 5))]
            stati = set()
            for _ in range(6):
                rnd.shuffle(letture)
                stati.add(str(W.stato(letture, ENTE, CHIAVE, quando, GIORNO)))
            self.assertEqual(len(stati), 1, letture)

    def test_dichiarata_da_una_persona(self):
        r = ric(il="2026-11-30T11:00:00Z")
        self.assertEqual(r["dichiarato"], {"ruolo": "operatore", "il": "2026-11-30T11:00:00Z"})
        s, motivo, _ = W.stato([r], ENTE, CHIAVE, "2026-11-30T12:00:00Z", GIORNO)
        self.assertEqual((s, "dichiarato da una persona (operatore)" in motivo), ("iscritta_dichiarata", True))
        self.assertIn("si dice aggiornato al " + r["aggiornato_al"], motivo)              # un elenco vecchio si vede
        muta = dict(r, aggiornato_al=None)
        self.assertIn("data dell'elenco non indicata", W.stato([muta], ENTE, CHIAVE, "2026-11-30T12:00:00Z", GIORNO)[1])
        # prima che la persona lo dichiarasse il documento era conservato e non letto
        self.assertEqual(W.stato([r], ENTE, CHIAVE, "2026-11-30T10:59:59Z", GIORNO)[0], "non_verificato")
        for d in (None, {}, "operatore", {"ruolo": "operatore"}, {"ruolo": "Mario Rossi", "il": r["letto_il"]},
                  {"ruolo": ["operatore"], "il": r["letto_il"]}, {"ruolo": "operatore", "il": "2026-11-30T09:59:59Z"},
                  {"ruolo": "operatore", "il": None}, {"ruolo": "operatore", "il": r["letto_il"], "nome": "x"}):
            with self.assertRaises(W.RicevutaNonValida, msg=d):
                W.controlla(dict(r, dichiarato=d))
        with self.assertRaisesRegex(W.RicevutaNonValida, "nessuno ha letto"):
            W.controlla(dict(ric(trovata=None), dichiarato=r["dichiarato"]))
        for e in W.ESITI:                                              # nessun esito della ricevuta si legge come una prova
            self.assertTrue(e.endswith("_dichiarata") or e == "non_stabilito", e)

    def test_valido_vuol_dire_con_impronta(self):
        with self.assertRaisesRegex(W.RicevutaNonValida, "JCS"):
            W.controlla(ric(http={"etag": "a\ud800b"}))                           # prima: valida, e impronta() cadeva


if __name__ == "__main__":
    unittest.main()
