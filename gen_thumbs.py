#!/usr/bin/env python3
"""Generate 400px thumbnails for all tagged photos.
Thumbs live at _site/thumbs/<group_id>/<subdir>/<basename>_thumb.jpg
(subdir-scoped: 2303 basename collisions across the 52 day dirs).
Resumable: skips existing thumbs. Single thread, low priority.
"""
import os, sys, json, re, glob, time
from concurrent.futures import ThreadPoolExecutor
from ftplib import FTP
from PIL import Image, ImageFile, ImageOps
ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = None

sys.path.insert(0, os.path.expanduser("~/.hermes/skills/productivity/kashilu-nas/scripts"))
from _core import parse_creds

SITE = "/home/dave/photo_tagging/_site"
GROUP_ID = sys.argv[1] if len(sys.argv) > 1 else "2026_Jun_Iceland"
DATA = f"{SITE}/data/{GROUP_ID}"
THUMBS = f"{SITE}/thumbs/{GROUP_ID}"
THUMB_W = 400
CREDS = parse_creds()

def thumb_path(meta_path, fname):
    subdir = meta_path.rstrip("/").split("/")[-1]
    base = fname.rsplit(".", 1)[0]
    return f"{THUMBS}/{subdir}/{base}_thumb.jpg"

def collect_jobs():
    jobs = []
    # Pass 1: detect derived-subdir+basename collisions; later records get a
    # discriminator suffix persisted as _thumb_override (frontend honors it).
    seen = {}
    collisions = 0
    for shard in sorted(glob.glob(f"{DATA}/day*.json")):
        recs = json.load(open(shard))
        changed = False
        for r in recs:
            tp = thumb_path(r["_path"], r["_file"])
            if tp in seen:
                src = r["_path"].rstrip("/").split("/")
                disc = re.sub(r"[^\w.-]", "_", src[-2] if len(src) >= 2 else "alt")[:40]
                tp2 = f"{tp[:-len('_thumb.jpg')]}__{disc}_thumb.jpg"
                r["_thumb_override"] = os.path.relpath(tp2, THUMBS)
                tp = tp2
                collisions += 1
                changed = True
            else:
                seen[tp] = (r["_path"], r["_file"])
        if changed:
            tmp = shard + ".tmp"
            with open(tmp, "w") as f:
                json.dump(recs, f, ensure_ascii=False, indent=2)
            os.replace(tmp, shard)
    if collisions:
        print(f"[WARN] {collisions} thumbnail collision(s); _thumb_override written to shards", flush=True)
    # Pass 2: queue missing thumbs (respecting overrides)
    for shard in sorted(glob.glob(f"{DATA}/day*.json")):
        for r in json.load(open(shard)):
            tp = os.path.join(THUMBS, r["_thumb_override"]) if "_thumb_override" in r \
                else thumb_path(r["_path"], r["_file"])
            if not os.path.exists(tp):
                jobs.append((r["_path"], r["_file"], tp))
    return jobs

def make_one(job):
    meta_path, fname, tp = job
    local_orig = f"/tmp/th_{os.getpid()}_{abs(hash(tp))}"
    try:
        with FTP("192.168.2.39") as ftp:
            ftp.login(CREDS["USER"], CREDS["PASS"])
            ftp.encoding = "utf-8"
            ftp.sendcmd("OPTS UTF8 ON")
            ftp.cwd(meta_path)
            with open(local_orig, "wb") as f:
                ftp.retrbinary(f"RETR {fname}", f.write)
        os.makedirs(os.path.dirname(tp), exist_ok=True)
        if fname.lower().endswith((".heic", ".hif")):
            import pillow_heif
            pillow_heif.register_heif_opener()
        img = Image.open(local_orig)
        # CRITICAL: apply EXIF orientation BEFORE resizing. Without this, photos
        # shot portrait-but-stored-landscape (orientation tag 5/6/7/8) yield a
        # sideways thumbnail, and the vision model then describes it as rotated
        # ("若将图片旋转回正常竖向…"). convert("RGB") also strips the EXIF
        # orientation tag, so the sideways thumb carries no correction signal.
        img = ImageOps.exif_transpose(img)
        img.thumbnail((THUMB_W, THUMB_W))
        img.convert("RGB").save(tp, "JPEG", quality=80)
        return (tp, None)
    except Exception as e:
        return (tp, str(e)[:80])
    finally:
        if os.path.exists(local_orig):
            os.remove(local_orig)

def main():
    jobs = collect_jobs()
    print(f"[{time.strftime('%H:%M:%S')}] thumbs needed: {len(jobs)}", flush=True)
    if not jobs:
        print("all thumbs exist")
        return
    done = err = 0
    t0 = time.time()
    # 3 FTP conns in parallel; NAS disk read is the bottleneck, not CPU
    with ThreadPoolExecutor(max_workers=3) as ex:
        for i, (tp, e) in enumerate(ex.map(make_one, jobs), 1):
            if e:
                err += 1
                print(f"  ERR {tp}: {e}", flush=True)
            else:
                done += 1
            if i % 200 == 0:
                el = time.time() - t0
                print(f"[{time.strftime('%H:%M:%S')}] {i}/{len(jobs)} "
                      f"({done} ok, {err} err, {el/i:.2f}s/img, eta {(len(jobs)-i)*el/i/60:.0f}min)",
                      flush=True)
    print(f"[{time.strftime('%H:%M:%S')}] DONE: {done} ok, {err} err in {(time.time()-t0)/60:.1f}min", flush=True)

if __name__ == "__main__":
    main()