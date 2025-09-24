import os, gzip, shutil, urllib.request, zipfile

BASE = "/data"
os.makedirs(BASE, exist_ok=True)

MV_VARIANT = os.getenv("MOVIELENS_VARIANT", "ml-latest-small")

MV_URLS = {
    "ml-latest-small": "https://files.grouplens.org/datasets/movielens/ml-latest-small.zip",
    "ml-latest":       "https://files.grouplens.org/datasets/movielens/ml-latest.zip",
    "ml-25m":          "https://files.grouplens.org/datasets/movielens/ml-25m.zip",
    "ml-20m":          "https://files.grouplens.org/datasets/movielens/ml-20m.zip",
    "ml-10m":          "https://files.grouplens.org/datasets/movielens/ml-10m.zip",
    "ml-32m":          "https://files.grouplens.org/datasets/movielens/ml-32m.zip",
}

IMDB_FILES = {
    "title.basics.tsv.gz":     "https://datasets.imdbws.com/title.basics.tsv.gz",
    "title.principals.tsv.gz": "https://datasets.imdbws.com/title.principals.tsv.gz",
    "name.basics.tsv.gz":      "https://datasets.imdbws.com/name.basics.tsv.gz",
}

def download(url, dest):
    if os.path.exists(dest):
        print(f"[skip] {dest}")
        return
    print(f"[dl] {url} -> {dest}")
    urllib.request.urlretrieve(url, dest)

def gunzip(path_gz, path_out):
    if os.path.exists(path_out):
        return
    print(f"[unzip] {path_gz} -> {path_out}")
    with gzip.open(path_gz, 'rb') as f_in, open(path_out, 'wb') as f_out:
        shutil.copyfileobj(f_in, f_out)

def unzip_movielens(zip_path, out_dir):
    with zipfile.ZipFile(zip_path, 'r') as z:
        z.extractall(out_dir)
    print(f"[unzip] {zip_path} -> {out_dir}")

def main():
    # MovieLens
    if MV_VARIANT not in MV_URLS:
        raise SystemExit(f"Unsupported MOVIELENS_VARIANT={MV_VARIANT}. Options: {', '.join(MV_URLS)}")
    os.makedirs(os.path.join(BASE, "movielens"), exist_ok=True)
    mv_zip = os.path.join(BASE, f"{MV_VARIANT}.zip")
    download(MV_URLS[MV_VARIANT], mv_zip)
    unzip_movielens(mv_zip, os.path.join(BASE, "movielens"))

    # IMDb
    imdb_dir = os.path.join(BASE, "imdb")
    os.makedirs(imdb_dir, exist_ok=True)
    for fname, url in IMDB_FILES.items():
        gz = os.path.join(imdb_dir, fname)
        download(url, gz)
        gunzip(gz, gz[:-3])

if __name__ == "__main__":
    main()
