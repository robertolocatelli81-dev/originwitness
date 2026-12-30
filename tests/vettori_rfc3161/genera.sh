#!/bin/sh
# Rifà i vettori di questa cartella con una TSA di prova fatta qui (openssl ts): una radice, un certificato di TSA
# (extendedKeyUsage critico timeStamping, RFC 3161 §2.3) e una risposta per l'impronta della frase di prova dei test.
# Le chiavi private nascono in una cartella temporanea e si cancellano: i vettori non si possono rifirmare.
# Nessun dato di terzi né di persone: i nomi nei certificati sono quelli scritti qui sotto.
# Uso: sh genera.sh   (dentro tests/vettori_rfc3161; poi in tests/test_marca.py aggiornare l'ora attesa, 1798555043)
set -eu
qui=$(cd "$(dirname "$0")" && pwd)
t=$(mktemp -d)
trap 'rm -rf "${t:?}"' EXIT
cd "$t"
impronta=$(printf '%s' 'prova marca dei test 2026-12-29' | openssl dgst -sha256 -r | cut -d' ' -f1)
cat > ts.cnf <<'C'
[req]
distinguished_name = dn
prompt = no
[dn]
CN = placeholder
[radice]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
[tsa_cert]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,timeStamping
[tsa]
default_tsa = tsa1
[tsa1]
dir = .
serial = ./serial
crypto_device = builtin
signer_cert = ./tsa.crt
certs = ./radice.pem
signer_key = ./tsa.key
signer_digest = sha256
default_policy = 2.999.1
digests = sha256
accuracy = secs:1
ordering = no
tsa_name = yes
ess_cert_id_chain = no
ess_cert_id_alg = sha256
C
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout radice.key -out radice.pem -days 7300 \
  -subj "/O=vettori-di-prova-test/CN=Radice di prova dei test (non una CA)" -config ts.cnf -extensions radice 2>/dev/null
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout tsa.key -out tsa.csr \
  -subj "/O=vettori-di-prova-test/CN=TSA di prova dei test (non una TSA)" -config ts.cnf 2>/dev/null
openssl x509 -req -in tsa.csr -CA radice.pem -CAkey radice.key -CAcreateserial -days 7300 -out tsa.crt \
  -extfile ts.cnf -extensions tsa_cert 2>/dev/null
echo 01 > serial
openssl ts -query -digest "$impronta" -sha256 -cert -out q.tsq 2>/dev/null
openssl ts -reply -config ts.cnf -queryfile q.tsq -out r.tsr 2>/dev/null
openssl ts -verify -in r.tsr -digest "$impronta" -CAfile radice.pem > esito.txt 2>&1
grep -q 'Verification: OK' esito.txt
cp radice.pem "$qui/prova_radice.pem"
cp tsa.crt "$qui/prova_tsa.crt"
cp r.tsr "$qui/prova.tsr"
cd "$qui"
sha256sum prova.tsr prova_radice.pem prova_tsa.crt > SHA256SUMS
echo "vettori rifatti per l'impronta $impronta"
