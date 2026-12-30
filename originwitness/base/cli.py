"""Le righe di comando di questo progetto, in un punto solo (29/12/2026): opzioni chiuse, e nessun valore scritto da chi
chiama torna nei messaggi. Un segreto messo per errore al posto di un file finirebbe nel registro di una CI."""
import argparse
import os
import re
import stat

from . import filepriv
from ._nucleo.files import ReadRefused, read_regular


class ArgomentoNonValido(ValueError):
    """Il motivo, con il nome dell'opzione e mai con il suo valore."""


def _con_valore(azione, valori):
    for v in valori if isinstance(valori, list) else [valori]:
        if isinstance(v, str) and not v.strip():          # --opz "$NON_DEFINITA" in uno script
            raise argparse.ArgumentError(azione, "vuole un valore")
    if valori == [] or valori == "--":                    # --opz=-- prima di Python 3.12
        raise argparse.ArgumentError(azione, "vuole un valore")


class _UnaVolta(argparse._StoreAction):
    """argparse di due valori tiene l'ultimo e del primo non dice niente."""

    def __call__(self, parser, namespace, values, option_string=None):
        _con_valore(self, values)
        if option_string is not None:
            if self.dest in parser._date:
                raise argparse.ArgumentError(self, "data più di una volta")
            parser._date.add(self.dest)
        super().__call__(parser, namespace, values, option_string)


class _Ripetibile(argparse._AppendAction):
    def __call__(self, parser, namespace, values, option_string=None):
        _con_valore(self, values)
        super().__call__(parser, namespace, values, option_string)


# i messaggi di argparse che non contengono valori di chi chiama; di ogni altro si dice solo l'opzione
_SICURI = re.compile(r"the following arguments are required: .*|argument [^:]+: (expected [a-z0-9 ]+|not allowed with .*|"
                     r"vuole un valore|data più di una volta)")


class Parser(argparse.ArgumentParser):
    """argparse senza abbreviazioni, con ogni opzione data una volta sola (salvo action="append") e mai vuota."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)      # vale anche per i sottocomandi: sono di questa classe
        for azione in (None, "store"):
            self.register("action", azione, _UnaVolta)
        self.register("action", "append", _Ripetibile)

    def parse_known_args(self, args=None, namespace=None):
        self._date = set()
        return super().parse_known_args(args, namespace)

    def error(self, message):
        if not _SICURI.fullmatch(message):
            m = re.match(r"argument ([^:]+): (invalid choice)?", message)
            scelte = next((a.choices for a in self._actions if a.choices and m and m.group(2)
                           and m.group(1) == argparse._get_action_name(a)), None)
            message = (f"argument {m.group(1)}: valore non ammesso" if m else "argomenti non riconosciuti") + \
                (f" (uno di: {', '.join(map(str, scelte))})" if scelte else "") + ", non ripetuto qui"
        super().error(message)


def motivo(e):
    """Il testo di un errore senza il percorso: str(OSError) lo contiene, e al suo posto può esserci un segreto."""
    if isinstance(e, OSError):
        return e.strerror or type(e).__name__
    return str(e) or type(e).__name__


def leggi(opzione, percorso, massimo):
    """I byte di un file regolare (nucleo, read_regular), con gli errori che nominano l'opzione e non il valore."""
    try:
        return read_regular(percorso, massimo)
    except ReadRefused as e:
        raise ArgomentoNonValido(f"{opzione}: {str(e)[len(percorso) + 2:]}") from None
    except (OSError, ValueError) as e:                     # ValueError: un NUL nel percorso
        raise ArgomentoNonValido(f"{opzione}: {motivo(e)}") from None


def leggi_privato(opzione, percorso, massimo=4096):
    """Come `leggi`, per un segreto: del solo utente che chiama e non attraverso un collegamento (filepriv: modo POSIX,
    lista d'accesso su macOS e Windows)."""
    try:
        fd, prima = filepriv.apri_in_lettura(percorso)
        with os.fdopen(fd, "rb") as fh:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or not filepriv.stesso_file(prima, st):
                raise ArgomentoNonValido("not a regular file")
            perche = filepriv.problema(fd, st)
            if perche:
                raise ArgomentoNonValido(perche)
            dati = fh.read(massimo + 1)
    except filepriv.NonRegolare:
        raise ArgomentoNonValido(f"{opzione}: not a regular file") from None
    except (OSError, ValueError, filepriv.NonPrivato) as e:
        raise ArgomentoNonValido(f"{opzione}: {motivo(e)}") from None
    if len(dati) > massimo:
        raise ArgomentoNonValido(f"{opzione}: over {massimo} bytes")
    return dati
