# etl/enrich_wikidata.py
import os, time, requests
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, XSD

FUSEKI_SPARQL = os.getenv("FUSEKI_SPARQL", "http://fuseki:3030/movies/sparql")
FUSEKI_DATA   = os.getenv("FUSEKI_DATA",   "http://fuseki:3030/movies/data")
FUSEKI_USER   = os.getenv("FUSEKI_USER",   "admin")
FUSEKI_PASS   = os.getenv("FUSEKI_PASSWORD", os.getenv("ADMIN_PASSWORD", "admin123"))

WD_SPARQL     = os.getenv("WIKIDATA_SPARQL", "https://query.wikidata.org/sparql")
EX_BASE       = os.getenv("EX_BASE", "https://lod.example.org/")

SCHEMA = Namespace("https://schema.org/")
OWL    = Namespace("http://www.w3.org/2002/07/owl#")
EX     = Namespace(EX_BASE)

HEADERS = {"Accept": "application/sparql-results+json", "User-Agent": "lod-movies-enrich/1.0"}

def q(query, endpoint=FUSEKI_SPARQL, auth=None):
    r = requests.get(endpoint, params={"query": query}, headers=HEADERS, auth=auth, timeout=120)
    r.raise_for_status()
    return r.json()["results"]["bindings"]

def post_nt(graph_nt: bytes):
    r = requests.post(FUSEKI_DATA, data=graph_nt,
                      headers={"Content-Type": "application/n-triples"},
                      auth=(FUSEKI_USER, FUSEKI_PASS), timeout=900)
    r.raise_for_status()

def wd_fetch_props(qids):
    """Fetch country(P495), language(P364), duration(P2047), genre(P136), poster(P3383)"""
    results = []
    B = 100
    for i in range(0, len(qids), B):
        chunk = qids[i:i+B]
        values = " ".join(f"(wd:{qid})" for qid in chunk)
        query = f"""
        SELECT ?item ?countryLabel ?langLabel ?minutes ?genreLabel ?poster WHERE {{
          VALUES (?item) {{ {values} }}
          OPTIONAL {{ ?item wdt:P495 ?country. }}
          OPTIONAL {{ ?item wdt:P364 ?lang. }}
          OPTIONAL {{
            ?item wdt:P2047 ?d .
            ?d wikibase:quantityAmount ?minutes ; wikibase:quantityUnit ?u .
            FILTER(?u IN (wd:Q7727, wd:Q11574))   # minute or second
            BIND(IF(?u = wd:Q11574, ?minutes/60, ?minutes) AS ?minutes)
          }}
          OPTIONAL {{ ?item wdt:P136 ?genre. }}
          OPTIONAL {{ ?item wdt:P3383 ?poster. }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
        }}
        """
        r = requests.get(WD_SPARQL, params={"query": query, "format":"json"}, headers=HEADERS, timeout=120)
        r.raise_for_status()
        results.extend(r.json()["results"]["bindings"])
        time.sleep(0.1)
    return results

def iso8601_minutes(n):
    m = int(round(float(n)))
    return f"PT{m}M"

def main():
    # Map Movie URI -> QID đã liên kết
    rows = q("""
        PREFIX owl: <http://www.w3.org/2002/07/owl#>
        SELECT ?m ?qid WHERE {
          ?m owl:sameAs ?wd .
          FILTER(STRSTARTS(STR(?wd), "http://www.wikidata.org/entity/"))
          BIND(REPLACE(STR(?wd), ".*/entity/", "") AS ?qid)
        }
    """, auth=(FUSEKI_USER, FUSEKI_PASS))
    if not rows:
        print("[enrich] No wikidata links found.")
        return
    movie_to_qid = { r["m"]["value"]: r["qid"]["value"] for r in rows }
    qids = sorted(set(movie_to_qid.values()))
    print(f"[enrich] fetching props for {len(qids)} QIDs...")

    props = wd_fetch_props(qids)
    by_qid = {}
    for b in props:
        item = b["item"]["value"]; qid = item.rsplit("/",1)[-1]
        d = by_qid.setdefault(qid, {"country": set(), "lang": set(), "genre": set(), "minutes": None, "poster": None})
        if "countryLabel" in b: d["country"].add(b["countryLabel"]["value"])
        if "langLabel" in b:    d["lang"].add(b["langLabel"]["value"])
        if "genreLabel" in b:   d["genre"].add(b["genreLabel"]["value"])
        if "minutes" in b and d["minutes"] is None:
            try: d["minutes"] = float(b["minutes"]["value"])
            except: pass
        if "poster" in b and not d["poster"]:
            from urllib.parse import quote
            d["poster"] = "https://commons.wikimedia.org/wiki/Special:FilePath/" + quote(b["poster"]["value"])

    g = Graph(); g.bind("schema", SCHEMA); g.bind("ex", EX)
    for m_uri, qid in movie_to_qid.items():
        info = by_qid.get(qid); 
        if not info: continue
        m = URIRef(m_uri)
        for c in info["country"]:
            g.add((m, SCHEMA.countryOfOrigin, Literal(c)))
        for l in info["lang"]:
            g.add((m, SCHEMA.inLanguage, Literal(l)))
        for ge in info["genre"]:
            g.add((m, SCHEMA.genre, Literal(ge)))
        if info["minutes"] is not None:
            g.add((m, SCHEMA.duration, Literal(iso8601_minutes(info["minutes"]), datatype=XSD.duration)))
        if info["poster"]:
            g.add((m, SCHEMA.image, URIRef(info["poster"])))
    post_nt(g.serialize(format="nt", encoding="utf-8"))
    print(f"[enrich] uploaded {len(g)} enrichment triples")

if __name__ == "__main__":
    main()