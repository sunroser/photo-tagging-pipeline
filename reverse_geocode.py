#!/usr/bin/env python3
"""反向地理编码：Rosy 地名硬编码 + Nominatim 反查
步骤：
1. Rosy 行程表 37 个地名硬编码（50km 阈值）
2. 剩余唯一坐标走在线 Nominatim（取 county/town，fallback state_district）
3. 结果存 _place_scan/2026_Jun_Iceland.json
"""
import json, math, time, urllib.request, os
from collections import defaultdict
from pathlib import Path

import sys
GROUP = sys.argv[1] if len(sys.argv) > 1 else "2026_Jun_Iceland"
DATA = json.loads(open(f"/home/dave/photo_tagging/_exif_scan/{GROUP}.json").read())
OUT = f"/home/dave/photo_tagging/_place_scan/{GROUP}.json"
os.makedirs(os.path.dirname(OUT), exist_ok=True)

# Rosy 行程表 37 个地名
PLACES = {
    "Reykjavik": (64.1466, -21.9426),
    "Sky Lagoon": (64.0890, -21.9350),
    "Hella": (63.8335, -20.4003),
    "Þingvellir National Park": (64.2559, -21.1300),
    "Laugarvatn Village": (64.2300, -20.9100),
    "Gullfoss Waterfall": (64.3275, -20.1218),
    "Landmannalaugar": (63.9840, -19.6560),
    "Þórsmörk": (63.7300, -19.5100),
    "Seljalandsfoss": (63.6156, -19.9896),
    "Skógafoss": (63.5321, -19.5115),
    "Reynisfjara": (63.4033, -19.0450),
    "Dyrhólaey": (63.4000, -19.1300),
    "Vik": (63.4189, -19.0061),
    "Kirkjubæjarklaustur": (63.7900, -18.0400),
    "Jökulsárlón": (64.0444, -16.1784),
    "Diamond Beach": (64.0440, -16.1600),
    "Fjallsárlón": (64.0250, -16.1550),
    "Hofn": (64.2500, -15.2080),
    "Egilsstaðir": (65.2677, -14.3948),
    "Djúpivogur": (64.8500, -14.2700),
    "Stuðlagil Canyon": (65.2621, -15.3210),
    "Seyðisfjörður": (65.2670, -14.0050),
    "Vestrahorn": (64.2450, -14.4900),
    "Stokksnes": (64.2600, -14.4200),
    "Lake Mývatn": (65.6030, -16.9960),
    "Grjótagjá": (65.6480, -16.7720),
    "Dettifoss": (65.8140, -16.3900),
    "Húsavík": (66.0450, -17.3400),
    "Akureyri": (65.6835, -18.1107),
    "Siglufjörður": (66.1450, -18.9000),
    "Kirkjufell": (64.8640, -23.3070),
    "Grundarfjörður": (64.9270, -23.1200),
    "Selfoss": (63.9365, -21.0023),
}

def haversine(lat1, lon1, lat2, lon2):
    R = 6371
    dlat = math.radians(lat2-lat1); dlon = math.radians(lon2-lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlon/2)**2
    return R * 2 * math.asin(math.sqrt(a))

# 1. 收集唯一坐标
uniq_gps = {}
for k, v in DATA.items():
    if v.get("gps"):
        lat, lon = v["gps"]
        key = f"{lat:.4f},{lon:.4f}"
        uniq_gps[key] = (lat, lon)

print(f"唯一坐标: {len(uniq_gps)} 个")

# 2. 先硬编码匹配 Rosy 地名（仅 Iceland 有行程表；其他组全走 Nominatim）
PLACES = PLACES if GROUP == "2026_Jun_Iceland" else {}
result = {}
need_nominatim = []
for key, (lat, lon) in uniq_gps.items():
    best, bestd = None, 999
    for name, (plat, plon) in PLACES.items():
        dist = haversine(lat, lon, plat, plon)
        if dist < bestd:
            bestd, best = dist, name
    if bestd <= 50:
        result[key] = {"place": best, "source": "rosy_itinerary", "dist_km": round(bestd,1)}
    else:
        need_nominatim.append((key, lat, lon))

print(f"Rosy 地名匹配: {len(result)} 个坐标")
print(f"待 Nominatim 反查: {len(need_nominatim)} 个坐标")

# 3. 在线 Nominatim 反查
def nominatim(lat, lon):
    url = f"https://nominatim.openstreetmap.org/reverse?lat={lat}&lon={lon}&format=json&zoom=10"
    req = urllib.request.Request(url, headers={"User-Agent": "photo-index/1.0"})
    try:
        r = urllib.request.urlopen(req, timeout=10)
        d = json.loads(r.read())
        addr = d.get("address", {})
        # 优先 town > county > village > state_district
        for field in ("town", "village", "county", "city", "municipality", "state_district"):
            if field in addr:
                return addr[field], field
        # fallback: display_name 第一段
        dn = d.get("display_name", "")
        if dn:
            return dn.split(",")[0].strip(), "display_name"
        return None, None
    except Exception as e:
        print(f"  ERROR {lat},{lon}: {e}")
        return None, None

t0 = time.time()
for i, (key, lat, lon) in enumerate(need_nominatim):
    name, field = nominatim(lat, lon)
    if name:
        result[key] = {"place": name, "source": "nominatim", "field": field}
    else:
        result[key] = {"place": "Unknown", "source": "nominatim_fail"}
    if (i+1) % 50 == 0:
        elapsed = time.time() - t0
        eta = (len(need_nominatim) - i - 1) * 1.1
        print(f"[{i+1}/{len(need_nominatim)}] {elapsed:.0f}s elapsed, ETA {eta:.0f}s")
    time.sleep(1.1)

# 4. 存结果
with open(OUT, "w") as f:
    json.dump(result, f, ensure_ascii=False, indent=1)

print(f"\n完成: {len(result)} 个坐标 -> {OUT}")
# 统计
from collections import Counter
src = Counter(v["source"] for v in result.values())
print(f"来源分布: {dict(src)}")
place_count = Counter(v["place"] for v in result.values())
print(f"Top 15 地名:")
for p, c in place_count.most_common(15):
    print(f"  {p}: {c} 个坐标")