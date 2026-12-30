"""Un file nuovo del solo proprietario, mai sopra uno che c'è: per i segreti (seme, controllo di una partita IVA) e
per i documenti con dati di persone (l'elenco di una prefettura salvato)."""
import os

from . import filepriv


def scrivi_tutto(fd, dati):
    """os.write può scrivere meno byte di quelli chiesti: si continua finché ci sono, poi fsync."""
    resto = memoryview(dati)
    while resto:
        resto = resto[os.write(fd, resto):]
    os.fsync(fd)


def scrivi(percorso, dati):
    """Il file nasce privato (filepriv.crea_privato: O_EXCL e 0600, su Windows ACL del solo utente; mai attraverso un
    collegamento, e i permessi si rileggono). O è intero o non c'è."""
    try:
        fd = filepriv.crea_privato(percorso)
    except filepriv.NonPrivato as e:
        raise OSError(None, str(e)) from None
    try:
        try:
            scrivi_tutto(fd, dati)
        finally:
            os.close(fd)
    except BaseException:
        os.remove(percorso)
        raise
