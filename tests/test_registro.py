"""Test di originwitness/base/identificativi.py e originwitness/base/registro.py. Gli identificativi sono inventati
(tests/aiuti.py); la prova su codici veri è norme/prova_gleif.py, facoltativa e con la rete.
Nei test generativi sulla catena gli hash si RICALCOLANO dopo ogni mutazione: senza, ogni caso si fermerebbe al
controllo dell'hash e i controlli più interni non sarebbero mai provati."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import contextlib, copy, io, json, os, random, sys, tempfile, unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, ".."))
import aiuti  # noqa: E402
from originwitness.base import identificativi as I, registro as R  # noqa: E402
from originwitness.base._nucleo.canonical import canonical_json_jcs  # noqa: E402

LEI, PIVA = aiuti.LEI[0], aiuti.PIVA[0]
H = "a" * 64


def iscr(schema="LEI", valore=LEI):
    return {"evento": "iscrizione", "impresa": {"schema": schema, "valore": valore}}


def att(dal="2026-01-01", fino="2026-12-31", tipo="white_list", esito="positivo", valore=LEI):
    return {"evento": "attestazione", "impresa": {"schema": "LEI", "valore": valore}, "tipo": tipo, "valido_dal": dal,
            "valido_fino": fino, "esito": esito, "fonte_sha256": H, "riferimento": "WL-2026/001",
            "dichiarante": "operatore"}


def rev(seq, dal):
    return {"evento": "revoca", "impresa": {"schema": "LEI", "valore": LEI}, "revoca_seq": seq, "dal": dal}


def catena(eventi):
    """Eventi (senza campi di catena) → bytes di un registro valido, con hash ricalcolati."""
    out, prev = [], R.ZERO
    for n, e in enumerate(eventi, 1):
        ev = dict(e, formato=R.FORMATO, seq=n, registrato=f"2026-11-29T10:00:{n:02d}Z", prev=prev)
        ev["hash"] = R._hash(ev)
        prev = ev["hash"]
        out.append(canonical_json_jcs(ev) + b"\n")
    return b"".join(out)


def ricatena(evs):
    out, prev = [], R.ZERO
    for ev in evs:
        ev = dict(ev, prev=prev) if isinstance(ev, dict) else ev
        if isinstance(ev, dict):
            ev["hash"] = R._hash(ev)
            prev = ev["hash"]
        out.append(canonical_json_jcs(ev) + b"\n")
    return b"".join(out)


class TestIdentificativi(unittest.TestCase):
    def test_inventati_validi(self):
        self.assertTrue(all(map(I.lei_valido, aiuti.LEI)) and all(map(I.piva_valida, aiuti.PIVA)))

    def test_prova_facoltativa_gleif(self):
        """norme/prova_gleif.py senza rete: vede un codice sbagliato, e pochi codici o una risposta storta non bastano."""
        sys.path.insert(0, os.path.join(QUI, "..", "norme"))
        import prova_gleif as P

        def esito(n, lei=LEI, cf=PIVA, corpo=None):
            r = {"data": [{"id": lei, "attributes": {"entity": {"registeredAs": cf}}}] * n}
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return P.main(lambda url: json.dumps(r).encode() if corpo is None else corpo)
        self.assertEqual(esito(20), 0)
        self.assertEqual(esito(20, lei=LEI[:-1] + "4"), 1)
        self.assertEqual(esito(20, cf="99999995007"), 1)
        for caso in ({"n": 19}, {"n": 20, "cf": None}, {"n": 20, "corpo": b"<html>"}, {"n": 20, "corpo": b"[]"},
                     {"n": 20, "corpo": b'{"data": [1]}'}):
            self.assertEqual(esito(**caso), 2, caso)

    def test_ogni_cifra_cambiata_fallisce(self):
        # controllo negativo: cambiare una cifra qualsiasi rompe la cifra di controllo (P.IVA: sempre; LEI: MOD 97)
        for s, f in ((PIVA, I.piva_valida), (LEI, I.lei_valido)):
            for i in range(len(s)):
                for c in "0123456789":
                    if c != s[i] and s[i].isdigit():
                        self.assertFalse(f(s[:i] + c + s[i + 1:]), (s, i, c))

    def test_piva_di_soli_zeri(self):
        # la cifra di controllo torna, ma non indica una matricola né un ufficio
        self.assertFalse(I.piva_valida("0" * 11))
        self.assertFalse(I.iva_ue_valida("IT" + "0" * 11))
        # quale sia la prima matricola e quali codici esistano qui non si sa: nessun rifiuto inventato
        for s in ("0000001000", "0000000010", "0000001090", PIVA[:10]):      # la cifra di controllo si calcola
            cifra = next(c for c in "0123456789" if I.piva_valida(s + c))
            self.assertTrue(I.piva_valida(s + cifra), s)

    def test_lei_cifre_di_controllo_solo_numeriche(self):
        # ISO 17442: le ultime due sono cifre. Una stringa con una lettera in 19ª posizione che passa MOD 97 è rifiutata.
        base = LEI[:18]
        trovati = [base + a + b for a in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" for b in "0123456789"
                   if int("".join(str(int(c, 36)) for c in base + a + b)) % 97 == 1]
        self.assertTrue(trovati)
        for x in trovati:
            self.assertFalse(I.lei_valido(x), x)

    def test_forme(self):
        self.assertIsNone(I.controlla("EORI", "IT12345678901"))
        for schema, v in (("LEI", LEI.lower()), ("LEI", LEI[:-1]), ("PIVA_IT", PIVA + "0"), ("PIVA_IT", 12345678901),
                          ("EORI", "it123"), ("EORI", "IT" + "1" * 16), ("CF", "X"), ("LEI", None)):
            self.assertIsNotNone(I.controlla(schema, v), (schema, v))


class TestRegistro(unittest.TestCase):
    def test_lettura_e_stato_al_due_assi(self):
        b = catena([iscr(), att(), att("2027-01-01", None, tipo="dds_eudr"), rev(2, "2026-06-01")])
        ev = R.leggi(b)
        self.assertEqual(len(ev), 4)
        self.assertEqual([x["seq"] for x in R.stato_al(ev, "LEI", LEI, "2026-03-01")], [2])       # revoca dal 1/6
        self.assertEqual([x["seq"] for x in R.stato_al(ev, "LEI", LEI, "2026-03-01", "2026-11-29T10:00:03Z")], [2])
        self.assertEqual([x["seq"] for x in R.stato_al(ev, "LEI", LEI, "2026-07-01", "2026-11-29T10:00:03Z")], [2])
        self.assertEqual([x["seq"] for x in R.stato_al(ev, "LEI", LEI, "2026-07-01")], [])          # revocata dal 1/6
        self.assertEqual([x["seq"] for x in R.stato_al(ev, "LEI", LEI, "2030-01-01")], [3])          # senza fine
        self.assertEqual(R.stato_al(ev, "LEI", aiuti.LEI[1], "2026-07-01"), [])
        a = R.stato_al(ev, "LEI", LEI, "2026-03-01")[0]                    # un esito del registro è sempre di una persona
        self.assertEqual((a["esito"], a["dichiarante"], a["dichiarato_il"]), ("positivo_dichiarato", "operatore", "2026-11-29T10:00:02Z"))

    def test_aggiungi_scrive_e_ferma_sul_corrotto(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "registro.jsonl")
            R.aggiungi(p, iscr())
            R.aggiungi(p, att())
            with open(p, "rb") as fh:
                b = fh.read()
            self.assertEqual(len(R.leggi(b)), 2)
            self.assertNotIn(b"\r", b)
            if os.name != "nt":
                self.assertEqual(os.stat(p).st_mode & 0o077, 0)                            # solo il proprietario
            with self.assertRaises(R.RegistroRotto):
                R.aggiungi(p, att(valore=aiuti.LEI[1]))                                     # impresa non iscritta
            self.assertEqual(open(p, "rb").read(), b)                                       # niente scritto
            open(p, "ab").write(b'{"x":1}\n')
            with self.assertRaises(R.RegistroRotto):
                R.aggiungi(p, att())                                                        # corrotto: non si scrive
            open(p + ".lucchetto", "wb").close()
            with self.assertRaisesRegex(R.RegistroRotto, "occupato"):
                R.aggiungi(os.path.join(d, "registro.jsonl"), att())

    def test_difetti_riconosciuti(self):
        buono = R.leggi(catena([iscr(), att(), rev(2, "2026-06-01")]))
        casi = {
            "evento sconosciuto": lambda e: e[1].update(evento="cancella"),
            "chiavi": lambda e: e[1].update(nome="Mario Rossi"),
            "formato": lambda e: e[0].update(formato="altro/0.1"),
            "LEI non valido": lambda e: e[1]["impresa"].update(valore=LEI[:-1] + ("0" if LEI[-1] != "0" else "1")),
            "data inesistente": lambda e: e[1].update(valido_dal="2026-02-30"),
            "valido_fino prima": lambda e: e[1].update(valido_fino="2025-01-01"),
            "esito": lambda e: e[1].update(esito="forse"),
            "dichiarante": lambda e: e[1].update(dichiarante="Mario Rossi"),
            "riferimento breve": lambda e: e[1].update(riferimento="testo libero con spazi"),
            "tipo di attestazione": lambda e: e[1].update(tipo="rating"),
            "non iscritta": lambda e: e[1]["impresa"].update(valore=aiuti.LEI[1]),
            "revoca di": lambda e: e[2].update(revoca_seq=1),
            "registrato prima": lambda e: e[2].update(registrato="2026-11-29T09:00:00Z"),
            "seq intero": lambda e: e[1].update(seq=True),
            "già iscritta": lambda e: e[2].clear() or e[2].update(dict(e[0], seq=3, registrato=e[1]["registrato"])),
        }
        for attesa, muta in casi.items():
            e = copy.deepcopy(buono)
            muta(e)
            with self.assertRaisesRegex(R.RegistroRotto, attesa, msg=attesa):
                R.leggi(ricatena(e))

    def test_prev_sbagliato_con_hash_coerente(self):
        ev = R.leggi(catena([iscr(), att()]))
        ev[1]["prev"] = "b" * 64
        ev[1]["hash"] = R._hash(ev[1])
        with self.assertRaisesRegex(R.RegistroRotto, "catena"):
            R.leggi(b"".join(canonical_json_jcs(e) + b"\n" for e in ev))

    def test_revoca_di_un_altra_impresa(self):
        altro = aiuti.LEI[1]
        b = catena([iscr(), iscr(valore=altro), att(valore=altro),
                    {"evento": "revoca", "impresa": {"schema": "LEI", "valore": LEI}, "revoca_seq": 3, "dal": "2026-06-01"}])
        with self.assertRaisesRegex(R.RegistroRotto, "altra impresa"):
            R.leggi(b)

    def test_validita_finisce(self):
        ev = R.leggi(catena([iscr(), att("2026-01-01", "2026-12-31")]))
        self.assertEqual([x["seq"] for x in R.stato_al(ev, "LEI", LEI, "2026-12-31")], [2])
        self.assertEqual(R.stato_al(ev, "LEI", LEI, "2027-01-01"), [])
        self.assertEqual(R.stato_al(ev, "LEI", LEI, "2025-12-31"), [])

    def test_catena_e_byte(self):
        b = catena([iscr(), att()])
        righe = b.split(b"\n")
        for rotto, attesa in ((righe[0] + b"\n" + righe[1].replace(b'"positivo"', b'"negativo"') + b"\n", "catena"),
                              (b[:-1], "a capo"), (b.replace(b"\n", b"\r\n"), "CR"),
                              (b.replace(b'{"evento"', b'{ "evento"', 1), "canonica"),
                              (b.replace(b'"esito":"positivo"', b'"esito":"positivo","esito":"positivo"'), "duplicate_key"),
                              (b"\xff\n", "UTF-8"), (b'{"a":NaN}\n', "NaN"), (b"[" * 50 + b"\n", "JSON")):
            with self.assertRaisesRegex(R.RegistroRotto, attesa, msg=attesa):
                R.leggi(rotto)
        self.assertEqual(R.leggi(b""), [])

    def test_generativo_chiavi_nuove_con_hash_ricalcolati(self):
        buono = R.leggi(catena([iscr(), att(), rev(2, "2026-06-01")]))
        rnd = random.Random(20261129)
        n = 0
        for _ in range(200):
            for i in range(3):
                for liv in ("evento", "impresa"):
                    e = copy.deepcopy(buono)
                    x = e[i] if liv == "evento" else e[i]["impresa"]
                    k = "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz_") for _ in range(rnd.randint(1, 9)))
                    if k in x:
                        continue
                    x[k] = rnd.choice([1, "x", None, [], {}, True])
                    with self.assertRaises(R.RegistroRotto):
                        R.leggi(ricatena(e))
                    n += 1
        self.assertGreater(n, 1100)

    def test_generativo_tipi_sbagliati_con_hash_ricalcolati(self):
        buono = R.leggi(catena([iscr(), att(), rev(2, "2026-06-01")]))
        valori = [None, True, 0, 1.5, "", "x", [], {}, -1, "2026-01-01"]
        n, accettati = 0, set()
        for i, ev in enumerate(buono):
            for k in ev:
                if k in ("hash", "prev"):
                    continue
                for v in valori:
                    if ev[k] == v:
                        continue
                    e = copy.deepcopy(buono)
                    e[i][k] = v
                    try:
                        R.leggi(ricatena(e))
                    except R.RegistroRotto:
                        n += 1
                        continue
                    accettati.add((i, k, repr(v)))
        # nei due sensi: accettati esattamente i valori che la specifica ammette (riferimento breve; valido_fino nullo o
        # non prima di valido_dal; data di revoca valida)
        self.assertEqual(accettati, {(1, "riferimento", "'x'"), (1, "riferimento", "'2026-01-01'"),
                                     (1, "valido_fino", "None"), (1, "valido_fino", "'2026-01-01'"),
                                     (2, "dal", "'2026-01-01'")})
        self.assertGreater(n, 120)



class TestSabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026: un istante con la forma giusta ma che non esiste entrava nel registro, e come ultima
    riga fermava ogni aggiunta successiva («registrato prima della riga precedente»)."""

    def test_istante_che_non_esiste(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "r.jsonl")
        try:
            for cattivo in ("2026-99-99T99:99:99Z", "2026-02-30T10:00:00Z", "2026-12-02T24:00:00Z"):
                with self.assertRaises(R.RegistroRotto, msg=cattivo):
                    R.aggiungi(p, iscr(), adesso=cattivo)
                self.assertFalse(os.path.exists(p), cattivo)
            R.aggiungi(p, iscr(), adesso="2028-02-29T23:59:59Z")
            evs = R.leggi(open(p, "rb").read())
            with self.assertRaises(R.RegistroRotto):                                 # anche in lettura, con la catena rifatta
                R.leggi(ricatena([dict(evs[0], registrato="2026-13-01T00:00:00Z")]))
            for entro in ("2026-99-99T99:99:99Z", "2026-02-30T10:00:00Z"):
                with self.assertRaises(ValueError, msg=entro):
                    R.stato_al(evs, "LEI", LEI, "2026-12-02", entro)
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)


if __name__ == "__main__":
    unittest.main()
