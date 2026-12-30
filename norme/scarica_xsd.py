#!/usr/bin/env python3
"""Scarica gli XSD di un servizio TRACES seguito in norme/fonti.json, e controlla che ognuno abbia lo sha256 dello stato
accettato (norme/stato.json). Uso: scarica_xsd.py [--verifica] <id-fonte> <cartella>   uscita 0 = tutti uguali, 2 = altrimenti.
Con --verifica non scarica: rilegge i file che ci sono già (per esempio da una cache) e li confronta con gli stessi sha256.
Gli XSD non stanno nel repo: si scaricano dalla fonte ufficiale e si confrontano con le impronte."""
import hashlib, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sorveglia as S


def main(argv):
    verifica = argv[1:2] == ["--verifica"]
    argv = argv[:1] + argv[2:] if verifica else argv
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    fonti = {f["id"]: f for f in S.carica_fonti(open(S.FONTI, encoding="utf-8").read())}
    f = fonti.get(argv[1])
    if not f or f["tipo"] != "xsd":
        print(f"fermo: {argv[1]!r} non è una fonte xsd", file=sys.stderr)
        return 2
    attese = json.load(open(S.STATO, encoding="utf-8"))[argv[1]]
    if not verifica:
        os.makedirs(argv[2], exist_ok=True)
    try:
        for nome, h in sorted(attese.items()):
            if not re.fullmatch(r"(xsd|wsdl)(=[0-9]+)?", nome):      # il nome diventa un nome di file: mai un percorso
                print(f"fermo: {nome!r} non è il nome di uno schema (xsd=N, wsdl, wsdl=N)", file=sys.stderr)
                return 2
            file = os.path.join(argv[2], f"{nome}.{'wsdl' if nome.startswith('wsdl') else 'xsd'}")
            if verifica:
                with open(file, "rb") as fh:
                    corpo = fh.read()
            else:
                corpo = S.scarica(f"{f['url']}?{nome}")
            if hashlib.sha256(corpo).hexdigest() != h:
                print(f"fermo: {nome} ha uno sha256 diverso dallo stato accettato", file=sys.stderr)
                return 2
            if not verifica:
                with open(file, "wb") as fh:
                    fh.write(corpo)
    except (S.Illeggibile, OSError) as e:
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    print(f"{len(attese)} file in {argv[2]}, sha256 come nello stato accettato")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
