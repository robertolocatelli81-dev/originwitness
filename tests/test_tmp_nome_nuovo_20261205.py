#!/usr/bin/env python3
"""norme/sorveglia.accetta scrive passando da un file temporaneo (05/12/2026).

Prima: il nome temporaneo era fisso (<stato>.tmp), aperto in scrittura: un link messo a quel nome veniva seguito e il file
puntato sovrascritto, e una scrittura fallita lasciava il temporaneo. Ora il nome è nuovo a ogni scrittura, aperto in
modo esclusivo, e tolto quando la scrittura o il rename falliscono."""
# Dati di prova inventati: imprese, identificativi, persone, documenti, importi. Veri, e nominati dove si usano: norme,
# luoghi, indirizzi di enti pubblici, vettori pubblicati da altri.
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "norme"))
import sorveglia  # noqa: E402


class TmpNewName(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.target = os.path.join(self.d, 'stato.json')

    def _plant(self, victim, name):
        """Un link al file vittima; su Windows (dove un link chiede un privilegio) un collegamento fisico: in tutti e
        due i casi scrivere attraverso il nome cambierebbe la vittima."""
        (os.link if os.name == "nt" else os.symlink)(victim, name)

    def _write(self):
        sorveglia.accetta({"x": "1"}, "test", stato=self.target, registro=os.path.join(self.d, "registro.jsonl"))

    def test_link_at_the_old_fixed_name_is_not_followed(self):
        victim = os.path.join(self.d, "victim")
        with open(victim, "w") as f:
            f.write("untouched")
        self._plant(victim, self.target + ".tmp")
        self._write()
        with open(victim) as f:
            self.assertEqual(f.read(), "untouched")
        self.assertTrue(os.path.isfile(self.target))

    def test_failed_rename_leaves_nothing(self):
        before = sorted(os.listdir(self.d))
        with mock.patch.object(sorveglia.os, "replace", side_effect=OSError("disk")):
            with self.assertRaisesRegex(OSError, "disk"):
                self._write()
        self.assertEqual(sorted(os.listdir(self.d)), before)

    def test_link_at_the_drawn_name_is_refused_and_left(self):
        victim2 = os.path.join(self.d, "victim2")
        with open(victim2, "wb") as f:
            f.write(b"untouched")
        drawn = f"{self.target}.{os.getpid()}.00000000.tmp"
        self._plant(victim2, drawn)
        with mock.patch("os.urandom", return_value=b"\0" * 4), self.assertRaises(FileExistsError):
            self._write()
        self.assertTrue(os.path.lexists(drawn))
        with open(victim2, "rb") as f:
            self.assertEqual(f.read(), b"untouched")

    def test_three_writes_take_three_names(self):
        seen, real = [], os.replace

        def spy(src, dst):
            seen.append(src)
            return real(src, dst)
        with mock.patch("os.replace", side_effect=spy):
            for _ in range(3):
                self._write()
        self.assertEqual(len(set(seen)), 3)        # a name that does not change can be taken before us
        for name in seen:                          # <file>.<pid>.<8 hex digits>.tmp
            self.assertRegex(name[len(self.target):], r"\A\.%d\.[0-9a-f]{8}\.tmp\Z" % os.getpid())
        self.assertEqual(sorted(os.listdir(self.d)), ["registro.jsonl", "stato.json"])

    def test_interrupted_rename_leaves_nothing(self):
        before = sorted(os.listdir(self.d))
        with mock.patch("os.replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self._write()
        self.assertEqual(sorted(os.listdir(self.d)), before)

    def test_file_at_the_drawn_name_is_refused_and_left(self):      # every system: no link needed
        drawn = f"{self.target}.{os.getpid()}.00000000.tmp"
        with open(drawn, "wb") as f:
            f.write(b"untouched")
        with mock.patch("os.urandom", return_value=b"\0" * 4), self.assertRaises(FileExistsError):
            self._write()
        with open(drawn, "rb") as f:
            self.assertEqual(f.read(), b"untouched")

    def test_refused_exclusive_open_keeps_its_own_error(self):      # every system: no permission bits needed
        real = open

        def refuse(name, mode="r", *a, **k):
            if "x" in mode:
                raise PermissionError(13, "refused", name)
            return real(name, mode, *a, **k)
        with mock.patch("builtins.open", side_effect=refuse), self.assertRaises(PermissionError):
            self._write()


if __name__ == "__main__":
    unittest.main()
