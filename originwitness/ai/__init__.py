"""Modulo AI di originwitness: PROPONE soltanto (decisione dell'autore del 1/12/2026). Specifica: originwitness/ai/AI.md.

- ai.spiega: spiegazioni degli esiti in più lingue da un catalogo FISSO (originwitness/ai/catalogo.json); nessun modello al momento
  dell'uso; ogni voce dice se è «approvato» o ancora «proposta».
- ai.proponi: un modello propone casi di prova, traduzioni del catalogo o una correzione dopo un cambiamento segnalato
  dalla sorveglianza; scrive SOLO in originwitness/ai/proposte/, ogni file marcato come proposta di un modello.

Nessun altro modulo del progetto importa ai/ (test: tests/test_ai.py): le proposte non entrano mai nelle prove."""
