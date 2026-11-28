#!/usr/bin/env python3
"""下架一个资源：从 items.json / search.json 移除，bump catalog_version 并重算全部 hash。

用法：python tools/remove_resource.py <resource-id> [new-version] [new-date]

只接受精确 id，不做模糊匹配；找不到或删掉多个都直接失败，避免误伤。
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["items.json", "creators.json", "collections.json",
         "featured.json", "rankings.json", "search.json"]


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def save(name, obj):
    path = ROOT / name
    # 用 bytes 写出：Windows 下 write_text 会翻成 CRLF，CI 的 LF 比对会全文件 diff
    path.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if len(sys.argv) < 2:
        print("usage: remove_resource.py <resource-id> [new-version] [new-date]")
        return 2
    rid = sys.argv[1].strip()
    if not rid or "/" in rid or "\\" in rid:
        print("bad id")
        return 2

    catalog = load("catalog.json")
    old_version = catalog.get("catalog_version")
    version = sys.argv[2] if len(sys.argv) > 2 else None
    if not version:
        # 2026-11-28.1 -> 2026-11-28.2
        head, _, tail = (old_version or "").rpartition(".")
        version = head + "." + str(int(tail or 0) + 1) if head else "2026-01-01.1"
    today = sys.argv[3] if len(sys.argv) > 3 else catalog.get("updated_at")

    items = load("items.json")
    kept = [it for it in items.get("items", []) if it.get("id") != rid]
    removed = len(items.get("items", [])) - len(kept)
    if removed != 1:
        print("expected exactly 1 item with id=%r, found %d; abort" % (rid, removed))
        return 1
    items["items"] = kept
    items["catalog_version"] = version
    hashes = {"items.json": save("items.json", items)}
    counts = {"items.json": len(kept)}

    search = load("search.json")
    for key in ("aliases", "synonyms"):
        bucket = search.get(key)
        if isinstance(bucket, dict) and rid in bucket:
            del bucket[rid]
    search["catalog_version"] = version
    hashes["search.json"] = save("search.json", search)

    # featured.json / rankings.json 理论上不该引用下架资源，兜底清一遍
    for name in ("featured.json", "rankings.json"):
        doc = load(name)
        ids = doc.get("ids")
        if isinstance(ids, list):
            doc["ids"] = [x for x in ids if x != rid]
        ranks = doc.get("rankings")
        if isinstance(ranks, list):
            for r in ranks:
                if isinstance(r.get("items"), list):
                    r["items"] = [e for e in r["items"] if e.get("id") != rid]
        doc["catalog_version"] = version
        hashes[name] = save(name, doc)

    for name in ("creators.json", "collections.json"):
        doc = load(name)
        doc["catalog_version"] = version
        hashes[name] = save(name, doc)
        key = "creators" if name == "creators.json" else "collections"
        if isinstance(doc.get(key), list):
            counts[name] = len(doc[key])

    catalog["catalog_version"] = version
    catalog["updated_at"] = today
    for entry in catalog.get("files", []):
        name = entry.get("name")
        if name in hashes:
            entry["sha256"] = hashes[name]
        if name in counts:
            entry["count"] = counts[name]
    save("catalog.json", catalog)

    print("removed", rid)
    print("version", old_version, "->", version)
    for name in FILES:
        print("  %-18s %s %s" % (name, hashes.get(name, "?"), counts.get(name, "")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
