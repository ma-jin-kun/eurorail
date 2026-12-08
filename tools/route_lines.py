"""白地図の線を、OpenStreetMap の本当の線路の位置に合わせる。

data/geo_in.json（おおよその経由地点）を読み、Overpass API から周りの線路を取り、
線路のつながりをたどって経路を求め、data/geo_out.json に書く。
GitHub Actions（.github/workflows/geometry.yml）から動かす。

- 高速新線：highspeed=yes か最高速度の高い線路を優先してたどる。
  そこから外れた部分（駅に入る在来線など）は「乗り入れ区間」として別に記録する。
- 改良線：本線（usage=main）を優先してたどる。
- 建設中：railway=construction を優先。見つからないときは、おおよその形のまま。
- 計画中：本当の線路がないので、おおよその形のまま。
- conns：高速線と駅をつなぐ在来線（高速列車が走る区間）。
"""
import heapq
import json
import math
import os
import pathlib
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
IN = ROOT / "data" / "geo_in.json"
OUT = ROOT / "data" / "geo_out.json"
UA = "eurorail-geometry/1.0 (https://github.com/ma-jin-kun/eurorail; educational site)"
EPS = ["https://overpass-api.de/api/interpreter", "https://lz4.overpass-api.de/api/interpreter",
       "https://z.overpass-api.de/api/interpreter"]


def log(*a):
    print(*a, flush=True)


def overpass(q):
    wait = 20
    for attempt in range(14):
        ep = EPS[attempt % len(EPS)]
        try:
            req = urllib.request.Request(ep, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=300) as r:
                t = r.read()
            if t[:1] == b"{":
                return json.loads(t)
            log("  返事がJSONではない", ep, t[:120])
        except Exception as e:  # noqa: BLE001
            log("  失敗", ep, str(e)[:120])
        time.sleep(wait)
        wait = min(wait * 1.5, 180)
    raise RuntimeError("Overpass に何度もつながらない")


def km(a, b):
    la = math.radians((a[0] + b[0]) / 2)
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 111.2 * math.cos(la))


def plen(pts):
    return sum(km(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def densify(pts, step):
    out = [pts[0]]
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        n = max(1, math.ceil(km(a, b) / step))
        for k in range(1, n + 1):
            out.append((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n))
    return out


def maxspeed(tags):
    best = 0
    for part in str(tags.get("maxspeed", "")).replace(",", ";").split(";"):
        digits = "".join(ch for ch in part if ch.isdigit())
        if digits:
            v = int(digits)
            if "mph" in part:
                v = int(v * 1.609)
            best = max(best, v)
    return best


def weight(tags, kind, v):
    """(重み, 高速線そのものか) を返す。重みが小さいほど優先してたどる"""
    rw = tags.get("railway")
    ms = maxspeed(tags)
    hs = tags.get("highspeed") == "yes"
    usage = tags.get("usage", "")
    if kind in ("高速新線", "一部開業") and v < 200 and rw == "rail":
        return 1.0, True  # 英仏海峡トンネルのように速度の低い線は、線路そのものをたどる
    if kind in ("高速新線", "一部開業"):
        thr = 200 if v >= 250 else 160 if v >= 200 else 100
        if rw == "rail" and (hs or ms >= thr):
            return 1.0, True
        if rw == "rail":
            return 3.0, False
        if rw == "construction":
            return 8.0, False
        return 25.0, False
    if kind == "改良線":
        if rw == "rail" and (hs or ms >= 140 or usage == "main"):
            return 1.0, True
        if rw == "rail":
            return 2.0, False
        return 12.0, False
    if kind == "建設中":
        if rw == "construction":
            return 1.0, True
        if rw == "rail" and (hs or ms >= 200):
            return 1.3, True
        if rw == "proposed":
            return 2.0, True
        if rw == "rail":
            return 3.0, False
        return 25.0, False
    # conn：在来線をたどる
    if rw == "rail" and (usage == "main" or hs or ms >= 120):
        return 1.0, False
    if rw == "rail":
        return 1.6, False
    return 30.0, False


def query(pts, R):
    dense = densify(pts, max(2.0, R / 1000 * 0.8))
    if len(dense) > 220:
        dense = dense[:: math.ceil(len(dense) / 220)] + [dense[-1]]
    coords = ",".join(f"{p[0]:.5f},{p[1]:.5f}" for p in dense)
    q = (f'[out:json][timeout:240];way(around:{R},{coords})["railway"~"^(rail|construction|proposed)$"]'
         f'["service"!~"^(yard|siding)$"]["usage"!~"^(industrial|military|test|tourism)$"];out body geom;')
    if LOCAL:
        return query_local(pts, R)
    return overpass(q)


# ---- 手元の OSM データ（tools/fetch_rail_osm.sh で作る）を使うとき ----
LOCAL = None


def load_local(path):
    ways, grid, pts = [], {}, []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.lstrip("\x1e").strip()
            if not line:
                continue
            ft = json.loads(line)
            g, p = ft.get("geometry") or {}, ft.get("properties") or {}
            if g.get("type") == "Point":
                if p.get("railway") in ("station", "halt") and "subway" not in p and \
                        p.get("station") not in ("subway", "light_rail", "monorail"):
                    pts.append((g["coordinates"][1], g["coordinates"][0], p.get("name", "?")))
                continue
            if g.get("type") != "LineString" or p.get("railway") not in ("rail", "construction", "proposed"):
                continue
            if p.get("service") in ("yard", "siding") or p.get("usage") in ("industrial", "military", "test", "tourism"):
                continue
            coords = [(c[1], c[0]) for c in g["coordinates"]]
            tags = {k: p[k] for k in ("railway", "highspeed", "maxspeed", "usage", "service", "name", "tunnel") if k in p}
            i = len(ways)
            ways.append((coords, tags))
            for c in {(math.floor(la * 10), math.floor(lo * 10)) for la, lo in coords}:
                grid.setdefault(c, []).append(i)
    log(f"手元のデータ: 線路 {len(ways)} 本、駅 {len(pts)}")
    return ways, grid, pts


def query_local(pts, R):
    ways, grid, _ = LOCAL
    rk = R / 1000
    dense = densify(pts, max(0.5, rk / 2))
    cand = set()
    for la, lo in dense:
        mla = rk / 111.2 + 0.1
        mlo = rk / (111.2 * max(0.2, math.cos(math.radians(la)))) + 0.1
        for ci in range(math.floor((la - mla) * 10), math.floor((la + mla) * 10) + 1):
            for cj in range(math.floor((lo - mlo) * 10), math.floor((lo + mlo) * 10) + 1):
                cand.update(grid.get((ci, cj), ()))
    dg = {}
    for la, lo in dense:
        x, y = lo * 111.2 * math.cos(math.radians(la)), la * 111.2
        dg.setdefault((math.floor(x / rk), math.floor(y / rk)), []).append((x, y))

    def near(la, lo):
        x, y = lo * 111.2 * math.cos(math.radians(la)), la * 111.2
        cx, cy = math.floor(x / rk), math.floor(y / rk)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for px, py in dg.get((cx + i, cy + j), ()):
                    if (px - x) ** 2 + (py - y) ** 2 <= rk * rk:
                        return True
        return False

    els = []
    for i in cand:
        coords, tags = ways[i]
        if any(near(la, lo) for la, lo in coords):
            els.append({"type": "way", "nodes": [(round(la, 7), round(lo, 7)) for la, lo in coords],
                        "geometry": [{"lat": la, "lon": lo} for la, lo in coords], "tags": tags})
    return {"elements": els}


def build_graph(data, kind, v):
    adj = {}
    pos = {}
    tunnel = set()
    for w in data.get("elements", []):
        if w.get("type") != "way" or "geometry" not in w:
            continue
        f, main = weight(w.get("tags", {}), kind, v)
        nodes, geom = w["nodes"], w["geometry"]
        for i, n in enumerate(nodes):
            if geom[i]:
                pos[n] = (geom[i]["lat"], geom[i]["lon"])
        if w.get("tags", {}).get("tunnel") not in (None, "no"):
            tunnel.update(nodes)
        for i in range(len(nodes) - 1):
            a, b = nodes[i], nodes[i + 1]
            if a not in pos or b not in pos:
                continue
            d = km(pos[a], pos[b])
            adj.setdefault(a, []).append((b, d * f, d, main))
            adj.setdefault(b, []).append((a, d * f, d, main))
    build_graph.tunnel = tunnel
    return adj, pos


def nearest(pos, adj, p, prefer_main, limit):
    best, bd = None, 1e9
    for n, q in pos.items():
        if abs(q[0] - p[0]) > 0.15 or abs(q[1] - p[1]) > 0.25:
            continue
        if prefer_main and not any(e[3] for e in adj.get(n, [])):
            continue
        d = km(p, q)
        if d < bd:
            best, bd = n, d
    return (best, bd) if bd <= limit else (None, bd)


def components(adj):
    comp, cid = {}, 0
    for n in adj:
        if n in comp:
            continue
        cid += 1
        stack = [n]
        comp[n] = cid
        while stack:
            u = stack.pop()
            for v, *_ in adj[u]:
                if v not in comp:
                    comp[v] = cid
                    stack.append(v)
    return comp


def candidates(pos, adj, p, limit, prefer_main, station, tunnel_nodes):
    out = []
    for n, q in pos.items():
        if abs(q[0] - p[0]) > 0.25 or abs(q[1] - p[1]) > 0.4:
            continue
        d = km(p, q)
        if d > limit:
            continue
        cost = d
        if prefer_main and not any(e[3] for e in adj.get(n, [])):
            cost += 3
        if station and n in tunnel_nodes:
            cost += 1  # 地下の別の路線（RER など）に吸い付かないように
        out.append((cost, d, n))
    out.sort()
    return out[:5000]


def pick_ends(pos, adj, comp, ca, cb):
    best = None
    besta, bestb = {}, {}
    for c, d, n in ca:
        besta.setdefault(comp[n], (c, d, n))
    for c, d, n in cb:
        bestb.setdefault(comp[n], (c, d, n))
    for k in besta:
        if k in bestb:
            cost = besta[k][0] + bestb[k][0]
            if best is None or cost < best[0]:
                best = (cost, besta[k], bestb[k])
    return best


def dijkstra(adj, s, t):
    dist = {s: 0.0}
    prev = {}
    pq = [(0.0, s)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == t:
            break
        if d > dist.get(u, 1e18):
            continue
        for v, w, L, m in adj.get(u, []):
            nd = d + w
            if nd < dist.get(v, 1e18):
                dist[v] = nd
                prev[v] = (u, L, m)
                heapq.heappush(pq, (nd, v))
    if t not in dist:
        return None
    path = []
    u = t
    while u != s:
        p, L, m = prev[u]
        path.append((p, u, L, m))
        u = p
    return path[::-1]


def simplify(pts, tol):
    if len(pts) < 3:
        return pts
    lat0 = math.radians(pts[0][0])
    xy = [(p[1] * 111.2 * math.cos(lat0), p[0] * 111.2) for p in pts]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = xy[a]
        bx, by = xy[b]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        bi, bd = -1, 0
        for i in range(a + 1, b):
            px, py = xy[i]
            t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
            d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if d > bd:
                bi, bd = i, d
        if bd > tol:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def runs_from_path(path, pos, is_conn):
    runs = []
    for a, b, L, m in path:
        m = False if is_conn else m
        if runs and runs[-1][0] == m:
            runs[-1][1].append(pos[b])
            runs[-1][2] += L
        else:
            runs.append([m, [pos[a], pos[b]], L])
    # 短い切れはしは前後にまとめる（最高速度の記録がない短い区間など）
    changed = True
    while changed and len(runs) > 2:
        changed = False
        for i in range(1, len(runs) - 1):
            if runs[i][2] < 2.0 and runs[i - 1][0] == runs[i + 1][0]:
                runs[i - 1][1] += runs[i][1][1:] + runs[i + 1][1][1:]
                runs[i - 1][2] += runs[i][2] + runs[i + 1][2]
                del runs[i:i + 2]
                changed = True
                break
    return [[1 if m else 0, [[round(p[0], 5), round(p[1], 5)] for p in simplify(ps, 0.12)]] for m, ps, L in runs]


def route_part(wps, kind, v, is_conn):
    """途中の駅（"s" の印）は必ず通るように、駅ごとに区切ってたどる"""
    cut = [0] + [i for i in range(1, len(wps) - 1) if len(wps[i]) > 2 and wps[i][2] == "s"] + [len(wps) - 1]
    if len(cut) == 2:
        return route_piece(wps, kind, v, is_conn)
    runs, info = [], {"st": "ok", "R": 0, "len": 0, "alen": 0, "fr": 0, "snap": []}
    main_len = 0
    fails = []
    for a, b in zip(cut, cut[1:]):
        r = route_piece(wps[a:b + 1], kind, v, is_conn)
        if r.get("st") != "ok":
            # この切れはしだけは、おおよその形（経由地点を結んだ線）にする
            pts = [(w[0], w[1]) for w in wps[a:b + 1]]
            fails.append([a, b, r.get("st")])
            r = {"st": "ok", "R": 0, "len": plen(pts), "alen": plen(pts), "fr": 1.0, "snap": [],
                 "runs": [[0 if is_conn else 1, [[round(p[0], 5), round(p[1], 5)] for p in pts]]]}
        for m, pts in r["runs"]:
            if runs and runs[-1][0] == m:
                runs[-1][1] += pts[1:]
            else:
                runs.append([m, pts])
        info["R"] = max(info["R"], r["R"])
        info["len"] += r["len"]
        info["alen"] += r["alen"]
        main_len += r["fr"] * r["len"]
        info["snap"] += r["snap"]
    info["fr"] = round(main_len / info["len"], 2) if info["len"] else 0
    info["len"] = round(info["len"], 1)
    info["alen"] = round(info["alen"], 1)
    info["runs"] = runs
    if fails:
        info["approx_pieces"] = fails
        if len(fails) == len(cut) - 1:
            return {"st": "mostly_approx", "fails": fails}
    return info


def route_piece(wps, kind, v, is_conn):
    pts = [(w[0], w[1]) for w in wps]
    alen = plen(pts)
    radii = (4000, 10000, 20000, 40000) if is_conn else (3000, 8000, 20000, 40000)
    last = None
    for R in radii:
        data = query(pts, R)
        adj, pos = build_graph(data, "conn" if is_conn else kind, v)
        if not adj:
            last = {"st": "no_data", "R": R}
            continue
        comp = components(adj)
        cands = []
        for i in (0, -1):
            w = wps[i]
            station = len(w) > 2 and w[2] == "s"
            limit = 2.5 if station else 6
            cands.append(candidates(pos, adj, pts[i], limit, not (station or is_conn), station, build_graph.tunnel))
        pe = pick_ends(pos, adj, comp, cands[0], cands[1])
        if pe is None:
            last = {"st": "no_end", "R": R, "n": [len(c) for c in cands]}
            continue
        ends = [(pe[1][2], pe[1][1]), (pe[2][2], pe[2][1])]
        path = dijkstra(adj, ends[0][0], ends[1][0])
        if not path:
            last = {"st": "no_path", "R": R}
            continue
        L = sum(p[2] for p in path)
        main = sum(p[2] for p in path if p[3])
        fr = main / L if L else 0
        ok = L <= alen * 1.5 + 15
        both_st = all(len(w) > 2 and w[2] == "s" for w in (wps[0], wps[-1])) and alen < 40
        if kind in ("高速新線", "一部開業", "建設中") and not is_conn and fr < 0.4 and not both_st:
            ok = False
        info = {"st": "ok" if ok else "suspect", "R": R, "len": round(L, 1), "alen": round(alen, 1), "fr": round(fr, 2),
                "snap": [round(e[1], 2) for e in ends]}
        if ok:
            info["runs"] = runs_from_path(path, pos, is_conn)
            return info
        last = info
        if not LOCAL:
            time.sleep(3)
    return last


def main():
    global LOCAL
    args = sys.argv[1:]
    if args[:1] == ["--local"]:
        LOCAL = load_local(args[1])
        args = args[2:]
    inp = json.loads(IN.read_text(encoding="utf-8"))
    dump = os.environ.get("DUMP", "").split()
    if dump:
        # 調べるために、線のまわりの線路をそのまま書き出す
        d = ROOT / "data" / "debug"
        d.mkdir(exist_ok=True)
        for it in inp["lines"] + inp["conns"]:
            if it["id"] in dump:
                for k, wps in enumerate(it["parts"]):
                    data = query([(w[0], w[1]) for w in wps], 20000)
                    (d / f"{it['id']}-{k}.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
                    log("書き出し", it["id"], k, len(data["elements"]))
        return
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    out.setdefault("lines", {})
    out.setdefault("conns", {})
    only = set(args)
    for kind_key, items in (("lines", inp["lines"]), ("conns", inp["conns"])):
        for it in items:
            iid = it["id"]
            if only and iid not in only:
                continue
            prev = out[kind_key].get(iid, {})
            if not only and prev.get("src") == it and all(x.get("st") in ("ok", "planned") for x in prev.get("parts", [])):
                continue  # 前と同じ入力で、うまくいっていたらやり直さない
            kind = it.get("cat", "conn")
            if kind == "計画中" and kind_key == "lines":
                out[kind_key][iid] = {"src": it, "parts": [{"st": "planned"}]}
                continue
            log(f"{kind_key} {iid} ({kind})")
            parts = []
            for wps in it["parts"]:
                try:
                    parts.append(route_part(wps, kind, it.get("v", 0), kind_key == "conns"))
                except Exception as e:  # noqa: BLE001
                    parts.append({"st": "error", "msg": str(e)[:200]})
                log("   ", {k: v for k, v in parts[-1].items() if k != "runs"})
                if not LOCAL:
                    time.sleep(3)
            out[kind_key][iid] = {"src": it, "parts": parts}
            OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # 駅の位置の点検：近くの OSM の駅と比べる
    if not only and "stations" in inp:
        log("駅の点検")
        if LOCAL:
            els = [{"lat": a, "lon": b, "tags": {"name": n}} for a, b, n in LOCAL[2]]
        else:
            els = None
        q = "[out:json][timeout:240];(" + "".join(
            f'nwr(around:2500,{s[1]},{s[2]})[railway~"^(station|halt)$"][!subway][station!~"subway|light_rail|monorail"];'
            for s in inp["stations"]) + ");out center tags;"
        if els is None:
            els = overpass(q)["elements"]
        res = {}
        for s in inp["stations"]:
            near = []
            for e in els:
                la = e.get("lat", e.get("center", {}).get("lat"))
                lo = e.get("lon", e.get("center", {}).get("lon"))
                if la is None:
                    continue
                d = km((s[1], s[2]), (la, lo))
                if d <= 2.5:
                    near.append((round(d, 2), e.get("tags", {}).get("name", "?"), la, lo))
            near.sort()
            res[s[0]] = near[:3]
        out["stations"] = res
        OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log("おわり")


if __name__ == "__main__":
    main()
