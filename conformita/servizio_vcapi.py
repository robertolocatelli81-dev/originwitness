"""Servizio VC-API locale, SOLO per far girare contro questo progetto le suite di prova ufficiali W3C
(vc-data-model-2.0-test-suite, vc-di-eddsa-test-suite, vc-bitstring-status-list-test-suite). Non è un servizio da
esporre: ascolta solo su 127.0.0.1, con un certificato fatto per la prova e una chiave di prova tenuta in memoria.

    python -m conformita.servizio_vcapi --porta 40443 --cert c.pem --chiave k.pem

Endpoint: POST /credentials/issue, /credentials/verify, /presentations/verify (eddsa-jcs-2022; con il prefisso
/rdfc le stesse con eddsa-rdfc-2022); GET /status/revocation e
/status/suspension (le due liste, firmate); GET /did (la did:key dell'emittente)."""
import json
import ssl
import sys
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

from originwitness.base import cli
from originwitness.base._nucleo.jsonio import json_loads_bounded
from originwitness.vc import credenziale, firma, stato

MAX_CORPO = 4 * 1024 * 1024


class Emittente:
    def __init__(self, base, seme=None):
        self.seme, self.did = (seme, firma.did_key(seme)) if seme else firma.chiave_nuova()
        self.base = base
        self.liste = {s: bytearray(stato.MIN_BIT // 8) for s in ("revocation", "suspension")}
        self.usati = set()
        self.lucchetto = Lock()

    def lista(self, scopo):
        with self.lucchetto:
            c = stato.credenziale_lista(f"{self.base}/status/{scopo}", self.did, scopo, self.liste[scopo],
                                        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            return firma.firma(c, self.seme)

    def emetti(self, c, suite="eddsa-jcs-2022"):
        c = json.loads(json.dumps(c))
        if not isinstance(c, dict):
            raise credenziale.CredenzialeNonValida("credential: oggetto")
        em = c.get("issuer")
        if "issuer" not in c:
            c["issuer"] = self.did
        elif (em.get("id") if isinstance(em, dict) else em) != self.did:
            raise credenziale.CredenzialeNonValida(f"issuer: questo servizio firma solo come {self.did}")
        if "proof" in c:
            raise credenziale.CredenzialeNonValida("la credenziale da firmare non ha già una prova")
        if "credentialStatus" not in c:
            with self.lucchetto:
                i = stato.indice_libero(self.usati)
                self.usati.add(i)
            c["credentialStatus"] = [stato.voce(s, i, f"{self.base}/status/{s}", f"{self.base}/status/{s}#{i}")
                                     for s in ("revocation", "suspension")]
        credenziale.controlla(c, periodo=False)
        return firma.firma(c, self.seme, cryptosuite=suite)

    def carica(self, url):
        for s in self.liste:
            if url == f"{self.base}/status/{s}":
                return self.lista(s)
        if not url.startswith("https://"):
            raise ValueError("solo https")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/vc+ld+json, "
                                                                         "application/json"}), timeout=30) as r:
            return json.loads(r.read(MAX_CORPO))


def gestore(em, registro=None):
    class G(BaseHTTPRequestHandler):
        def _rispondi(self, codice, corpo=None):
            dati = b"" if corpo is None else json.dumps(corpo).encode()
            if registro is not None:       # traccia della prova: richiesta e risposta, una riga JSON per chiamata
                with em.lucchetto, open(registro, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write(json.dumps({"path": self.path, "richiesta": getattr(self, "corpo", None),
                                         "codice": codice, "risposta": corpo}) + "\n")
            self.send_response(codice)
            if corpo is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dati)))
            self.end_headers()
            self.wfile.write(dati)

        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/did":
                return self._rispondi(200, {"id": em.did})
            for s in em.liste:
                if self.path == f"/status/{s}":
                    return self._rispondi(200, em.lista(s))
            self._rispondi(404, {"errors": ["non trovato"]})

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0:
                return self._rispondi(400, {"errors": ["Content-Length non valido"]})
            if n > MAX_CORPO:
                return self._rispondi(413, {"errors": ["corpo troppo grande"]})
            try:
                corpo = self.corpo = json_loads_bounded(self.rfile.read(n), max_depth=64)    # mai RecursionError
                if not isinstance(corpo, dict):
                    raise ValueError("oggetto JSON")
            except ValueError as e:
                return self._rispondi(400, {"errors": [f"JSON non valido: {e}"]})
            opzioni = corpo.get("options") or {}
            suite, percorso = ("eddsa-rdfc-2022", self.path[5:]) if self.path.startswith("/rdfc/") else \
                ("eddsa-jcs-2022", self.path)
            try:
                if percorso == "/credentials/issue":
                    return self._rispondi(201, {"verifiableCredential": em.emetti(corpo.get("credential"), suite)})
                if percorso == "/credentials/verify":
                    r = credenziale.verifica(corpo.get("verifiableCredential"), em.carica)
                    return self._esito(r)
                if percorso == "/presentations/verify":
                    return self._esito(self._presentazione(corpo.get("verifiablePresentation"), opzioni))
            except (credenziale.CredenzialeNonValida, firma.ProvaNonValida, stato.StatoNonValido) as e:
                return self._rispondi(400, {"errors": [str(e)]})
            except Exception as e:   # un ingresso che fa cadere il codice è un difetto: si vede nella risposta
                return self._rispondi(500, {"errors": [f"{type(e).__name__}: {e}"]})
            self._rispondi(404, {"errors": ["non trovato"]})

        def _esito(self, r):
            if r["verified"]:
                return self._rispondi(200, {"verified": True, "checks": ["proof"], "warnings": [], "errors": []})
            self._rispondi(400, {"verified": False, "checks": ["proof"], "warnings": [], "errors": r["errors"]})

        def _presentazione(self, p, opzioni):
            credenziale.controlla_presentazione(p)
            errori = []
            if "proof" in p:
                try:
                    firma.verifica(p, "authentication", opzioni.get("domain"), opzioni.get("challenge"))
                except firma.ProvaNonValida as e:
                    errori.append(str(e))
            elif opzioni.get("challenge") is not None:
                errori.append("presentazione senza prova: challenge richiesto")
            vcs = p.get("verifiableCredential", [])
            for c in vcs if isinstance(vcs, list) else [vcs]:
                errori += credenziale.verifica(c, em.carica)["errors"]
            return {"verified": not errori, "errors": errori}
    return G


def main(argv=None):
    a = cli.Parser()
    a.add_argument("--porta", type=int, default=40443)   # classe-ok: C173 servizio di prova su 127.0.0.1, riga scritta a mano
    a.add_argument("--cert", required=True)
    a.add_argument("--chiave", required=True)
    a.add_argument("--registro", default=None, help="file JSON Lines con richieste e risposte")
    a.add_argument("--seme", default=None, help="file con il seme Ed25519 di prova (32 byte); senza: chiave nuova")
    a = a.parse_args(argv)
    base = f"https://localhost:{a.porta}"
    seme = cli.leggi_privato("--seme", a.seme) if a.seme is not None else None
    em = Emittente(base, seme)
    srv = ThreadingHTTPServer(("127.0.0.1", a.porta), gestore(em, a.registro))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(a.cert, a.chiave)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print(json.dumps({"base": base, "did": em.did}), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
