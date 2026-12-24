#!/usr/bin/env python3
"""EXIF 补扫：Iceland 组 9,833 张原图 → _exif_scan/2026_Jun_Iceland.json
两步走第 1 步：只扫不 merge。增量落盘，断点续扫。"""
import sys, os, json, io, time, re
from pathlib import Path

sys.path.insert(0, os.path.expanduser("~/.hermes/skills/productivity/kashilu-nas/scripts"))
from _core import parse_creds
from ftplib import FTP
from PIL import Image, ExifTags

GROUP_ID = sys.argv[1] if len(sys.argv) > 1 else "2026_Jun_Iceland"
BASE = Path(__file__).parent
SCAN_DIR = BASE / "_exif_scan"
SCAN_DIR.mkdir(exist_ok=True)
OUT = SCAN_DIR / f"{GROUP_ID}.json"
SITE_DATA = BASE / "_site" / "data" / GROUP_ID

# 设备归一化：Model → 简写
def normalize_device(make: str, model: str) -> str:
    m = (model or "").upper()
    if "Z 9" in m or "Z9" in m: return "Z9"
    if "Z 8" in m or "Z8" in m: return "Z8"
    if "Z 7" in m or "Z7" in m: return "Z7"
    if "Z 6" in m or "Z6" in m: return "Z6"
    if "DJI" in (make or "").upper() or "DJI" in m:
        if "POCKET" in m: return "Pocket3" if "3" in m else "Pocket"
        if "AIR" in m: return "Drone-Air"
        if "MINI" in m: return "Drone-Mini"
        if "MAVIC" in m: return "Drone-Mavic"
        return "DJI"
    if "IPHONE" in m or "IPAD" in m: return "iPhone"
    if "GOOGLE" in (make or "").upper() or "Pixel" in m: return "Pixel"
    if "SAMSUNG" in (make or "").upper(): return "Samsung"
    if "SONY" in (make or "").upper() or "ILCE" in m: return "Sony"
    if "CANON" in (make or "").upper() or "EOS" in m: return "Canon"
    return model or make or "Unknown"

# 文件名 fallback
FILENAME_PATTERNS = [
    (r"Z9P|_Z9P|Z9", "Z9"),
    (r"Z8|_Z8", "Z8"), (r"Z7|_Z7", "Z7"), (r"Z6|_Z6", "Z6"),
    (r"POCKET|Pocket", "Pocket"), (r"DRONE|DJI|Mavic|Air", "Drone"),
    (r"iPhone|IPHONE", "iPhone"), (r"Pixel", "Pixel"),
]
def fallback_device(fname: str, path: str) -> str:
    text = (fname + " " + path).upper()
    for pat, dev in FILENAME_PATTERNS:
        if re.search(pat, text): return dev
    return "Unknown"

def extract_exif(img: Image.Image) -> dict:
    exif = img._getexif() if hasattr(img, "_getexif") else img.getexif()
    if not exif:
        return None
    result = {}
    for tag_id, value in exif.items():
        tag = ExifTags.TAGS.get(tag_id, tag_id)
        if tag == "Make": result["make"] = str(value).strip("\x00 ").strip()
        elif tag == "Model": result["model"] = str(value).strip("\x00 ").strip()
        elif tag == "LensModel": result["lens"] = str(value).strip("\x00 ").strip()
        elif tag == "DateTimeOriginal": result["date"] = str(value).replace(":", "-", 2)
        elif tag == "FocalLength":
            try: result["focal_length"] = float(value)
            except: result["focal_length"] = None
        elif tag == "ExposureTime":
            try:
                if isinstance(value, tuple) and value[1]: result["exposure_time"] = round(float(value[0])/float(value[1]), 4)
                else: result["exposure_time"] = float(value)
            except: result["exposure_time"] = None
        elif tag == "FNumber":
            try:
                if isinstance(value, tuple) and value[1]: result["fnumber"] = round(float(value[0])/float(value[1]), 1)
                else: result["fnumber"] = float(value)
            except: result["fnumber"] = None
        elif tag == "ISOSpeedRatings": result["iso"] = value if isinstance(value, int) else (value[0] if isinstance(value, tuple) else None)
        elif tag == "GPSInfo":
            try:
                gps = value
                lat = float(gps[2][0]) + float(gps[2][1])/60 + float(gps[2][2])/3600
                lon = float(gps[4][0]) + float(gps[4][1])/60 + float(gps[4][2])/3600
                if gps[1] == "S": lat = -lat
                if gps[3] == "W": lon = -lon
                result["gps"] = [round(lat, 4), round(lon, 4)]
            except: pass
    return result if result else None

def main():
    # 加载已有进度
    done = {}
    if OUT.exists():
        done = json.loads(OUT.read_text())
        print(f"已有进度: {len(done)} 张")

    # 收集所有要扫的文件
    all_files = []
    for shard in sorted(SITE_DATA.glob("day*.json")):
        records = json.loads(shard.read_text())
        for rec in records:
            key = f"{rec['_path']}/{rec['_file']}"
            if key not in done:
                all_files.append((key, rec["_path"], rec["_file"]))
    print(f"待扫: {len(all_files)} 张")

    if not all_files:
        print("全部已扫完")
        return

    c = parse_creds()
    start = time.time()
    batch = 0

    with FTP("192.168.2.39") as ftp:
        ftp.login(c["USER"], c["PASS"])
        ftp.encoding = "utf-8"
        ftp.sendcmd("OPTS UTF8 ON")
        for i, (key, path, fname) in enumerate(all_files):
            try:
                ftp.cwd(path)
                buf = io.BytesIO()
                ftp.retrbinary(f"RETR {fname}", buf.write)
                buf.seek(0)
                if fname.lower().endswith(('.heic', '.hif')):
                    import pillow_heif
                    pillow_heif.register_heif_opener()
                img = Image.open(buf)
                exif = extract_exif(img)
                if exif:
                    exif["device"] = normalize_device(exif.get("make",""), exif.get("model",""))
                    exif["source"] = "exif"
                else:
                    exif = {"device": fallback_device(fname, path), "source": "filename"}
                done[key] = exif
            except Exception as e:
                done[key] = {"device": fallback_device(fname, path), "source": "filename", "error": str(e)[:100]}

            # 每 200 张落盘
            if (i+1) % 200 == 0:
                OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1))
                elapsed = time.time() - start
                rate = (i+1)/elapsed if elapsed else 0
                eta = (len(all_files)-i-1)/rate if rate else 0
                print(f"[{i+1}/{len(all_files)}] {rate:.1f}/s ETA {eta/60:.0f}min", flush=True)

    OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1))
    print(f"完成: {len(done)} 张, 耗时 {(time.time()-start)/60:.1f}min")
    # 统计
    devices = {}
    sources = {"exif": 0, "filename": 0}
    for v in done.values():
        devices[v["device"]] = devices.get(v["device"], 0) + 1
        sources[v["source"]] = sources.get(v["source"], 0) + 1
    print("设备分布:", json.dumps(devices, ensure_ascii=False))
    print("来源:", sources)

if __name__ == "__main__":
    main()