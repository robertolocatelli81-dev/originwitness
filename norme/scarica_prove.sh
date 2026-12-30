#!/bin/sh
# I file di terzi che i test leggono, nella cartella `fonti` di dove si lancia, ognuno con lo sha256 dello stato accettato
# (norme/stato.json). Se la cartella c'è già (dalla cache della CI) non scarica niente, ma rilegge ogni file e lo confronta
# con lo stesso sha256: una cache non è una fonte, e chi può scriverla non decide che cosa leggono i test. La cartella
# nasce intera o non nasce.
# Uso: sh norme/scarica_prove.sh
set -eu
p=$(command -v python || command -v python3)
if [ -d fonti ]; then d=fonti; m=--verifica; else d=fonti.parziale; m=; rm -rf "${d:?}"; mkdir -p "$d/pq"; fi
"$p" norme/scarica_xsd.py $m traces_dds_v4 "$d/xsd_dds_v4"
"$p" norme/scarica_xsd.py $m traces_sd_v4 "$d/xsd_sd_v4"
"$p" norme/scarica_file.py $m gs1_eudr_schema "$d/gs1_eudr_schema.json"
# vettori W3C Quantum-Resistant Cryptosuites al commit fissato
for id in w3c_pq_mldsa44_jcs w3c_pq_mldsa44_rdfc w3c_pq_slhdsa128_jcs w3c_pq_slhdsa128_rdfc w3c_pq_chiavi_slhdsa \
          w3c_pq_mldsa65_jcs w3c_pq_mldsa65_rdfc w3c_pq_chiavi_mldsa w3c_pq_hash_data; do
  "$p" norme/scarica_file.py $m "$id" "$d/pq/$id.json"
done
[ -n "$m" ] || mv "$d" fonti
