#!/usr/bin/env python3
"""Rigenera originwitness/base/confini_paesi.json dalla fonte ne_admin0 di norme/fonti.json (Natural Earth 1:10m admin 0, pubblico
dominio), solo se il file ha lo sha256 dello stato accettato. Strumento di chi mantiene il repo: richiede shapely
(semplificazione; il file nel repo è stato scritto con shapely 2.1.2 / GEOS 3.13.1: un'altra versione può dare
vertici diversi); il controllo in originwitness/bilancio/confini.py usa solo la libreria standard.
Uso: aggiorna_confini.py [file locale già scaricato]   uscita 0 = scritto, 2 = fermo (motivo su stderr)."""
import hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sorveglia as S

BASE = os.path.join(os.path.dirname(S.QUI), "originwitness", "base")
SEMPLIFICAZIONE = 0.01          # gradi (~1,1 km), preserve_topology
VICINO = 0.05                   # gradi: un paese a questa distanza da una zona senza codice ISO ne è un vicino
# codici ISO che Natural Earth disegna dentro la geometria di un altro paese: (paese, riquadri lon/lat). I poligoni
# del paese interamente dentro un riquadro diventano la geometria del codice (e restano anche nel paese: una posizione
# a Cayenne è coerente con GF e con FR, una a Parigi solo con FR). Misurato il 30/11/2026 sul capoluogo di ognuno.
# Tokelau: Natural Earth disegna Atafu e un lembo di Fakaofo, non Nukunonu.
RITAGLI = {"GF": ("FR", [(-55.0, 2.0, -51.0, 6.0)]), "GP": ("FR", [(-62.0, 15.8, -60.9, 16.6)]),
           "MQ": ("FR", [(-61.3, 14.3, -60.7, 15.0)]), "RE": ("FR", [(55.1, -21.5, 55.9, -20.8)]),
           "YT": ("FR", [(44.9, -13.1, 45.4, -12.5)]),
           "SJ": ("NO", [(10.0, 74.0, 35.0, 81.0), (-9.5, 70.7, -7.5, 71.3)]), "BV": ("NO", [(3.0, -54.6, 3.7, -54.2)]),
           "BQ": ("NL", [(-68.5, 11.9, -68.1, 12.4), (-63.3, 17.55, -63.15, 17.7), (-63.05, 17.4, -62.9, 17.55)]),
           "CC": ("AU", [(96.7, -12.3, 97.0, -11.7)]), "CX": ("AU", [(105.4, -10.7, 105.8, -10.3)]),
           "TK": ("NZ", [(-173.0, -10.0, -171.0, -8.0)])}
# zone che Natural Earth (confini di fatto) disegna nel secondo paese e che ISO 3166-1 e l'Unione attribuiscono al
# primo (decisione dell'autore, 01/12/2026: «linea UE»): la zona passa al primo codice e si toglie dal secondo, così la
# dichiarazione del secondo riceve l'avviso.
# - Crimea e Sebastopoli -> UA: regolamento (UE) n. 692/2014, misure restrittive in risposta all'annessione illegale
#   (in vigore: nessuna abrogazione, ultima modifica reg. (UE) 2025/401; Cellar letto l'1/12/2026). Natural Earth la
#   disegna come poligono a sé della Russia: si prendono solo i poligoni russi INTERI nel riquadro («interi»), perché
#   il riquadro taglia anche due punte della penisola di Taman, che è Russia (misurato: 3 pezzi, 2 di Taman).
# - Sahara occidentale a sud di 27°40'N -> EH: territorio distinto dal Marocco (Corte di giustizia, C-104/16 P, punto
#   92), origine dei prodotti «il solo Sahara occidentale» (C-399/22, 4/10/2024); taglio sul parallelo («taglio»).
CONTESE = {"UA": ("RU", (32.3, 44.2, 36.7, 46.3), "interi"), "EH": ("MA", (-17.5, 20.5, -8.6, 27.6667), "taglio")}


def anelli_interi(geom):
    polys = [geom] if geom.geom_type == "Polygon" else list(geom.geoms)
    out = []
    for p in polys:
        for r in [p.exterior, *p.interiors]:
            c = list(r.coords)[:-1]                        # anello chiuso implicito
            if len(c) >= 3:
                out.append([v for x, y in c for v in (round(x * 1e4), round(y * 1e4))])
    return out


def main(argv):
    from shapely.geometry import box, shape                    # solo qui: il resto del repo resta senza dipendenze
    from shapely.ops import unary_union
    fonte = {f["id"]: f for f in S.carica_fonti(open(S.FONTI, encoding="utf-8").read())}["ne_admin0"]
    atteso = json.load(open(S.STATO, encoding="utf-8")).get("ne_admin0")
    if not atteso:
        print("fermo: ne_admin0 non è nello stato accettato (sorveglia.py check, poi accetta)", file=sys.stderr)
        return 2
    try:
        corpo = open(argv[1], "rb").read() if len(argv) > 1 else S.scarica(fonte["url"], timeout=900)
    except (OSError, S.Illeggibile) as e:
        print(f"fermo: {e}", file=sys.stderr)
        return 2
    if hashlib.sha256(corpo).hexdigest() != atteso["sha256"]:
        print("fermo: il file ha uno sha256 diverso dallo stato accettato", file=sys.stderr)
        return 2
    iso = set(json.load(open(os.path.join(BASE, "paesi_iso3166.json"), encoding="utf-8"))["codici"])
    per_codice, senza = {}, []                            # senza: zone che Natural Earth lascia senza codice ISO
    for f in json.loads(corpo)["features"]:
        c = f["properties"]["ISO_A2_EH"]
        if c in iso:                                      # -99 (senza codice) e XK (non ISO): zone non controllabili
            per_codice.setdefault(c, []).append(shape(f["geometry"]))
        else:
            senza.append((f["properties"]["ADMIN"], shape(f["geometry"])))
    mancanti = iso - set(per_codice)
    if mancanti != set(RITAGLI) or not {da for da, _ in RITAGLI.values()} <= set(per_codice):
        print(f"fermo: codici senza geometria {sorted(mancanti)} diversi dalla tabella dei ritagli", file=sys.stderr)
        return 2
    uniti = {c: unary_union(g) for c, g in per_codice.items()}
    for c, (da, riquadri) in RITAGLI.items():
        pezzi = [p for p in getattr(uniti[da], "geoms", [uniti[da]]) if any(box(*r).contains(p) for r in riquadri)]
        if not pezzi:
            print(f"fermo: nessun poligono di {da} nei riquadri di {c}", file=sys.stderr)
            return 2
        uniti[c] = unary_union(pezzi)
    for c, (da, r, modo) in CONTESE.items():
        riquadro = box(*r)
        if modo == "interi":
            zona = unary_union([g for g in getattr(uniti[da], "geoms", [uniti[da]]) if riquadro.contains(g)])
        else:
            zona = uniti[da].intersection(riquadro)
        if zona.is_empty:
            print(f"fermo: nessuna parte di {da} nel riquadro della zona contesa con {c}", file=sys.stderr)
            return 2
        uniti[c] = unary_union([uniti[c], zona])
        uniti[da] = uniti[da].difference(zona)
    paesi = {c: anelli_interi(g.simplify(SEMPLIFICAZIONE, preserve_topology=True)) for c, g in sorted(uniti.items())}
    d = {"fonte": "ne_admin0", "sha256_fonte": atteso["sha256"], "licenza": "pubblico dominio (Natural Earth)",
         "semplificazione_gradi": SEMPLIFICAZIONE, "unita": 1e-4,
         "ritagli": {c: da for c, (da, _) in sorted(RITAGLI.items())},
         "contese": {c: da for c, (da, _, _) in sorted(CONTESE.items())},
         "senza_codice": [{"nome": n, "vicini": sorted(c for c, u in uniti.items() if u.distance(g) <= VICINO),
                           "anelli": anelli_interi(g.simplify(SEMPLIFICAZIONE, preserve_topology=True))}
                          for n, g in sorted(senza, key=lambda t: t[0])],
         "paesi": paesi}
    with open(os.path.join(BASE, "confini_paesi.json"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(d, separators=(",", ":")) + "\n")
    print(f"{len(paesi)} paesi, {sum(len(a) // 2 for v in paesi.values() for a in v)} vertici")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
