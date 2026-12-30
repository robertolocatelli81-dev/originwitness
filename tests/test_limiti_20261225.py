"""Lavoro con un tetto e niente file che non finiscono. Misurato prima della correzione, il 25/12/2026: una prova era riletta
per ogni attestazione che la cita (488 KiB: 22 ms l'una); 200 000 lettere senza @ tenevano originwitness.ai.proponi 209 s;
una FIFO fermava cinque comandi; una marca con 32 MiB in coda era verificata; --chiave-file di ocds usava i primi 4096
byte di un file piu' lungo."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import base64
import hashlib
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(QUI), QUI]
from aiuti import privato  # noqa: E402
from originwitness import fascicolo as F  # noqa: E402
from originwitness.ai import proponi  # noqa: E402
from originwitness.base import registro as R  # noqa: E402
from originwitness.base._nucleo.canonical import canonical_json_jcs  # noqa: E402
from originwitness.legalita import marca, white_list  # noqa: E402

PIVA, CHIAVE = "12345678903", b"k" * 32
IMPRESA = {"schema": "PIVA_IT", "valore": PIVA}


def registro(n, prova, tipo="documento", quando="2026-12-01T10:00:00Z"):
    """un'iscrizione e `n` attestazioni che citano la stessa prova"""
    righe, prev = [], R.ZERO
    for seq in range(1, n + 2):
        ev = {"evento": "iscrizione"} if seq == 1 else {
            "evento": "attestazione", "tipo": tipo, "esito": "positivo", "riferimento": "r", "dichiarante": "operatore", "valido_dal": "2026-01-01",
            "valido_fino": None, "fonte_sha256": hashlib.sha256(prova).hexdigest()}
        ev.update(impresa=IMPRESA, formato=R.FORMATO, seq=seq, registrato=quando, prev=prev)
        ev["hash"] = prev = R._hash(ev)
        righe.append(canonical_json_jcs(ev) + b"\n")
    return b"".join(righe)


class Prove(unittest.TestCase):
    def letture(self, prova, tipo, *chiave):
        """quante volte `prova` si legge in `verifica`, con 40 attestazioni che la citano"""
        corpo = F.crea(registro(40, prova, tipo), "PIVA_IT", PIVA, "2026-12-02", [(F.DOCUMENTO if tipo == "documento" else F.RICEVUTA, prova)])
        with mock.patch.object(F, "_json", side_effect=F._json) as j:
            f = F.verifica(corpo, None, *chiave)
        self.assertEqual(len(f["attestazioni"]), 40)
        return {a["controllo"] for a in f["attestazioni"]}, [c.args[0] for c in j.call_args_list].count(prova)

    def test_una_prova_si_legge_una_volta(self):
        self.assertEqual(self.letture(b'{"a":1}', "documento"), ({"solo_impronta"}, 0))
        self.assertEqual(self.letture(b"testo", "documento"), ({"solo_impronta"}, 0))
        ricevuta = canonical_json_jcs(white_list.ricevuta(
            "https://prefettura.interno.gov.it/x.pdf", b"abc", "2026-12-01T10:00:00Z", {}, "2026-11-30", "iscritti", PIVA,
            CHIAVE, True, "operatore", "2026-12-01T10:00:00Z"))
        self.assertEqual(self.letture(ricevuta, "white_list"), ({"white_list_ricevuta"}, 1))
        self.assertEqual(self.letture(ricevuta, "white_list", CHIAVE), ({"white_list_ricevuta"}, 2))   # e il confronto


class Ingresso(unittest.TestCase):
    def test_lettere_senza_chiocciola(self):
        t = time.monotonic()
        proponi._controlla_ingresso("a" * 200_000)
        self.assertLess(time.monotonic() - t, 20)       # 209 s prima, centesimi adesso

    def test_e_mail_trovate_come_prima(self):
        for testo in ("a@b.it", "scrivi a nome.cognome+x@es-empio.co.uk oggi", "(a@b.c)", "é@b.it", "..a-@b.x", "@@a@b.it", "a@b@c.d"):
            with self.subTest(testo), self.assertRaises(proponi.ProposteNonValide):
                proponi._controlla_ingresso(testo)
        for testo in ("a@b", "@b.it", "a @b.it", "a@.it", "a.b"):
            proponi._controlla_ingresso(testo)


class Marca(unittest.TestCase):
    def test_tetto_della_risposta(self):
        m = {"tipo": "rfc3161", "tsa": "x"}
        ca = os.path.join(QUI, "vettori_rfc3161", "prova_radice.pem")
        al_tetto = base64.b64encode(bytes(marca.MAX_RISPOSTA)).decode()
        self.assertIs(marca.verifica_rfc3161("0" * 64, dict(m, tsr_b64=al_tetto), ca), False)
        with self.assertRaisesRegex(ValueError, "oltre 65536 byte"):
            marca.verifica_rfc3161("0" * 64, dict(m, tsr_b64=al_tetto + "AAAA"), ca)


class Comandi(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d = td.name
        self.chiave = self.file("chiave", CHIAVE)

    def file(self, nome, dati):
        p = os.path.join(self.d, nome)
        with open(p, "wb", opener=privato) as f:
            f.write(dati)
        return p

    def comandi(self, x, chiave_x):
        """ogni comando che legge un file, con `x` al posto del file e `chiave_x` al posto della chiave"""
        ocds = ("originwitness.legalita.ocds", "--url", "https://x.invalid/f", "--cig", "A00000001B")
        return [("originwitness.fascicolo", "verifica", x), ("originwitness.bilancio.gfc", "--file", x),
                (*ocds, "--file", x, "--chiave-file", self.chiave), (*ocds, "--file", self.chiave, "--chiave-file", chiave_x),
                ("originwitness.legalita.controlla_elenco", "--url", "http://x.invalid/", "--elenco", "iscritti", "--piva", PIVA,
                 "--chiave-file", chiave_x, "--salva", os.path.join(self.d, "mai-scritto"))]

    def esegui(self, argv):
        r = subprocess.run([sys.executable, "-m", *argv], cwd=os.path.dirname(QUI), capture_output=True, timeout=15)
        return r.returncode, r.stderr.decode("utf-8", "replace")

    def test_una_fifo_non_ferma_il_comando(self):
        fifo = os.devnull                                    # Windows non ha FIFO nelle cartelle: li' il dispositivo NUL
        if hasattr(os, "mkfifo"):
            fifo = os.path.join(self.d, "fifo")
            os.mkfifo(fifo)
        for argv in self.comandi(fifo, fifo):
            with self.subTest(argv[0]):
                rc, err = self.esegui(argv)
                self.assertEqual(rc, 2, err)
                self.assertIn("not a regular file", err)

    def test_chiave_oltre_4096_byte(self):
        lunga = self.file("lunga", b"k" * 4097)
        for argv in self.comandi(self.chiave, lunga)[3:]:
            with self.subTest(argv[0]):
                rc, err = self.esegui(argv)
                self.assertEqual(rc, 2, err)
                self.assertIn("4096", err)


class TestTettiDichiarati(unittest.TestCase):
    def test_i_numeri_dei_documenti(self):
        """i tetti scritti in README.md, WHITE_LIST.md, GFC.md e norme/sorveglia.py sono quelli del codice"""
        sys.path.insert(0, os.path.join(os.path.dirname(QUI), "norme"))
        import sorveglia
        from originwitness.bilancio import geo, gfc
        from originwitness.legalita import controlla_elenco
        self.assertEqual((controlla_elenco.MAX_DOCUMENTO, gfc.MAX_PIXEL, geo.MAX_CONFRONTI_FILE, sorveglia.MAX_RISPOSTA),
                         (64 << 20, 5_000_000, 100_000_000, 256 << 20))


if __name__ == "__main__":
    unittest.main()
