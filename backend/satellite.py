import json

# Mock data for the Satellite Ghost Project detector
# We compare the "Paper" progress (reported) vs "Satellite" reality
SATELLITE_HOTSPOTS = [
    {
        "id": "SAT-101",
        "project": "Coastal Road Phase 2",
        "location": [18.9750, 72.8258],
        "reported_progress": "45%",
        "satellite_actual": "12%",
        "status": "GHOST_ALERT",
        "last_scan": "2026-05-14",
        "confidence": 0.98,
        "evidence": "No excavation detected in current multi-spectral pass."
    },
    {
        "id": "SAT-102",
        "project": "Dharavi Redevelopment",
        "location": [19.0384, 72.8537],
        "reported_progress": "8%",
        "satellite_actual": "9%",
        "status": "NORMAL",
        "last_scan": "2026-05-14",
        "confidence": 0.92,
        "evidence": "Foundation work visible via SAR imaging."
    }
]

def get_satellite_alerts():
    return SATELLITE_HOTSPOTS
