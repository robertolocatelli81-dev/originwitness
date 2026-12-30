"""Aiuti comuni ai test (non e' un file di test)."""
import os

# Inventati, con le cifre di controllo giuste (ISO 7064 MOD 97-10; Luhn): nessun soggetto vero. La prova su codici veri
# è norme/prova_gleif.py, facoltativa e con la rete
LEI = ("999900INVENTATO00143", "999900INVENTATO00240")
PIVA = ("99999995006", "99999985007")


def privato(percorso, flag):
    """opener di open(): il file nasce 0600, come lo vogliono le righe di comando per una chiave."""
    return os.open(percorso, flag, 0o600)      # classe-ok: C112 file di prova; che sia privato lo controlla il programma che lo legge
