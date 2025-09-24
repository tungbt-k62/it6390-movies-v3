import os, glob, math, time, requests
import pandas as pd
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, XSD
from tqdm import tqdm

# ====== ENV & Namespaces ======
DATA = "/data"
EX_BASE = os.getenv("EX_BASE", "https://lod.example.org/")
WD_SPARQL = os.getenv("WIKIDATA_SPARQL", "https://query.wikidata.org/sparql")

EX      = Namespace(EX_BASE)
SCHEMA  = Namespace("https://schema.org/")
FOAF    = Namespace("http://xmlns.com/foaf/0.1/")
OWL     = Namespace("http://www.w3.org/2002/07/owl#")

OUT_BASE = os.path.join(DATA, "movies_base.nt")
OUT_RAT  = os.path.join(DATA, "movies_ratings.nt")

# ====== Helpers ======
def tt_id(imdb_numeric):
    n = str(int(imdb_numeric))
    return "tt" + n.zfill(7)

def nm_uri(nconst):  return URIRef(f"{EX}person/{nconst}")
def mv_uri(movieId): return URIRef(f"{EX}movie/{movieId}")
def user_uri(uid):   return URIRef(f"{EX}user/{uid}")
def rating_uri(uid, mid, ts): return URIRef(f"{EX}rating/{uid}-{mid}-{ts}")
def imdb_url(tt):    return URIRef(f"https://www.imdb.com/title/{tt}")

def find_movielens_dir():
    root = os.path.join(DATA, "movielens")
    direct = os.path.join(root, "movies.csv")
    if os.path.exists(direct):
        return root
    for p in glob.glob(os.path.join(root, "*")):
        if os.path.isdir(p) and os.path.exists(os.path.join(p, "movies.csv")):
            return p
    raise FileNotFoundError("Không thấy movies.csv trong /data/movielens hoặc thư mục con (ml-*)")

def fetch_wikidata_qids(tt_ids):
    """Map IMDb tt... -> wikidata QID qua P345 (chunked)"""
    if not tt_ids:
        return {}
    mapping = {}
    B = 200
    headers = {
        "Accept": "application/sparql-results+json",
        "User-Agent": "lod-movies-etl/1.0 (https://lod.example.org/)"
    }
    for i in range(0, len(tt_ids), B):
        chunk = tt_ids[i:i+B]
        values = " ".join(f'"{t}"' for t in chunk)
        q = f"""
        SELECT ?imdb ?item WHERE {{
          ?item wdt:P345 ?imdb .
          VALUES ?imdb {{ {values} }}
        }}
        """
        try:
            r = requests.get(WD_SPARQL, params={"query": q}, headers=headers, timeout=60)
            r.raise_for_status()
            for b in r.json()["results"]["bindings"]:
                imdb = b["imdb"]["value"]
                item = b["item"]["value"]  # http://www.wikidata.org/entity/Qxxxx
                mapping[imdb] = item
            time.sleep(0.1)  # lịch sự với endpoint
        except Exception as e:
            print(f"[warn] Wikidata chunk failed: {e}. Continue without this chunk.")
    return mapping

def parse_year_from_title(title):
    if isinstance(title, str) and title.strip().endswith(")"):
        try:
            y = title.strip().split("(")[-1].replace(")","")
            if y.isdigit():
                return y
        except:
            return None
    return None

# ====== Main ======
def main():
    # Dọn file cũ để tránh append trùng khi chạy lại
    for p in (OUT_BASE, OUT_RAT):
        if os.path.exists(p):
            os.remove(p)

    ML_DIR = find_movielens_dir()
    IMDB_DIR = os.path.join(DATA, "imdb")

    # ---- Load MovieLens movies+links ----
    movies  = pd.read_csv(os.path.join(ML_DIR, "movies.csv"))
    links   = pd.read_csv(os.path.join(ML_DIR, "links.csv"))

    df = movies.merge(links, on="movieId", how="left")
    df["year"] = df["title"].apply(parse_year_from_title)
    df["tt"] = df["imdbId"].apply(lambda x: tt_id(x) if isinstance(x, (int, float)) and not math.isnan(x) else None)

    # ---- Build base graph: Movie + sameAs (IMDb) ----
    g = Graph()
    g.bind("ex", EX); g.bind("schema", SCHEMA); g.bind("foaf", FOAF); g.bind("owl", OWL)

    tt_for_wd = []
    for _, row in df.iterrows():
        m = mv_uri(row["movieId"])
        g.add((m, RDF.type, SCHEMA.Movie))
        g.add((m, SCHEMA.name, Literal(row["title"])))
        if isinstance(row.get("genres"), str) and row["genres"] != "(no genres listed)":
            for gen in row["genres"].split("|"):
                g.add((m, SCHEMA.genre, Literal(gen)))
        if row.get("year"):
            g.add((m, SCHEMA.datePublished, Literal(row["year"], datatype=XSD.gYear)))
        if row.get("tt"):
            g.add((m, SCHEMA.sameAs, imdb_url(row["tt"])))
            tt_for_wd.append(row["tt"])

    # ---- Link to Wikidata via P345 ----
    tt_for_wd = sorted(set([t for t in tt_for_wd if t]))
    wdmap = fetch_wikidata_qids(tt_for_wd)
    for tt, quri in wdmap.items():
        mids = df.loc[df["tt"] == tt, "movieId"].tolist()
        for mid in mids:
            g.add((mv_uri(mid), OWL.sameAs, URIRef(quri)))

    # ---- IMDb cast/crew (chỉ load các cột cần để giảm RAM) ----
    # title.principals: tconst, nconst, category
    tp = pd.read_csv(
        os.path.join(IMDB_DIR, "title.principals.tsv"),
        sep="\t", na_values="\\N", usecols=["tconst","nconst","category"], dtype=str
    )
    # name.basics: nconst, primaryName
    nb = pd.read_csv(
        os.path.join(IMDB_DIR, "name.basics.tsv"),
        sep="\t", na_values="\\N", usecols=["nconst","primaryName"], dtype=str
    ).set_index("nconst")["primaryName"].to_dict()

    tt_set = set(x for x in df["tt"].astype(str).tolist() if x and x != "nan")
    tp = tp[tp["tconst"].isin(tt_set)]
    principals = tp[tp["category"].isin(["actor","actress","director"])]

    for _, r in principals.iterrows():
        tconst = r["tconst"]; nconst = r["nconst"]; cat = r["category"]
        mids = df.loc[df["tt"] == tconst, "movieId"].tolist()
        for mid in mids:
            m = mv_uri(mid)
            p = nm_uri(nconst)
            g.add((p, RDF.type, SCHEMA.Person))
            name = nb.get(nconst)
            if isinstance(name, str):
                g.add((p, SCHEMA.name, Literal(name)))
            if cat == "director":
                g.add((m, SCHEMA.director, p))
            else:
                g.add((m, SCHEMA.actor, p))

    # ---- Serialize base triples (Movie/Person/Wikidata links) ----
    open(OUT_BASE, "wb").write(g.serialize(format="nt", encoding="utf-8"))
    print(f"[ok] wrote {OUT_BASE} ({len(g)} triples)")

    # ---- Ratings: stream theo chunks để tiết kiệm RAM ----
    ratings_csv = os.path.join(ML_DIR, "ratings.csv")
    if not os.path.exists(ratings_csv):
        raise FileNotFoundError(f"Missing {ratings_csv}")

    with open(OUT_RAT, "wb") as f_out:
        pass  # tạo file rỗng

    chunk_iter = pd.read_csv(ratings_csv, chunksize=2_000_000, dtype={"userId":"int32","movieId":"int32","rating":"float32","timestamp":"int64"})
    total_rows = 0
    for idx, chunk in enumerate(chunk_iter, start=1):
        g_chunk = Graph()
        g_chunk.bind("ex", EX); g_chunk.bind("schema", SCHEMA)
        for _, r in chunk.iterrows():
            ru = rating_uri(int(r["userId"]), int(r["movieId"]), int(r["timestamp"]))
            g_chunk.add((ru, RDF.type, SCHEMA.Rating))
            g_chunk.add((ru, SCHEMA.itemReviewed, mv_uri(int(r["movieId"]))))
            g_chunk.add((ru, SCHEMA.author, user_uri(int(r["userId"]))))
            g_chunk.add((ru, SCHEMA.ratingValue, Literal(float(r["rating"]), datatype=XSD.float)))
        with open(OUT_RAT, "ab") as f:
            f.write(g_chunk.serialize(format="nt", encoding="utf-8"))
        total_rows += len(chunk)
        print(f"[ratings] chunk {idx:>3} rows={len(chunk):>9} total={total_rows}")

    print(f"[ok] wrote ratings to {OUT_RAT}")

if __name__ == "__main__":
    main()
