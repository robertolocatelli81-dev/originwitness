"""Test senza rete di norme/sorveglia.py: ogni fonte è servita da un finto scaricatore."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "norme"))
import sorveglia as S  # noqa: E402

NOTI = sorted(S.CONTROLLO_POSITIVO[2])
PAGINA = ("<html>indice art. 83 bis articolo precedente articolo successivo Testo in vigore dal: 15-9-2020 --> "
          "Art. 83-bis (Protocolli) 1. Testo. articolo precedente articolo successivo nascondi</html>")


def finto(celex_extra=(), pagina=PAGINA, rompi=None):
    def get(url, accept=None, timeout=90):
        if rompi and rompi in url:
            raise S.Illeggibile("rete giù")
        if url.startswith(S.SPARQL):
            q = url
            if "corrects" in q:
                return b'"c","l"\n'
            righe = ['"c"']
            if "32023R1115" in q and "amends" in q:
                righe += [f'"{c}"' for c in NOTI + list(celex_extra)]
            return ("\n".join(righe) + "\n").encode()
        if "normattiva" in url:
            return pagina.encode()
        if url.endswith("?wsdl"):
            return b'<wsdl><soap:address location="https://h/s"/><wsdl:import location="https://h/s?wsdl=1"/><xs:import schemaLocation="https://h/s?xsd=2"/></wsdl>'
        if url.endswith("?wsdl=1"):
            return b'<wsdl><xs:import schemaLocation="https://h/s?xsd=1"/></wsdl>'
        if url.endswith("?xsd=2"):
            return b'<xs:schema><xs:import schemaLocation="https://h/s?xsd=3"/></xs:schema>'
        if "?xsd=" in url:
            return b"<xs:schema/>" + url[-1].encode()
        if "api.github.com" in url:
            return json.dumps({"tag_name": "0.2.1", "published_at": "2026-02-02T07:42:58Z"}).encode()
        return b'<a href="JRC_GFC2020_V4_COG.tif">x</a>'
    return get


FONTI = [{"id": "eudr", "tipo": "cellar", "celex": "32023R1115", "nota": ""},
         {"id": "a83", "tipo": "normattiva", "urn": "urn:x", "articolo": "83-bis", "nota": ""},
         {"id": "x", "tipo": "xsd", "url": "https://h/s", "nota": ""},
         {"id": "j", "tipo": "elenco", "url": "https://h/l/", "nota": ""},
         {"id": "g", "tipo": "github_release", "repo": "a/b", "nota": ""}]


class TestSorveglia(unittest.TestCase):
    def test_stesse_fonti_nessuna_differenza(self):
        a, b = S.leggi_tutto(FONTI, finto()), S.leggi_tutto(FONTI, finto())
        self.assertEqual(S.differenze(a, b), [])
        self.assertEqual(a["a83"]["in_vigore_dal"], "15-9-2020")

    def test_nuovo_atto_che_modifica_e_visto(self):
        # controllo positivo: un regolamento nuovo che modifica l'EUDR deve far cambiare l'impronta
        a, b = S.leggi_tutto(FONTI, finto()), S.leggi_tutto(FONTI, finto(celex_extra=["32027R0001"]))
        d = S.differenze(a, b)
        self.assertEqual(len(d), 1)
        self.assertIn("32027R0001", d[0])

    def test_proposta_di_modifica_nuova_e_vista(self):
        # 14/12/2026: una proposta COM pendente (relazione proposes_to_amend del Cellar) deve far cambiare l'impronta
        def con_proposta(url, accept=None, timeout=90):
            if url.startswith(S.SPARQL) and "proposes_to_amend" in url:
                return b'"c"\n"52027PC0001"\n'
            return finto()(url, accept, timeout)
        a, b = S.leggi_tutto(FONTI, finto()), S.leggi_tutto(FONTI, con_proposta)
        self.assertEqual((a["eudr"]["proposes_to_amend"], b["eudr"]["proposes_to_amend"]), ([], ["52027PC0001"]))
        self.assertEqual(len(S.differenze(a, b)), 1)

    def test_testo_o_vigenza_cambiati_sono_visti(self):
        nuova = PAGINA.replace("15-9-2020", "1-1-2027").replace("1. Testo.", "1. Testo modificato.")
        d = S.differenze(S.leggi_tutto(FONTI, finto()), S.leggi_tutto(FONTI, finto(pagina=nuova)))
        self.assertEqual(len(d), 1)
        self.assertIn("1-1-2027", d[0])

    def test_fonte_illeggibile_non_vale_mai_uguale(self):
        for pezzo in ("normattiva", "?xsd=2", "api.github.com", "https://h/l/", S.SPARQL):
            with self.assertRaises(S.Illeggibile, msg=pezzo):
                S.leggi_tutto(FONTI, finto(rompi=pezzo))

    def test_xsd_segue_gli_import(self):
        # controllo positivo: lo schema 3 è importato solo dallo schema 2, e deve comparire
        # e lo schema 1 solo dal WSDL secondario wsdl=1
        self.assertEqual(sorted(S.impronta(FONTI[2], finto())), ["wsdl", "wsdl=1", "xsd=1", "xsd=2", "xsd=3"])

    def test_xsd_segue_include_redefine_override(self):
        for parola in ("import", "include", "redefine", "override"):
            def get(url, accept=None, timeout=90, parola=parola):
                if url.endswith("?wsdl"):
                    return f'<wsdl><xs:{parola} schemaLocation="https://h/s?xsd=1"/></wsdl>'.encode()
                return b"<xs:schema/>"
            self.assertEqual(sorted(S.impronta(FONTI[2], get)), ["wsdl", "xsd=1"], parola)

    def test_xsd_import_inatteso_ferma(self):
        def get(url, accept=None, timeout=90):
            return b'<wsdl><xs:import namespace="n" schemaLocation="http://altrove/x.xsd"/></wsdl>'
        with self.assertRaises(S.Illeggibile):
            S.impronta(FONTI[2], get)

    def test_file_conta_il_contenuto_e_vuoto_ferma(self):
        f = {"id": "p", "tipo": "file", "url": "https://h/p.json", "nota": ""}
        a = S.impronta(f, lambda url, accept=None, timeout=90: b'{"a":1}')
        b = S.impronta(f, lambda url, accept=None, timeout=90: b'{"a":2}')
        self.assertEqual(a["byte"], 7)
        self.assertNotEqual(a, b)
        self.assertTrue(S.differenze({"p": a}, {"p": b}))
        with self.assertRaises(S.Illeggibile):
            S.impronta(f, lambda url, accept=None, timeout=90: b"")

    def test_federal_register(self):
        f = {"id": "fr", "tipo": "federal_register", "termine": "Lacey Act plant declaration", "nota": ""}
        risposta = {"count": 2, "results": [{"document_number": "2024-31203"}, {"document_number": "2024-11901"}]}
        self.assertEqual(S.impronta(f, lambda u, accept=None, timeout=90: json.dumps(risposta).encode()),
                         {"conteggio": 2, "documenti": ["2024-31203", "2024-11901"]})
        for vuota in ({"count": 0, "results": []}, {"count": 3, "results": []}, {"count": 1, "results": [{}]},
                      {"count": 1, "results": [{"document_number": ""}]}):
            with self.assertRaises(S.Illeggibile, msg=vuota):
                S.impronta(f, lambda u, accept=None, timeout=90, v=vuota: json.dumps(v).encode())
        visto = []
        S.impronta(f, lambda u, accept=None, timeout=90: visto.append(u) or json.dumps(risposta).encode())
        self.assertIn("conditions%5Bterm%5D=Lacey+Act+plant+declaration", visto[0])

    def test_elenco_vuoto_ferma(self):
        # una pagina d'elenco senza file (cartella svuotata o pagina d'errore) non vale «nessun file»
        with self.assertRaises(S.Illeggibile):
            S.impronta(FONTI[3], lambda *a, **k: b"<html>nessun file</html>")
        # 28/12/2026: il JRC rinviava a una pagina «servizio sospeso», letta come un elenco cambiato
        with self.assertRaises(S.Illeggibile):
            S.impronta(FONTI[3], lambda *a, **k: b'<a href="https://altrove.example/x">x</a><a href="a.tif">a</a>')

    def test_pagina_senza_articolo_o_senza_data_ferma(self):
        for p in (PAGINA.replace("Art. 83-bis", "Art. 84"), PAGINA.replace("Testo in vigore dal: 15-9-2020", ""),
                  PAGINA.replace("articolo precedente articolo successivo nascondi", ""), ""):
            with self.assertRaises(S.Illeggibile):
                S.impronta(FONTI[1], finto(pagina=p))

    def test_83_non_scambiato_per_83_bis(self):
        f = dict(FONTI[1], articolo="83")
        with self.assertRaises(S.Illeggibile):        # nella pagina c'è solo l'83-bis
            S.impronta(f, finto())

    def test_sparql_che_non_vede_le_modifiche_note_ferma(self):
        base = finto()

        def get(url, accept=None, timeout=90):        # SPARQL risponde vuoto anche per l'EUDR, il resto è sano
            return b'"c"\n' if url.startswith(S.SPARQL) else base(url, accept, timeout)
        with self.assertRaisesRegex(S.Illeggibile, "controllo positivo"):
            S.leggi_tutto(FONTI, get)
        with self.assertRaises(S.Illeggibile):        # risposta senza intestazione CSV
            S.collegati("32023R1115", "amends", lambda *a, **k: b"<html>errore</html>")

    def test_registro_fonti_chiuso(self):
        buono = {"versione_registro": "0.1", "fonti": [FONTI[0]]}
        self.assertEqual(len(S.carica_fonti(json.dumps(buono))), 1)
        cattivi = [dict(buono, extra=1), dict(buono, versione_registro="0.2"),
                   {"versione_registro": "0.1", "fonti": [dict(FONTI[0], url="x")]},
                   {"versione_registro": "0.1", "fonti": [dict(FONTI[0], tipo="rss")]},
                   {"versione_registro": "0.1", "fonti": [{k: v for k, v in FONTI[0].items() if k != "celex"}]},
                   {"versione_registro": "0.1", "fonti": [FONTI[0], FONTI[0]]},
                   {"versione_registro": "0.1", "fonti": [dict(FONTI[0], id="A b")]},
                   {"versione_registro": "0.1", "fonti": ["eudr"]}]
        for c in cattivi:
            with self.assertRaises(ValueError, msg=c):
                S.carica_fonti(json.dumps(c))

    def test_accetta_catena_e_manomissione(self):
        with tempfile.TemporaryDirectory() as d:
            st, rg = os.path.join(d, "stato.json"), os.path.join(d, "registro.jsonl")
            S.accetta({"a": 1}, "prova", st, rg)
            v = S.accetta({"a": 2, "b": 3}, "prova", st, rg)
            self.assertEqual(v["cambiati"], ["a", "b"])
            self.assertEqual(S.verifica_registro(rg), 2)
            righe = open(rg).read().splitlines()
            righe[0] = righe[0].replace('"prova"', '"Altro"')
            open(rg, "w").write("\n".join(righe) + "\n")
            with self.assertRaises(ValueError):
                S.verifica_registro(rg)

    def test_scarica_trasforma_ogni_errore_in_illeggibile(self):
        import urllib.error
        from unittest import mock
        errori = [OSError("rete"), TimeoutError(), urllib.error.HTTPError("u", 503, "x", {}, None), ValueError("url")]
        for e in errori:
            with mock.patch.object(S, "PAUSA", 0), mock.patch.object(S.urllib.request, "urlopen", side_effect=e):
                with self.assertRaises(S.Illeggibile, msg=repr(e)):
                    S.scarica("https://h/x")

    def test_main_uscite(self):
        self.assertEqual(S.main(["x"]), 2)
        from unittest import mock
        with mock.patch.object(S, "leggi_tutto", side_effect=AssertionError("rete: qui non si deve arrivare")):
            self.assertEqual(S.main(["x", "boh"]), 2)



class TestFonteGiu(unittest.TestCase):
    """29/12/2026: il JRC sospeso fermava la lettura alla prima fonte illeggibile e copriva i cambiamenti delle altre."""

    def esegui(self, *argv, get=None, vecchio=None):
        import contextlib, io
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            st, rg, fo = (os.path.join(d, n) for n in ("stato.json", "registro.jsonl", "fonti.json"))
            with open(fo, "w", encoding="utf-8") as fh:
                json.dump({"versione_registro": "0.1", "fonti": FONTI}, fh)
            S.accetta(vecchio or S.leggi_tutto(FONTI, finto()), "prova", st, rg)
            fuori, err = io.StringIO(), io.StringIO()
            leggi, scrivi = S.leggi_tutto, S.accetta
            with mock.patch.multiple(S, FONTI=fo, STATO=st, leggi_tutto=lambda f, vecchio: leggi(f, get, vecchio),
                                     accetta=lambda n, c, **k: scrivi(n, c, st, rg, **k)), \
                    contextlib.redirect_stdout(fuori), contextlib.redirect_stderr(err):
                rc = S.main(["x", *argv])
            with open(st, encoding="utf-8") as fh:
                stato = json.load(fh)
            with open(rg, encoding="utf-8") as fh:
                voce = json.loads(fh.read().splitlines()[-1])
            return rc, fuori.getvalue(), err.getvalue(), stato, voce

    def test_le_altre_fonti_si_leggono_e_l_uscita_dice_le_due_cose(self):
        # 29/12/2026: con una fonte ferma (il JRC sospeso) l'uscita era 2 anche se un'altra fonte era cambiata
        rc, fuori, err, _, _ = self.esegui("check", get=finto(celex_extra=["32027R0001"], rompi="https://h/l/"))
        self.assertEqual(rc, 3)
        self.assertEqual(self.esegui("check", get=finto(celex_extra=["32027R0001"]))[0], 1)
        self.assertEqual(self.esegui("check", get=finto(rompi="https://h/l/"))[0], 2)
        self.assertEqual(self.esegui("check", get=finto())[0], 0)
        self.assertIn("32027R0001", fuori)
        self.assertIn("illeggibile j: rete giù", err)

    def test_due_fonti_giu_sono_nominate_tutte_e_due(self):
        def get(url, accept=None, timeout=90):
            return finto(rompi="https://h/l/" if "/l/" in url else "normattiva")(url, accept, timeout)
        rc, _, err, _, _ = self.esegui("check", get=get)
        self.assertEqual(rc, 2)
        self.assertIn("illeggibile j: rete giù", err)
        self.assertIn("a83: rete giù", err)

    def test_accetta_tiene_il_valore_vecchio_e_lo_scrive(self):
        rc, _, _, stato, voce = self.esegui("accetta", "prova", get=finto(celex_extra=["32027R0001"], rompi="https://h/l/"))
        self.assertEqual(rc, 0)
        self.assertEqual(stato["j"], {"file": ["JRC_GFC2020_V4_COG.tif"]})
        self.assertIn("32027R0001", stato["eudr"]["amends"])
        self.assertEqual((voce["non_lette"], voce["cambiati"]), (["j"], ["eudr"]))

    def test_accetta_rifiuta_una_fonte_mai_letta(self):
        def mai(*a, **k):                                                    # il rifiuto arriva prima di leggere le fonti
            raise AssertionError("fonti lette")
        for argv in (["--help"], ["-h"], [" "], [], ["a", "b"], [" -x"], ["\udcff"], ["a\nb"]):   # non è chi ha riletto: niente nel registro
            rc, _, err, _, voce = self.esegui("accetta", *argv, get=mai)
            self.assertEqual((rc, voce["prev_hash"], err[:4]), (2, "GENESIS", "uso:"), argv)
        vecchio = {k: v for k, v in S.leggi_tutto(FONTI, finto()).items() if k != "j"}
        rc, _, err, stato, _ = self.esegui("accetta", "prova", get=finto(rompi="https://h/l/"), vecchio=vecchio)
        self.assertEqual(rc, 2)
        self.assertIn("mai letta", err)
        self.assertNotIn("j", stato)

    def test_rete_che_cade_una_volta_e_riprovata(self):
        # 07/12/2026 in CI: un solo «read operation timed out» e il lavoro era rosso
        import io, urllib.error
        from unittest import mock

        class Risposta(io.BytesIO):
            status = 200
        for guasto, letture in ((TimeoutError(), 2), (urllib.error.HTTPError("u", 503, "x", {}, None), 2),
                                (urllib.error.HTTPError("u", 404, "x", {}, None), 1)):
            with mock.patch.object(S, "PAUSA", 0), \
                    mock.patch.object(S.urllib.request, "urlopen", side_effect=[guasto, Risposta(b"ok")]) as u:
                if letture == 2:
                    self.assertEqual(S.scarica("https://h/x"), b"ok")
                else:                                        # un 404 non è passeggero
                    with self.assertRaises(S.Illeggibile):
                        S.scarica("https://h/x")
                self.assertEqual(u.call_count, letture)


class TestRettifiche(unittest.TestCase):
    """29/12/2026: una rettifica (come 32026R2102R(01) del 22/10/2026) non faceva cambiare niente."""

    def test_copie_del_cellar_che_non_dicono_lo_stesso(self):
        """29/12/2026: lo stesso indirizzo dava 6 o 7 proposte secondo la copia che rispondeva."""
        solo = [f for f in FONTI if f["tipo"] == "cellar"][:1]
        k, ricche, povere = solo[0]["id"], finto(celex_extra=["32027R0001"]), finto()
        stato = S.leggi_tutto(solo, ricche)

        def a_turno(prima, dopo, quante):
            n = [0]

            def get(url, accept=None):
                n[0] += 1
                return (prima if n[0] <= quante else dopo)(url, accept)
            return get
        self.assertNotEqual(S.leggi_tutto(solo, povere), stato)                          # la lettura sola: rosso a caso
        self.assertEqual(S.leggi_tutto(solo, a_turno(povere, ricche, 40), stato), stato)      # otto letture povere
        visto = S.leggi_tutto(solo, a_turno(ricche, povere, 6), S.leggi_tutto(solo, povere))
        self.assertIn("32027R0001", visto[k]["amends"])                                  # visto una volta: resta
        self.assertNotEqual(S.leggi_tutto(solo, povere, stato), stato)                   # tolto davvero: si vede
        # 29/12/2026: la prima copia uguale allo stato fermava la lettura, e un atto nuovo noto ad altre copie non si vedeva
        vecchio = S.leggi_tutto(solo, povere)
        letture = [0]

        def conta(url, accept=None):
            letture[0] += 1
            return povere(url, accept)
        S.leggi_tutto(solo, conta)
        prima = letture[0]                                                               # il controllo positivo e una lettura
        letture[0] = 0
        S.leggi_tutto(solo, conta, vecchio)
        ognuna = (letture[0] - prima) // (S.LETTURE_CELLAR - 1)
        self.assertEqual(letture[0], prima + ognuna * (S.LETTURE_CELLAR - 1))
        self.assertGreater(ognuna, 0)
        for tardi in range(S.LETTURE_CELLAR):                                            # l'atto nuovo solo nell'ennesima copia
            n = [0]

            def una_copia(url, accept=None, n=n, tardi=tardi):
                n[0] += 1
                return (ricche if (n[0] - (prima - ognuna) - 1) // ognuna == tardi else povere)(url, accept)
            self.assertIn("32027R0001", S.leggi_tutto(solo, una_copia, vecchio)[k]["amends"], tardi)

    def test_rettifica_nuova_e_vista_con_la_lingua(self):
        def get(url, accept=None, timeout=90):
            if url.startswith(S.SPARQL) and "corrects" in url:
                r = '"32026R2102R(0%d)","http://publications.europa.eu/resource/authority/language/%s"\n'
                return ('"c","l"\n' + r % (1, "CES") + r % (2, "ITA")).encode()
            return finto()(url, accept, timeout)
        a, b = S.leggi_tutto(FONTI, finto()), S.leggi_tutto(FONTI, get)
        self.assertEqual(b["eudr"]["corrects"], ["32026R2102R(02) ITA"])
        self.assertEqual(len(S.differenze(a, b)), 1)

    def test_risposta_senza_intestazione_e_illeggibile(self):
        with self.assertRaises(S.Illeggibile):
            S.rettifiche("32023R1115", lambda *a, **k: b"<html>errore</html>")
        with self.assertRaises(S.Illeggibile):
            S.rettifiche("32023R1115", lambda *a, **k: b'"c","l"\n"32026R2102R(02)",""\n')


class TestArgomentiERisposte(unittest.TestCase):
    def test_argomento_in_piu(self):
        import contextlib, io
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(S.main(["s", "verifica"]), 0)
            for argv in (["s"], ["s", "verifica", "x"], ["s", "check", "x"], ["s", "Verifica"]):
                self.assertEqual(S.main(argv), 2, argv)

    def test_aggiorna_senza_argomenti(self):
        import subprocess
        for n in ("aggiorna_paesi.py", "aggiorna_rischio.py", "aggiorna_allegato1.py"):
            r = subprocess.run([sys.executable, os.path.join(os.path.dirname(S.__file__), n), "in_più"],
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 2, n)

    def test_risposta_oltre_il_tetto_letta_a_pezzi(self):
        from unittest import mock

        class Risposta:
            status = 200

            def __init__(self, n):
                self.resto = n

            def read(self, k=-1):
                assert 0 < k <= 1 << 20, k              # a pezzi: mai una richiesta del tetto intero
                k = self.resto if k < 0 else min(k, self.resto)
                self.resto -= k
                return b"x" * k

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        with mock.patch.object(S, "MAX_RISPOSTA", 3 << 20):
            with mock.patch.object(S.urllib.request, "urlopen", lambda *a, **k: Risposta(3 << 20)):
                self.assertEqual(len(S.scarica("https://esempio.invalid/")), 3 << 20)
            with mock.patch.object(S.urllib.request, "urlopen", lambda *a, **k: Risposta((3 << 20) + 1)):
                with self.assertRaises(S.Illeggibile):
                    S.scarica("https://esempio.invalid/")


class TestRischioAPezzi(unittest.TestCase):
    def test_risposta_letta_a_pezzi_e_tetto(self):
        import urllib.request
        from unittest import mock
        import aggiorna_rischio as AR
        URL = "https://publications.europa.eu/resource/celex/32025R1093"

        class Risposta:
            headers = {"Content-Type": "application/xhtml+xml"}

            def __init__(self, n):
                self.resto = n

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def geturl(self):
                return URL

            def read(self, k=-1):
                assert 0 < k <= 1 << 20, k              # a pezzi: mai una richiesta del tetto intero
                k = min(k, self.resto)
                self.resto -= k
                return b"x" * k

        def apri(n):
            return lambda *a: type("Apri", (), {"open": lambda self, req, timeout=None: Risposta(n)})()
        with mock.patch.object(S, "MAX_RISPOSTA", 3 << 20):
            with mock.patch.object(urllib.request, "build_opener", apri(3 << 20)):
                self.assertEqual(len(AR.scarica(URL, "ita")), 3 << 20)
            with mock.patch.object(urllib.request, "build_opener", apri((3 << 20) + 1)):
                with self.assertRaisesRegex(S.Illeggibile, "oltre"):
                    AR.scarica(URL, "ita")


class TestRispostaTagliata(unittest.TestCase):
    def test_meno_byte_di_quelli_dichiarati(self):
        # read(k) di http.client non segnala una risposta finita prima: un elenco tagliato prima dell'atto nuovo dava
        # «0 cambiate» (29/12/2026). Qui una HTTPResponse vera su byte in memoria
        import http.client, io
        from unittest import mock

        def risposta(corpo, dichiarati):
            class Presa:
                def makefile(self, *a, **k):
                    return io.BytesIO(f"HTTP/1.1 200 OK\r\nContent-Length: {dichiarati}\r\n\r\n".encode() + corpo)
            r = http.client.HTTPResponse(Presa())
            r.begin()
            return r
        for dichiarati, attesa in ((10, b"0123456789"), ("x", b"0123456789"), (20, None)):
            with mock.patch.object(S.urllib.request, "urlopen", lambda *a, **k: risposta(b"0123456789", dichiarati)):
                if attesa is None:
                    with self.assertRaisesRegex(S.Illeggibile, "tagliata"):
                        S._scarica("https://esempio.invalid/x", None, 5)
                else:
                    self.assertEqual(S._scarica("https://esempio.invalid/x", None, 5), attesa)


class TestSabotaggio(unittest.TestCase):
    """Revisione del 2/12/2026."""

    def test_stato_cambiato_a_mano(self):
        # stato.json tiene le impronte accettate (per esempio quelle degli XSD che validano la DDS): cambiato a mano,
        # «verifica» diceva «catena integra» perché guardava solo il registro
        d = tempfile.mkdtemp()
        st, reg = os.path.join(d, "stato.json"), os.path.join(d, "registro.jsonl")
        try:
            S.accetta({"x": {"xsd=4": "a" * 64}}, "prova", st, reg)
            S.accetta({"x": {"xsd=4": "b" * 64}}, "prova", st, reg)
            self.assertEqual(S.verifica_registro(reg, st), 2)
            with open(st, encoding="utf-8") as fh:
                buono = fh.read()
            with open(st, "w", encoding="utf-8") as fh:
                fh.write(buono.replace("b" * 64, "c" * 64))
            self.assertEqual(S.verifica_registro(reg), 2)                              # la sola catena non lo vede
            with self.assertRaisesRegex(ValueError, "stato.json"):
                S.verifica_registro(reg, st)
            with open(st, "w", encoding="utf-8") as fh:                                # lo stato di una voce vecchia
                fh.write(buono.replace("b" * 64, "a" * 64))
            with self.assertRaisesRegex(ValueError, "stato.json"):
                S.verifica_registro(reg, st)
            with open(st, "w", encoding="utf-8") as fh:
                fh.write(buono)
            with open(reg, "a", encoding="utf-8") as fh:
                fh.write("[]\n")                                                       # una riga che non è una voce
            with self.assertRaisesRegex(ValueError, "riga 3"):
                S.verifica_registro(reg, st)
            os.remove(reg)                                                              # stato senza registro
            with self.assertRaisesRegex(ValueError, "stato.json"):
                S.verifica_registro(reg, st)
            os.remove(st)
            self.assertEqual(S.verifica_registro(reg, st), 0)                          # niente di niente: zero voci
        finally:
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            os.rmdir(d)
        self.assertEqual(S.main(["x", "verifica"]), 0)                                 # lo stato vero è quello del registro

    def test_risposta_inattesa_e_illeggibile(self):
        # GitHub che risponde «limite superato» (JSON senza tag_name): prima KeyError, traceback e uscita 1, che per
        # questo strumento vuol dire «una fonte è cambiata»
        def get(url, accept=None, timeout=90):
            if "api.github.com" in url:
                return b'{"message": "API rate limit exceeded"}'
            return finto()(url, accept, timeout)
        with self.assertRaisesRegex(S.Illeggibile, "g: risposta inattesa"):
            S.leggi_tutto(FONTI, get)

    def test_risposta_senza_fine(self):
        from unittest import mock

        class Risposta:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n=None):
                assert n is not None, "lettura senza limite"
                return b"x" * n
        with mock.patch.object(S, "MAX_RISPOSTA", 1000), \
                mock.patch.object(S.urllib.request, "urlopen", lambda *a, **k: Risposta()):
            with self.assertRaisesRegex(S.Illeggibile, "oltre 1000 byte"):
                S.scarica("https://esempio.invalid/x")

        class Giusta(Risposta):
            letta = False

            def read(self, n=None):                     # proprio al limite: si legge; poi b"" come una risposta vera
                assert n is not None, "lettura senza limite"
                if self.letta:
                    return b""
                self.letta = True
                return b"y" * 1000
        with mock.patch.object(S, "MAX_RISPOSTA", 1000), \
                mock.patch.object(S.urllib.request, "urlopen", lambda *a, **k: Giusta()):
            self.assertEqual(S.scarica("https://esempio.invalid/x"), b"y" * 1000)

    def test_rinvio_senza_tls_rifiutato(self):
        req = S.urllib.request.Request("https://esempio.invalid/a")
        apri = S.urllib.request._opener
        self.assertTrue(any(isinstance(h, S.SoloHttps) for h in apri.handlers))
        self.assertFalse(any(type(h) is S.urllib.request.HTTPRedirectHandler for h in apri.handlers))
        self.assertEqual(S.SoloHttps().redirect_request(req, None, 302, "", {}, "https://altro.invalid/b").full_url,
                         "https://altro.invalid/b")
        for verso in ("http://esempio.invalid/a", "ftp://esempio.invalid/a", "file:///etc/hosts"):
            with self.assertRaisesRegex(S.Illeggibile, "senza TLS"):
                S.SoloHttps().redirect_request(req, None, 302, "", {}, verso)


class TestScaricatori(unittest.TestCase):
    """norme/scarica_xsd.py e scarica_file.py: ciò che la CI usa per le fonti che non stanno nel repo, e per rileggere la cache."""

    def setUp(self):
        import contextlib, hashlib, io, scarica_file, scarica_xsd
        from unittest import mock
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d, self.X, self.F = td.name, scarica_xsd, scarica_file
        self.corpi = {"xsd": b"<a/>", "xsd=1": b"<b/>", "wsdl": b"<c/>", "file": b"schema"}
        h = {k: hashlib.sha256(v).hexdigest() for k, v in self.corpi.items()}
        self.stato = {"traces_dds_v4": {k: h[k] for k in ("xsd", "xsd=1", "wsdl")}, "traces_novita": {"sha256": h["file"]}}
        with open(os.path.join(self.d, "stato.json"), "w") as fh:
            json.dump(self.stato, fh)
        p = mock.patch.multiple(S, STATO=os.path.join(self.d, "stato.json"),
                                scarica=lambda url, *a, **k: self.corpi[url.partition("?")[2] or "file"])
        p.start()
        self.addCleanup(p.stop)

        def esegui(modulo, *argv):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                return modulo.main(["x", *argv]), err.getvalue()
        self.esegui = esegui

    def test_xsd(self):
        c = os.path.join(self.d, "c")
        self.assertEqual(self.esegui(self.X, "--verifica", "traces_dds_v4", c)[0], 2)          # la cartella non c'è: non la crea
        self.assertFalse(os.path.exists(c))
        self.assertEqual(self.esegui(self.X, "traces_dds_v4", c)[0], 0)
        self.assertEqual(sorted(os.listdir(c)), ["wsdl.wsdl", "xsd.xsd", "xsd=1.xsd"])
        self.assertEqual(self.esegui(self.X, "--verifica", "traces_dds_v4", c)[0], 0)
        for nome in os.listdir(c):                                                     # un byte in più, un file in meno
            with open(os.path.join(c, nome), "ab") as fh:
                fh.write(b" ")
            rc, err = self.esegui(self.X, "--verifica", "traces_dds_v4", c)
            self.assertEqual((rc, "sha256 diverso" in err), (2, True), nome)
            with open(os.path.join(c, nome), "wb") as fh:
                fh.write(self.corpi[nome.rpartition(".")[0]])
            os.rename(os.path.join(c, nome), os.path.join(c, "via"))
            self.assertEqual(self.esegui(self.X, "--verifica", "traces_dds_v4", c)[0], 2, nome)
            os.rename(os.path.join(c, "via"), os.path.join(c, nome))
        self.assertEqual(self.esegui(self.X, "--verifica", "traces_dds_v4", c)[0], 0)
        self.corpi["xsd=1"] = b"<cambiato/>"                                           # la fonte è cambiata: fermo
        self.assertEqual(self.esegui(self.X, "traces_dds_v4", os.path.join(self.d, "c2"))[0], 2)
        for argv in ((), ("traces_dds_v4",), ("traces_dds_v4", c, "x"), ("traces_novita", c), ("non_esiste", c), ("--verifica", c)):
            self.assertEqual(self.esegui(self.X, *argv)[0], 2, argv)

    def test_file(self):
        f = os.path.join(self.d, "f")
        self.assertEqual(self.esegui(self.F, "--verifica", "traces_novita", f)[0], 2)          # il file non c'è
        self.assertEqual(self.esegui(self.F, "traces_novita", f)[0], 0)
        self.assertEqual(self.esegui(self.F, "--verifica", "traces_novita", f)[0], 0)
        rc, err = self.esegui(self.F, "traces_novita", f)                               # mai sopra un file che c'è
        self.assertEqual((rc, err.startswith("fermo: ")), (2, True))
        with open(f, "ab") as fh:
            fh.write(b" ")
        rc, err = self.esegui(self.F, "--verifica", "traces_novita", f)
        self.assertEqual((rc, "sha256 diverso" in err), (2, True))
        self.corpi["file"] = b"cambiato"
        g = os.path.join(self.d, "g")
        self.assertEqual(self.esegui(self.F, "traces_novita", g)[0], 2)
        self.assertFalse(os.path.exists(g))
        for argv in ((), ("traces_novita",), ("traces_novita", g, "x"), ("traces_dds_v4", g), ("traces_regole", g), ("--verifica", g)):
            self.assertEqual(self.esegui(self.F, *argv)[0], 2, argv)                    # traces_regole: nello stato non c'è


if __name__ == "__main__":
    unittest.main()
