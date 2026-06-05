from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torchvision import transforms
from torchvision.models import ResNet18_Weights, resnet18

from ncri_engine import classify_change_severity, get_severity_meta

_MODEL = None
_PREPROCESS = None


def _load_model():
    global _MODEL, _PREPROCESS
    if _MODEL is not None:
        return _MODEL, _PREPROCESS
    weights = ResNet18_Weights.IMAGENET1K_V1
    model = resnet18(weights=weights)
    model = torch.nn.Sequential(*list(model.children())[:-2])  # drop avgpool+fc, keep 7x7 feature map
    model.eval()
    _MODEL = model
    _PREPROCESS = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    return _MODEL, _PREPROCESS


def _rgb_composite(bands):
    # Stretch Sentinel-2 RGB (B04/B03/B02) for visual feature extraction
    rgb = np.stack([bands["red"], bands["green"], bands["blue"]], axis=-1)
    lo, hi = np.percentile(rgb, [2, 98])
    rgb = np.clip((rgb - lo) / max(hi - lo, 1e-6), 0, 1)
    return (rgb * 255).astype(np.uint8)


def _embed(rgb_uint8, model, preprocess):
    img = Image.fromarray(rgb_uint8)
    x = preprocess(img).unsqueeze(0)
    with torch.no_grad():
        feats = model(x)  # [1, 512, 7, 7]
    return feats[0]


def detect_change_ml(bands_t1, bands_t2, project_id, cache_dir):
    cache_dir = Path(cache_dir)
    model, preprocess = _load_model()

    rgb_t1 = _rgb_composite(bands_t1)
    rgb_t2 = _rgb_composite(bands_t2)
    Image.fromarray(rgb_t1).save(cache_dir / f"{project_id}_rgb_baseline.png")
    Image.fromarray(rgb_t2).save(cache_dir / f"{project_id}_rgb_current.png")

    feats_t1 = _embed(rgb_t1, model, preprocess)
    feats_t2 = _embed(rgb_t2, model, preprocess)

    # Per-spatial-cell cosine distance: 7x7 grid over the AOI
    f1 = F.normalize(feats_t1, dim=0)
    f2 = F.normalize(feats_t2, dim=0)
    cos_sim = (f1 * f2).sum(dim=0)  # [7,7]
    change_score = (1.0 - cos_sim).clamp(0, 1).numpy()

    # Upsample 7x7 change map to AOI size for visualization
    h_target, w_target = rgb_t1.shape[:2]
    up = torch.from_numpy(change_score).unsqueeze(0).unsqueeze(0)
    up = F.interpolate(up, size=(h_target, w_target), mode="bilinear", align_corners=False)
    change_map = up.squeeze().numpy()

    # Thermal "hot" colormap: black → red → yellow → white
    # Much more intuitive: dark = no change, bright white/yellow = max construction activity
    v = np.clip(change_map, 0, 1)
    r = np.clip(v * 3.0, 0, 1)            # red kicks in first (0→0.33)
    g = np.clip(v * 3.0 - 1.0, 0, 1)     # green at medium (0.33→0.67)
    b = np.clip(v * 3.0 - 2.0, 0, 1)     # blue last, makes white at high (0.67→1.0)
    rgb_heat = np.stack([
        (r * 255).astype(np.uint8),
        (g * 255).astype(np.uint8),
        (b * 255).astype(np.uint8),
    ], axis=-1)
    Image.fromarray(rgb_heat).save(cache_dir / f"{project_id}_ml_change.png")

    mean_score = round(float(change_score.mean()), 4)
    severity = classify_change_severity(mean_score)

    return {
        "model": "torchvision ResNet18 (ImageNet1K_V1) — frozen feature extractor",
        "method": "Cosine distance between deep feature maps of bi-temporal RGB composites",
        "grid_shape": list(change_score.shape),
        "mean_change_score": mean_score,
        "max_change_score": round(float(change_score.max()), 4),
        "high_change_cells_pct": round(float((change_score > 0.3).mean()) * 100, 2),
        "severity": severity,
        "severity_meta": get_severity_meta(severity),
        "rgb_baseline_image": f"/sat/{project_id}_rgb_baseline.png",
        "rgb_current_image": f"/sat/{project_id}_rgb_current.png",
        "change_heatmap": f"/sat/{project_id}_ml_change.png",
    }
