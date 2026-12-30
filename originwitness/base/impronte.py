"""Impronta con chiave di un identificativo, a due livelli, per non mettere in chiaro in un registro solo in aggiunta
un dato che può essere di una persona (partita IVA di una ditta individuale, codice fiscale, numero di verifica).

    controllo = HMAC-SHA256(chiave dell'operatore, etichetta || "controllo" || NUL || dato)      (64 esadecimali)
    impronta  = HMAC-SHA256(controllo, etichetta || dato)

Nei documenti entra solo l'impronta. A chi controlla UN dato l'operatore mostra il dato e il suo `controllo`, mai la
chiave: gli identificativi sono pochi (le partite IVA con la cifra di controllo giusta sono 10^10), e con la chiave
chi la riceve li prova tutti e legge ogni impronta fatta con quella chiave. Dal `controllo` di un dato non si ricava
niente sugli altri."""
import hashlib
import hmac
import re

MIN_CHIAVE = 32
ESA = re.compile(r"[0-9a-f]{64}")


def controllo(chiave, etichetta, dato):
    if not isinstance(chiave, bytes) or len(chiave) < MIN_CHIAVE:
        raise ValueError(f"chiave: almeno {MIN_CHIAVE} byte")
    return hmac.new(chiave, etichetta + b"controllo\x00" + dato, hashlib.sha256).hexdigest()


def da_controllo(controllo_esa, etichetta, dato):
    if not (isinstance(controllo_esa, str) and ESA.fullmatch(controllo_esa)):
        raise ValueError("controllo: 64 cifre esadecimali minuscole")
    return hmac.new(bytes.fromhex(controllo_esa), etichetta + dato, hashlib.sha256).hexdigest()
