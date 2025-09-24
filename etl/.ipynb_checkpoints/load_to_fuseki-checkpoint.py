import os, requests

FUSEKI_DATA = os.getenv("FUSEKI_DATA", "http://fuseki:3030/movies/data")
FILES = ["/data/movies_base.nt", "/data/movies_ratings.nt"]

FUSEKI_USER = os.getenv("FUSEKI_USER", "admin")
FUSEKI_PASSWORD = os.getenv("FUSEKI_PASSWORD", os.getenv("ADMIN_PASSWORD", "admin123"))

def upload(path):
    if not os.path.exists(path):
        print(f"[skip] {path} not found")
        return
    ctype = "application/n-triples" if path.endswith(".nt") else "text/turtle"
    with open(path, "rb") as f:
        r = requests.post(
            FUSEKI_DATA,
            headers={"Content-Type": ctype},
            data=f.read(),
            timeout=1800,
            auth=(FUSEKI_USER, FUSEKI_PASSWORD)  # <-- Basic Auth
        )
        r.raise_for_status()
    print(f"[ok] uploaded {os.path.basename(path)}")

def main():
    for p in FILES:
        upload(p)

if __name__ == "__main__":
    main()
