#!/usr/bin/env bash
set -euo pipefail

echo "[1/3] Downloading data (or skipping if already present)..."
python download_data.py

echo "[2/3] Building RDF..."
python build_rdf.py

echo "[3/3] Waiting for Fuseki..."
python - <<'PY'
import os, time, requests
url1 = "http://fuseki:3030/$/ping"
url2 = "http://fuseki:3030/movies"
user = os.getenv("FUSEKI_USER", "admin")
pwd  = os.getenv("FUSEKI_PASSWORD", os.getenv("ADMIN_PASSWORD", "admin123"))
for i in range(120):
    for u in (url1, url2):
        try:
            r = requests.get(u, timeout=2)  # ping không cần auth
            if r.status_code in (200, 401):  # 401 nghĩa là server đã lên, chỉ yêu cầu auth
                raise SystemExit(0)
        except Exception:
            pass
    time.sleep(1)
raise SystemExit("Fuseki not ready after 120s")
PY

echo "[3/3] Loading RDF to Fuseki..."
python load_to_fuseki.py

echo "[4/4] Enriching from Wikidata..."
python enrich_wikidata.py || echo "[warn] enrich step failed, skipping"

echo "[done] Visit SPARQL: http://localhost:3030/movies/sparql"