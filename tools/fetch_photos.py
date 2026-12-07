"""data/photos.js に書いた写真を Wikimedia Commons から photos/ に取り込む。

GitHub Actions（.github/workflows/photos.yml）から動かす。
すでに同じ画像を取り込んでいるときは、もう一度は取りに行かない。
"""
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "photos.js"
OUT = ROOT / "photos"
DONE = OUT / "sources.json"
UA = "eurorail-photo-fetch/1.0 (https://github.com/ma-jin-kun/eurorail; educational site)"


def load_list():
    text = SRC.read_text(encoding="utf-8")
    return json.loads(text[text.index("["): text.rindex("]") + 1])


def main():
    OUT.mkdir(exist_ok=True)
    done = json.loads(DONE.read_text(encoding="utf-8")) if DONE.exists() else {}
    photos = load_list()
    failed = []
    for p in photos:
        dest = OUT / f"{p['id']}.jpg"
        if dest.exists() and done.get(p["id"]) == p["src"]:
            continue
        req = urllib.request.Request(p["src"], headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
        except Exception as e:  # noqa: BLE001
            failed.append(f"{p['id']}: {e}")
            continue
        if not data.startswith(b"\xff\xd8"):
            failed.append(f"{p['id']}: JPEGではない")
            continue
        dest.write_bytes(data)
        done[p["id"]] = p["src"]
        print(f"取り込み {p['id']} {len(data)//1024} KB")
        time.sleep(1)
    # もう使わない写真を消す
    ids = {p["id"] for p in photos}
    for f in OUT.glob("*.jpg"):
        if f.stem not in ids:
            f.unlink()
            done.pop(f.stem, None)
    DONE.write_text(json.dumps(done, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if failed:
        print("取り込めなかった写真:", *failed, sep="\n  ")
        sys.exit(1 if len(failed) == len(photos) else 0)


if __name__ == "__main__":
    main()
