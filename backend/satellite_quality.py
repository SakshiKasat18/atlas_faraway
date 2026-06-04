"""
satellite_quality.py — Phase 1 Anti-Hallucination Module
=========================================================
Three independent quality improvements over the baseline satellite analysis:

  1. Cloud Masking     — Sentinel-2 SCL band masks out cloud/shadow pixels before
                         any index or classification computation.

  2. Multi-Temporal   — Pulls N scenes over the "current" period and computes a
  Consistency          per-pixel change-agreement score.  Only pixels that appear
                         changed in the MAJORITY of scenes are flagged as real change.
                         This filters out single-image noise (clouds, sensor spikes).

  3. Seasonal         — Finds a baseline scene whose calendar month is within
  Normalization        ±45 days of the current scene's month.  Vegetation phenology
                         shifts (monsoon vs dry season) cause large false-positive
                         NDVI differences; same-season comparison eliminates this.

All three are additive: the pipeline can run any subset depending on availability
of SCL data and the number of cloud-free scenes found.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

# ── SCL class codes (Sentinel-2 Scene Classification Layer) ──────────────────
# https://sentinel.esa.int/web/sentinel/technical-guides/sentinel-2-msi/level-2a/algorithm
SCL_NO_DATA        = 0
SCL_SATURATED      = 1
SCL_SHADOW         = 3
SCL_CLOUD_LOW_PROB = 7
SCL_CLOUD_MED_PROB = 8
SCL_CLOUD_HIGH_PROB= 9
SCL_THIN_CIRRUS    = 10
SCL_SNOW_ICE       = 11

# Pixels we want to EXCLUDE from analysis
BAD_SCL_CLASSES = {
    SCL_NO_DATA,
    SCL_SATURATED,
    SCL_SHADOW,
    SCL_CLOUD_MED_PROB,
    SCL_CLOUD_HIGH_PROB,
    SCL_THIN_CIRRUS,
}


# ─────────────────────────────────────────────────────────────────────────────
# 1. CLOUD MASKING
# ─────────────────────────────────────────────────────────────────────────────

def build_cloud_mask(scl_band: np.ndarray) -> np.ndarray:
    """Return a boolean mask: True = pixel is VALID (not cloud/shadow).

    Args:
        scl_band: 2-D uint8 array of SCL class codes at AOI resolution.

    Returns:
        Boolean array, same shape. True = usable, False = masked out.
    """
    valid = np.ones(scl_band.shape, dtype=bool)
    for bad_cls in BAD_SCL_CLASSES:
        valid &= (scl_band != bad_cls)
    return valid


def apply_cloud_mask(band: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Set invalid pixels to NaN so they don't bias index calculations.

    Downstream code must handle NaN values (e.g. nanmean instead of mean).
    """
    result = band.astype("float32").copy()
    result[~mask] = np.nan
    return result


def masked_pct(mask: np.ndarray) -> float:
    """Fraction of pixels that are MASKED (cloud/shadow), as a percentage 0–100."""
    return round(float((~mask).sum()) / max(mask.size, 1) * 100.0, 2)


def cloud_stats(scl_band: np.ndarray) -> dict:
    """Return cloud mask + summary stats for the scene."""
    mask = build_cloud_mask(scl_band)
    pct_masked = masked_pct(mask)
    pct_valid  = round(100.0 - pct_masked, 2)
    usable     = pct_valid >= 50.0   # need at least 50 % clear pixels
    return {
        "mask":        mask,
        "pct_masked":  pct_masked,
        "pct_valid":   pct_valid,
        "usable":      usable,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 2. MULTI-TEMPORAL CONSISTENCY
# ─────────────────────────────────────────────────────────────────────────────

# Minimum fraction of temporal scenes that must agree on "changed"
# before a pixel is considered a real change.
CONSISTENCY_THRESHOLD = 0.60   # 3 of 5 scenes, or 2 of 3


def compute_ndvi_masked(bands: dict, cloud_mask: np.ndarray | None = None) -> np.ndarray:
    """NDVI with optional cloud masking.  Returns float32, NaN where masked."""
    nir = bands["nir"].astype("float32")
    red = bands["red"].astype("float32")
    denom = nir + red
    denom = np.where(denom == 0, 1e-6, denom)
    ndvi = (nir - red) / denom
    ndvi = np.clip(ndvi, -1.0, 1.0)
    if cloud_mask is not None:
        ndvi[~cloud_mask] = np.nan
    return ndvi


def change_score_pixel(ndvi_baseline: np.ndarray, ndvi_current: np.ndarray) -> np.ndarray:
    """Per-pixel change score = |ΔNDVI| normalised to [0, 1].

    A large negative ΔNDVI (vegetation loss → construction/bare soil) drives
    the score toward 1.  Positive ΔNDVI (revegetation) also scores >0.

    We clip absolute delta to [0, 0.8] then normalise: anything that changed
    by ≥0.8 NDVI units is considered maximum-confidence change.
    """
    delta = ndvi_current - ndvi_baseline     # negative = vegetation loss
    abs_delta = np.abs(np.nan_to_num(delta, nan=0.0))
    return np.clip(abs_delta / 0.80, 0.0, 1.0)


CHANGE_PIXEL_THRESHOLD = 0.35   # |ΔNDVI| > 0.35 in a scene → "changed"


def multi_temporal_consistency(
    baseline_bands: dict,
    temporal_scenes_bands: list[dict],
    baseline_scl: np.ndarray | None = None,
    temporal_scls: list[np.ndarray | None] | None = None,
) -> dict:
    """Compute per-pixel agreement across multiple current-period scenes.

    Args:
        baseline_bands:        Band dict for the fixed baseline scene.
        temporal_scenes_bands: List of band dicts for each current-period scene.
        baseline_scl:          SCL array for baseline (optional).
        temporal_scls:         SCL arrays for each current scene (optional).

    Returns:
        dict with:
          agreement_map     — float32 [H, W], fraction of scenes agreeing on change (0–1)
          confident_change  — boolean [H, W], True = majority of scenes agree on change
          scene_count       — number of scenes used
          usable_scene_count— scenes with ≥50 % clear pixels
          temporal_confidence — scalar float, mean agreement across the AOI
    """
    if temporal_scls is None:
        temporal_scls = [None] * len(temporal_scenes_bands)

    # Baseline NDVI
    base_mask   = build_cloud_mask(baseline_scl) if baseline_scl is not None else None
    ndvi_base   = compute_ndvi_masked(baseline_bands, base_mask)

    agreement_sum   = None
    usable_count    = 0
    reference_shape = ndvi_base.shape

    for bands, scl in zip(temporal_scenes_bands, temporal_scls):
        cur_mask = build_cloud_mask(scl) if scl is not None else None
        ndvi_cur = compute_ndvi_masked(bands, cur_mask)

        # Skip scene if too cloudy
        if cur_mask is not None:
            pct_valid = float((cur_mask).sum()) / max(cur_mask.size, 1)
            if pct_valid < 0.50:
                logger.warning("Skipping scene with %.1f%% cloud cover", (1-pct_valid)*100)
                continue

        # Align shapes (scenes may differ by 1 px)
        h = min(reference_shape[0], ndvi_cur.shape[0])
        w = min(reference_shape[1], ndvi_cur.shape[1])
        base_crop = ndvi_base[:h, :w]
        cur_crop  = ndvi_cur[:h, :w]

        score = change_score_pixel(base_crop, cur_crop)
        changed_pixels = (score >= CHANGE_PIXEL_THRESHOLD).astype("float32")

        if agreement_sum is None:
            agreement_sum = np.zeros_like(changed_pixels)
        # Crop agreement_sum if needed
        agreement_sum = agreement_sum[:h, :w]
        agreement_sum += changed_pixels
        usable_count += 1

    if usable_count == 0:
        # No usable scenes — fall back to no consistency info
        dummy = np.zeros(reference_shape, dtype="float32")
        return {
            "agreement_map":      dummy,
            "confident_change":   dummy.astype(bool),
            "scene_count":        len(temporal_scenes_bands),
            "usable_scene_count": 0,
            "temporal_confidence": 0.0,
            "note":               "No usable temporal scenes (all too cloudy)",
        }

    agreement_map   = agreement_sum / usable_count            # [0, 1]
    confident_change = agreement_map >= CONSISTENCY_THRESHOLD  # majority voted changed

    # Scalar summary: mean agreement in pixels that showed ANY change
    any_change = agreement_map > 0
    if any_change.any():
        temporal_confidence = float(agreement_map[any_change].mean())
    else:
        temporal_confidence = 0.0

    return {
        "agreement_map":       agreement_map,
        "confident_change":    confident_change,
        "scene_count":         len(temporal_scenes_bands),
        "usable_scene_count":  usable_count,
        "temporal_confidence": round(temporal_confidence, 4),
    }


def adjust_activity_for_temporal_confidence(
    raw_construction_activity_pct: float,
    temporal_confidence: float,
    usable_scene_count: int,
) -> tuple[float, float]:
    """Scale down construction activity estimate by temporal confidence.

    If only 1 scene: no scaling (single-scene = old behaviour).
    If multiple scenes: scale by confidence.  Low confidence = likely false alarm.

    Returns:
        (adjusted_pct, reliability_score)  both in [0, 100] / [0, 1] range.
    """
    if usable_scene_count <= 1:
        return raw_construction_activity_pct, 0.5   # unknown reliability

    # Confidence naturally penalises single-observation spikes
    adjusted = raw_construction_activity_pct * temporal_confidence
    reliability = min(temporal_confidence + 0.1 * min(usable_scene_count, 5), 1.0)
    return round(adjusted, 2), round(reliability, 3)


# ─────────────────────────────────────────────────────────────────────────────
# 3. SEASONAL NORMALIZATION
# ─────────────────────────────────────────────────────────────────────────────

SEASON_WINDOW_DAYS = 45   # baseline must be within ±45 days of current's calendar day


def same_season_delta_days(date1: datetime, date2: datetime) -> int:
    """Calendar distance in days ignoring year.

    E.g. Jan 10 vs Dec 28 → 13 days apart (wraps around year boundary).
    """
    doy1 = date1.timetuple().tm_yday
    doy2 = date2.timetuple().tm_yday
    diff = abs(doy1 - doy2)
    return min(diff, 365 - diff)


def is_season_matched(baseline_dt: datetime, current_dt: datetime) -> bool:
    """True if the baseline and current scenes are in the same seasonal window."""
    return same_season_delta_days(baseline_dt, current_dt) <= SEASON_WINDOW_DAYS


def season_mismatch_warning(baseline_dt: datetime, current_dt: datetime) -> dict:
    """Return a warning dict if seasons don't match.

    E.g. comparing June (monsoon, lush green) vs December (dry, brown) causes
    NDVI to drop dramatically — looks like vegetation loss even with no construction.
    """
    delta = same_season_delta_days(baseline_dt, current_dt)
    matched = delta <= SEASON_WINDOW_DAYS

    if matched:
        return {"season_matched": True, "season_delta_days": delta, "warning": None}

    # Determine monsoon vs dry season for Indian subcontinent (rough)
    def season_name(dt: datetime) -> str:
        m = dt.month
        if m in (6, 7, 8, 9):
            return "monsoon (Jun–Sep)"
        if m in (10, 11):
            return "post-monsoon (Oct–Nov)"
        if m in (12, 1, 2):
            return "winter (Dec–Feb)"
        return "pre-monsoon (Mar–May)"

    base_season = season_name(baseline_dt)
    curr_season = season_name(current_dt)

    warning_msg = (
        f"Season mismatch: baseline is {base_season}, current is {curr_season} "
        f"({delta} days apart in calendar). NDVI changes may reflect seasonal "
        f"vegetation cycles rather than construction activity."
    )

    return {
        "season_matched":    False,
        "season_delta_days": delta,
        "baseline_season":   base_season,
        "current_season":    curr_season,
        "warning":           warning_msg,
    }


def ndvi_seasonal_correction(
    ndvi_baseline: np.ndarray,
    ndvi_current: np.ndarray,
    season_matched: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """Apply a simple scene-level mean-offset correction when seasons don't match.

    This is a conservative first-order correction.  If seasons match, arrays are
    returned unchanged.  If not, we subtract the scene-mean difference to reduce
    the systematic phenological offset before computing change scores.

    Note: this is NOT a substitute for proper same-season baselines — it is a
    fallback that reduces but does not eliminate seasonal bias.
    """
    if season_matched:
        return ndvi_baseline, ndvi_current

    # Scene means (ignoring NaN)
    mean_base = float(np.nanmean(ndvi_baseline))
    mean_curr = float(np.nanmean(ndvi_current))
    offset = mean_curr - mean_base

    # Shift current NDVI to align scene-level mean with baseline
    # This corrects for "everything looks browner in winter" type bias
    corrected_current = np.clip(ndvi_current - offset, -1.0, 1.0)
    logger.info(
        "Seasonal offset correction applied: ΔNDVI_mean=%.4f (baseline=%.4f, current=%.4f)",
        offset, mean_base, mean_curr,
    )
    return ndvi_baseline, corrected_current


# ─────────────────────────────────────────────────────────────────────────────
# 4. QUALITY SUMMARY BLOCK (appended to scan result JSON)
# ─────────────────────────────────────────────────────────────────────────────

def build_quality_block(
    *,
    baseline_scl_stats: dict | None,
    current_scl_stats:  dict | None,
    temporal_result:    dict | None,
    season_info:        dict | None,
    raw_activity_pct:   float,
) -> dict:
    """Assemble the `quality` block that gets saved in the scan JSON.

    All inputs are optional so the function degrades gracefully when SCL bands
    or temporal scenes are unavailable.
    """
    block: dict = {"phase": "1"}

    # Cloud masking
    if baseline_scl_stats and current_scl_stats:
        block["cloud_mask"] = {
            "baseline_pct_masked": baseline_scl_stats["pct_masked"],
            "current_pct_masked":  current_scl_stats["pct_masked"],
            "baseline_usable":     baseline_scl_stats["usable"],
            "current_usable":      current_scl_stats["usable"],
        }
    else:
        block["cloud_mask"] = {"note": "SCL band not available for this scene"}

    # Temporal consistency
    if temporal_result and temporal_result.get("usable_scene_count", 0) > 0:
        confidence = temporal_result["temporal_confidence"]
        adj_pct, reliability = adjust_activity_for_temporal_confidence(
            raw_activity_pct,
            confidence,
            temporal_result["usable_scene_count"],
        )
        block["temporal_consistency"] = {
            "scenes_fetched":     temporal_result["scene_count"],
            "scenes_usable":      temporal_result["usable_scene_count"],
            "confidence":         confidence,
            "adjusted_activity_pct": adj_pct,
            "reliability_score":  reliability,
            "note": (
                "High confidence: change is persistent across multiple scenes."
                if confidence >= CONSISTENCY_THRESHOLD
                else "Low confidence: change may be cloud/seasonal artefact."
            ),
        }
    else:
        block["temporal_consistency"] = {
            "note": "Only 1 scene available — temporal check skipped",
            "confidence": None,
        }

    # Seasonal normalization
    if season_info:
        block["seasonal_normalization"] = {
            "season_matched":    season_info["season_matched"],
            "season_delta_days": season_info["season_delta_days"],
            "warning":           season_info.get("warning"),
        }
    else:
        block["seasonal_normalization"] = {"note": "Season info not available"}

    return block
