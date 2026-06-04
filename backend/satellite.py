import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from pystac_client import Client
from rasterio.enums import Resampling
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds

STAC_URL = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "satellite_cache"
CACHE_DIR.mkdir(exist_ok=True)
DPR_DIR = CACHE_DIR / "dpr"
DPR_DIR.mkdir(exist_ok=True)

# Real Indian infrastructure AOIs. bbox = [min_lon, min_lat, max_lon, max_lat] WGS84.
# No reported_progress_pct — it must come from an ingested DPR document (see dpr_extractor.py).
PROJECTS = {
    "PRJ-NMA": {
        "id": "PRJ-NMA",
        "name": "Navi Mumbai International Airport",
        "contractor": "Adani Airport Holdings",
        "location": [19.029, 73.074],
        "bbox": [73.060, 19.020, 73.090, 19.040],
        "baseline_date": "2020-12-15",
        "started": "2018-08-01",
    },
    "PRJ-DHL": {
        "id": "PRJ-DHL",
        "name": "Dholera Smart City Activation Area",
        "contractor": "DICDL",
        "location": [22.247, 72.201],
        "bbox": [72.180, 22.230, 72.220, 22.260],
        "baseline_date": "2020-12-15",
        "started": "2018-01-01",
    },
    "PRJ-DME": {
        "id": "PRJ-DME",
        "name": "Delhi-Mumbai Expressway (Sohna Segment)",
        "contractor": "L&T / NHAI",
        "location": [28.247, 77.070],
        "bbox": [77.050, 28.235, 77.090, 28.260],
        "baseline_date": "2020-12-15",
        "started": "2019-03-01",
    },
}

# Land cover class codes
WATER, VEGETATION, BARE_SOIL, BUILT_UP, OTHER = 0, 1, 2, 3, 4
CLASS_NAMES = {WATER: "water", VEGETATION: "vegetation", BARE_SOIL: "bare_soil", BUILT_UP: "built_up", OTHER: "other"}
CLASS_COLORS = {
    WATER: (40, 90, 200),
    VEGETATION: (40, 160, 60),
    BARE_SOIL: (200, 160, 80),
    BUILT_UP: (220, 60, 60),
    OTHER: (120, 120, 120),
}


def _bbox_in_src_crs(bbox_wgs84, src):
    return transform_bounds("EPSG:4326", src.crs, *bbox_wgs84, densify_pts=21)


def _search_scene(bbox, target_date, days_window=90, max_cloud=15):
    client = Client.open(STAC_URL)
    target = datetime.fromisoformat(target_date).replace(tzinfo=timezone.utc)
    start = (target - timedelta(days=days_window)).date().isoformat()
    end = (target + timedelta(days=days_window)).date().isoformat()
    search = client.search(
        collections=[COLLECTION],
        bbox=bbox,
        datetime=f"{start}/{end}",
        query={"eo:cloud_cover": {"lt": max_cloud}},
        max_items=30,
    )
    items = list(search.items())
    if not items:
        return None
    items.sort(key=lambda it: abs((it.datetime - target).days))
    return items[0]


def _read_band(asset_href, bbox_wgs84, target_shape=None):
    with rasterio.open(asset_href) as src:
        src_bounds = _bbox_in_src_crs(bbox_wgs84, src)
        win = from_bounds(*src_bounds, transform=src.transform)
        if target_shape is None:
            arr = src.read(1, window=win, boundless=True, fill_value=0)
        else:
            arr = src.read(
                1,
                window=win,
                out_shape=target_shape,
                resampling=Resampling.bilinear,
                boundless=True,
                fill_value=0,
            )
    # Sentinel-2 L2A reflectance: scale factor 0.0001 to get [0,1]
    return arr.astype("float32") / 10000.0


def _read_scene_bands(item, bbox):
    # 10 m bands set the reference shape; 20 m bands (SWIR) are resampled.
    with rasterio.open(item.assets["red"].href) as src:
        src_bounds = _bbox_in_src_crs(bbox, src)
        win = from_bounds(*src_bounds, transform=src.transform)
        ref_shape = (int(win.height), int(win.width))
    red = _read_band(item.assets["red"].href, bbox)
    nir = _read_band(item.assets["nir"].href, bbox)
    blue = _read_band(item.assets["blue"].href, bbox)
    green = _read_band(item.assets["green"].href, bbox)
    swir = _read_band(item.assets["swir16"].href, bbox, target_shape=ref_shape)
    # Align shapes (in case windowed reads differ by 1 px)
    h = min(red.shape[0], nir.shape[0], blue.shape[0], green.shape[0], swir.shape[0])
    w = min(red.shape[1], nir.shape[1], blue.shape[1], green.shape[1], swir.shape[1])
    return {
        "blue": blue[:h, :w],
        "green": green[:h, :w],
        "red": red[:h, :w],
        "nir": nir[:h, :w],
        "swir": swir[:h, :w],
    }


def _safe_div(num, den):
    den = np.where(den == 0, 1e-6, den)
    return num / den


def _compute_indices(b):
    ndvi = _safe_div(b["nir"] - b["red"], b["nir"] + b["red"])
    ndbi = _safe_div(b["swir"] - b["nir"], b["swir"] + b["nir"])
    ndwi = _safe_div(b["green"] - b["nir"], b["green"] + b["nir"])
    # Bare Soil Index (Rikimaru 1997)
    bsi_num = (b["swir"] + b["red"]) - (b["nir"] + b["blue"])
    bsi_den = (b["swir"] + b["red"]) + (b["nir"] + b["blue"])
    bsi = _safe_div(bsi_num, bsi_den)
    return {"ndvi": ndvi.clip(-1, 1), "ndbi": ndbi.clip(-1, 1),
            "ndwi": ndwi.clip(-1, 1), "bsi": bsi.clip(-1, 1)}


def _classify(idx):
    ndvi, ndbi, ndwi, bsi = idx["ndvi"], idx["ndbi"], idx["ndwi"], idx["bsi"]
    cls = np.full(ndvi.shape, OTHER, dtype=np.uint8)
    # Order matters: water first (NDWI strongest), then veg, then built-up vs bare.
    water_mask = ndwi > 0.20
    veg_mask = (ndvi > 0.30) & ~water_mask
    built_mask = (~water_mask) & (~veg_mask) & (ndbi > 0.0) & (ndvi < 0.25)
    bare_mask = (~water_mask) & (~veg_mask) & (~built_mask) & ((bsi > 0.05) | (ndvi < 0.15))
    cls[water_mask] = WATER
    cls[veg_mask] = VEGETATION
    cls[built_mask] = BUILT_UP
    cls[bare_mask] = BARE_SOIL
    return cls


def _class_to_png(cls, out_path):
    h, w = cls.shape
    img = np.zeros((h, w, 3), dtype=np.uint8)
    for code, color in CLASS_COLORS.items():
        m = cls == code
        img[m] = color
    Image.fromarray(img).save(out_path)


def _ndvi_to_png(ndvi, out_path):
    """NDVI colormap: dark navy=bare/dead → olive=sparse → vivid green=healthy vegetation."""
    arr = np.clip((ndvi + 1) / 2, 0, 1)  # 0–1 normalised
    # Dark navy → brown → yellow-green → vivid green
    r = np.where(arr < 0.5,
        (arr * 2 * 120).astype(float),          # 0–60: dark→olive
        (120 - (arr - 0.5) * 2 * 80).astype(float)  # 120⅂40: olive→green
    )
    g = np.where(arr < 0.5,
        (arr * 2 * 100).astype(float),          # 0→100
        (100 + (arr - 0.5) * 2 * 155).astype(float) # 100→255
    )
    b = np.where(arr < 0.5,
        (arr * 2 * 60).astype(float),           # 0‒60: slight blue tint in bare
        (60 - (arr - 0.5) * 2 * 50).astype(float)   # fade to 10
    )
    Image.fromarray(np.stack([
        np.clip(r, 0, 255).astype(np.uint8),
        np.clip(g, 0, 255).astype(np.uint8),
        np.clip(b, 0, 255).astype(np.uint8),
    ], axis=-1)).save(out_path)


def _rgb_to_png(bands, out_path):
    """True-colour RGB composite from Sentinel-2 B04/B03/B02 with 2–98 percentile stretch."""
    rgb = np.stack([bands["red"], bands["green"], bands["blue"]], axis=-1)
    lo, hi = np.percentile(rgb, [2, 98])
    rgb = np.clip((rgb - lo) / max(hi - lo, 1e-6), 0, 1)
    Image.fromarray((rgb * 255).astype(np.uint8)).save(out_path)


def _transition_png(cls_t1, cls_t2, out_path):
    """High-contrast transition map for satellite governance oversight.
    
    Colour legend:
      Veg → Built-up  : bright red   (critical — illegal construction)
      Bare → Built-up : orange       (warning — construction progress)
      Veg → Bare      : yellow       (clearance — vegetation loss)
      Built → Veg     : teal         (positive — revegetation)
      Stable Veg      : dark green   (unchanged healthy vegetation)
      Stable Built    : dark grey    (unchanged built-up)
      Other stable    : near-black   (background)
    """
    h, w = cls_t1.shape
    img = np.full((h, w, 3), 18, dtype=np.uint8)  # near-black background

    # Stable classes (dimmed)
    stable_veg   = (cls_t1 == VEGETATION) & (cls_t2 == VEGETATION)
    stable_built = (cls_t1 == BUILT_UP)   & (cls_t2 == BUILT_UP)
    img[stable_veg]   = (20, 80, 25)     # dark green
    img[stable_built] = (55, 55, 65)     # dark grey

    # Change classes (vivid)
    veg_to_built  = (cls_t1 == VEGETATION) & (cls_t2 == BUILT_UP)
    veg_to_bare   = (cls_t1 == VEGETATION) & (cls_t2 == BARE_SOIL)
    bare_to_built = (cls_t1 == BARE_SOIL)  & (cls_t2 == BUILT_UP)
    built_to_veg  = (cls_t1 == BUILT_UP)   & (cls_t2 == VEGETATION)

    img[veg_to_built]  = (239, 35,  35)   # bright red
    img[bare_to_built] = (245, 130, 20)   # orange
    img[veg_to_bare]   = (230, 210, 30)   # yellow
    img[built_to_veg]  = (30,  210, 150)  # teal

    Image.fromarray(img).save(out_path)


def _class_fractions(cls):
    total = cls.size
    return {CLASS_NAMES[c]: round(float(np.sum(cls == c)) / total * 100, 2) for c in CLASS_NAMES}


def _load_dpr(project_id):
    f = DPR_DIR / f"{project_id}.json"
    if f.exists():
        with open(f) as fh:
            return json.load(fh)
    return None


def save_dpr_record(project_id, reported_pct, source, source_url=None, reported_date=None, raw_excerpt=None):
    record = {
        "project_id": project_id,
        "reported_progress_pct": float(reported_pct),
        "source": source,
        "source_url": source_url,
        "reported_date": reported_date or datetime.now(timezone.utc).date().isoformat(),
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "raw_excerpt": raw_excerpt,
    }
    with open(DPR_DIR / f"{project_id}.json", "w") as f:
        json.dump(record, f, indent=2)
    return record


def analyze_project(project_id, current_date=None, run_ml=False):
    p = PROJECTS.get(project_id)
    if not p:
        return {"error": f"Unknown project {project_id}"}
    if current_date is None:
        current_date = datetime.now(timezone.utc).date().isoformat()

    bbox = p["bbox"]
    baseline = _search_scene(bbox, p["baseline_date"])
    if not baseline:
        return {"id": project_id, "error": "No cloud-free baseline scene found"}
    current = _search_scene(bbox, current_date)
    if not current:
        return {"id": project_id, "error": "No cloud-free current scene found"}

    bands_t1 = _read_scene_bands(baseline, bbox)
    bands_t2 = _read_scene_bands(current, bbox)
    h = min(bands_t1["red"].shape[0], bands_t2["red"].shape[0])
    w = min(bands_t1["red"].shape[1], bands_t2["red"].shape[1])
    for k in bands_t1:
        bands_t1[k] = bands_t1[k][:h, :w]
        bands_t2[k] = bands_t2[k][:h, :w]

    idx_t1 = _compute_indices(bands_t1)
    idx_t2 = _compute_indices(bands_t2)
    cls_t1 = _classify(idx_t1)
    cls_t2 = _classify(idx_t2)

    veg_to_built = float(np.sum((cls_t1 == VEGETATION) & (cls_t2 == BUILT_UP)))
    veg_to_bare = float(np.sum((cls_t1 == VEGETATION) & (cls_t2 == BARE_SOIL)))
    bare_to_built = float(np.sum((cls_t1 == BARE_SOIL) & (cls_t2 == BUILT_UP)))
    built_to_veg = float(np.sum((cls_t1 == BUILT_UP) & (cls_t2 == VEGETATION)))
    total_px = float(cls_t1.size)

    construction_activity_pct = round(
        (veg_to_built + veg_to_bare + bare_to_built) / total_px * 100.0, 2
    )
    # Satellite-actual progress = built-up emergence weighted heavily, then bare-from-veg
    weighted = (veg_to_built * 1.0 + bare_to_built * 1.0 + veg_to_bare * 0.5)
    satellite_actual_pct = round(min(weighted / total_px * 100.0 * 2.0, 100.0), 2)

    # Visual outputs — always generate RGB composites + analysis layers
    _rgb_to_png(bands_t1, CACHE_DIR / f"{project_id}_rgb_baseline.png")
    _rgb_to_png(bands_t2, CACHE_DIR / f"{project_id}_rgb_current.png")
    _ndvi_to_png(idx_t1["ndvi"], CACHE_DIR / f"{project_id}_ndvi_baseline.png")
    _ndvi_to_png(idx_t2["ndvi"], CACHE_DIR / f"{project_id}_ndvi_current.png")
    _class_to_png(cls_t1, CACHE_DIR / f"{project_id}_landcover_baseline.png")
    _class_to_png(cls_t2, CACHE_DIR / f"{project_id}_landcover_current.png")
    _transition_png(cls_t1, cls_t2, CACHE_DIR / f"{project_id}_transitions.png")

    dpr = _load_dpr(project_id)
    if dpr:
        reported = dpr["reported_progress_pct"]
        discrepancy = round(reported - satellite_actual_pct, 2)
        if discrepancy > 30:
            status = "GHOST_ALERT"
        elif discrepancy > 15:
            status = "LAG_WARNING"
        elif discrepancy < -15:
            status = "UNREPORTED_PROGRESS"
        else:
            status = "NORMAL"
        dpr_block = dpr
    else:
        reported = None
        discrepancy = None
        status = "AWAITING_DPR"
        dpr_block = None

    ml_block = None
    if run_ml:
        try:
            from change_detector_ml import detect_change_ml
            ml_block = detect_change_ml(bands_t1, bands_t2, project_id, CACHE_DIR)
        except Exception as e:
            ml_block = {"error": f"ML pass failed: {e}"}

    cloud_baseline = baseline.properties.get("eo:cloud_cover", 0)
    cloud_current = current.properties.get("eo:cloud_cover", 0)

    result = {
        "id": project_id,
        "project": p["name"],
        "contractor": p["contractor"],
        "location": p["location"],
        "bbox": bbox,
        "baseline_date": baseline.datetime.date().isoformat(),
        "current_date": current.datetime.date().isoformat(),
        "baseline_scene_id": baseline.id,
        "current_scene_id": current.id,
        "baseline_cloud_cover": cloud_baseline,
        "current_cloud_cover": cloud_current,
        "landcover_baseline_pct": _class_fractions(cls_t1),
        "landcover_current_pct": _class_fractions(cls_t2),
        "transitions_px": {
            "vegetation_to_built_up": int(veg_to_built),
            "vegetation_to_bare_soil": int(veg_to_bare),
            "bare_soil_to_built_up": int(bare_to_built),
            "built_up_to_vegetation": int(built_to_veg),
            "total_aoi_px": int(total_px),
        },
        "construction_activity_pct": construction_activity_pct,
        "satellite_actual_pct": satellite_actual_pct,
        "reported_progress_pct": reported,
        "discrepancy_pct": discrepancy,
        "status": status,
        "dpr_record": dpr_block,
        "ml_change_detection": ml_block,
        "confidence": round(1.0 - min((cloud_baseline + cloud_current) / 200.0, 0.5), 3),
        "evidence": (
            f"Sentinel-2 multi-index classification: "
            f"{int(veg_to_built + bare_to_built)} px built-up emergence, "
            f"{int(veg_to_bare)} px vegetation cleared, "
            f"{int(built_to_veg)} px reverted, "
            f"between {baseline.datetime.date().isoformat()} and {current.datetime.date().isoformat()}."
        ),
        "images": {
            "rgb_baseline":         f"/sat/{project_id}_rgb_baseline.png",
            "rgb_current":          f"/sat/{project_id}_rgb_current.png",
            "ndvi_baseline":        f"/sat/{project_id}_ndvi_baseline.png",
            "ndvi_current":         f"/sat/{project_id}_ndvi_current.png",
            "landcover_baseline":   f"/sat/{project_id}_landcover_baseline.png",
            "landcover_current":    f"/sat/{project_id}_landcover_current.png",
            "transitions":          f"/sat/{project_id}_transitions.png",
        },
        "data_source": "Sentinel-2 L2A via element84 earth-search STAC",
        "method": "Multi-index land-cover classification (NDVI/NDBI/NDWI/BSI) + bi-temporal transition analysis",
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }

    with open(CACHE_DIR / f"{project_id}.json", "w") as f:
        json.dump(result, f, indent=2)
    return result


def get_satellite_alerts():
    alerts = []
    for pid, p in PROJECTS.items():
        cache_file = CACHE_DIR / f"{pid}.json"
        if cache_file.exists():
            with open(cache_file) as f:
                alerts.append(json.load(f))
        else:
            alerts.append({
                "id": pid,
                "project": p["name"],
                "contractor": p["contractor"],
                "location": p["location"],
                "status": "AWAITING_SCAN",
                "evidence": "Run `python backend/satellite.py` or POST /refresh-satellite to populate.",
            })
    return alerts


def refresh_all(run_ml=False):
    results = []
    for pid in PROJECTS:
        print(f"[satellite] analyzing {pid} ...")
        try:
            r = analyze_project(pid, run_ml=run_ml)
            if "error" in r:
                print(f"  ! {r['error']}")
            else:
                lc1 = r["landcover_baseline_pct"]
                lc2 = r["landcover_current_pct"]
                print(
                    f"  ok  status={r['status']:<18} "
                    f"sat_actual={r['satellite_actual_pct']:>5}% "
                    f"activity={r['construction_activity_pct']:>5}% "
                    f"reported={str(r['reported_progress_pct'])} "
                    f"\n      baseline LC: veg={lc1['vegetation']}% built={lc1['built_up']}% bare={lc1['bare_soil']}% water={lc1['water']}%"
                    f"\n      current  LC: veg={lc2['vegetation']}% built={lc2['built_up']}% bare={lc2['bare_soil']}% water={lc2['water']}%"
                )
            results.append(r)
        except Exception as e:
            print(f"  x  failed: {e}")
            results.append({"id": pid, "error": str(e)})
    return results


if __name__ == "__main__":
    import sys
    refresh_all(run_ml="--ml" in sys.argv)
