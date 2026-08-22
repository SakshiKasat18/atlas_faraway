"""Shared PPE/site-safety analysis adapter over the existing YOLO/SAHI engine."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
from ultralytics import YOLO

from indian_heuristics import verify_hardhat
from sahi_engine import run_zoomed_inference


PPE_WEIGHTS = Path(__file__).parent / "models" / "Hexmon-yolov8m-ppe.pt"
PPE_CONFIDENCE_THRESHOLD = 0.40
VIOLATION_LABELS = {"NO-Safety Vest", "NO-Hardhat", "NO-Mask", "NO-Gloves", "NO-Goggles", "Fall-Detected"}


@lru_cache(maxsize=1)
def get_ppe_model() -> YOLO:
    if not PPE_WEIGHTS.exists():
        raise RuntimeError(f"PPE model weights are unavailable: {PPE_WEIGHTS}")
    return YOLO(str(PPE_WEIGHTS))


def analyze_ppe_image(image_path: str) -> tuple[dict[str, Any], bytes]:
    image = cv2.imread(image_path)
    if image is None:
        raise ValueError("Uploaded evidence is not a supported image")

    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lightness, channel_a, channel_b = cv2.split(lab)
    enhanced_lightness = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(lightness)
    enhanced = cv2.cvtColor(cv2.merge((enhanced_lightness, channel_a, channel_b)), cv2.COLOR_LAB2BGR)
    boxes = run_zoomed_inference(get_ppe_model(), enhanced, conf=0.15, iou=0.45)

    output = enhanced.copy()
    objects = []
    violations = []
    person_count = hardhat_count = vest_count = 0
    colors = {
        "Person": (255, 0, 255),
        "Hardhat": (0, 255, 0),
        "Safety Vest": (0, 255, 255),
    }
    for box_data in boxes:
        label = box_data["label"]
        confidence = float(box_data["conf"])
        x1, y1, x2, y2 = box_data["box"]
        if label == "Hardhat":
            height, width, _ = image.shape
            crop = image[max(0, y1):min(height, y2), max(0, x1):min(width, x2)]
            if not verify_hardhat(crop):
                continue
        color = (0, 0, 255) if "NO-" in label else colors.get(label, (255, 0, 0))
        cv2.rectangle(output, (x1, y1), (x2, y2), color, 2)
        cv2.putText(output, f"{label} {confidence:.2f}", (x1, max(12, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
        objects.append({"label": label, "confidence": round(confidence, 3), "box": [x1, y1, x2, y2]})
        if label in {"Person", "NO-Hardhat", "NO-Safety Vest"}:
            person_count += 1
        elif label == "Hardhat":
            hardhat_count += 1
        elif label == "Safety Vest":
            vest_count += 1
        if label in VIOLATION_LABELS:
            violations.append(label)

    if person_count > hardhat_count:
        violations.append("MISSING-Hardhat (Ratio Alert)")
    if person_count > vest_count:
        violations.append("MISSING-Safety Vest (Ratio Alert)")
    violations = sorted(set(violations))
    encoded, buffer = cv2.imencode(".jpg", output)
    if not encoded:
        raise RuntimeError("Failed to encode annotated PPE evidence")
    confidence = max((item["confidence"] for item in objects), default=0.0)
    return {
        "analysis_type": "PPE_SITE_SAFETY",
        "analysis_status": "COMPLETED",
        "violation_detected": bool(violations),
        "violations": violations,
        "severity": "CRITICAL" if violations else "LOW",
        "objects": objects,
        "object_count": len(objects),
        "people_detected": person_count,
        "hardhats_detected": hardhat_count,
        "safety_vests_detected": vest_count,
        "confidence": confidence,
        "model": PPE_WEIGHTS.name,
        "method": "YOLO PPE detection with SAHI tiled inference and Indian hardhat heuristic",
    }, buffer.tobytes()
