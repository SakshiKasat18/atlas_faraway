"""Regression coverage for adjacent Sentinel-2 tile selection."""

from datetime import datetime, timezone
from types import SimpleNamespace

import satellite


class _Search:
    def __init__(self, items):
        self._items = items

    def items(self):
        return iter(self._items)


class _Client:
    def __init__(self, items):
        self._items = items

    def search(self, **kwargs):
        return _Search(self._items)


def _item(item_id: str, cloud: float):
    return SimpleNamespace(
        id=item_id,
        datetime=datetime(2026, 7, 15, 5, 15, tzinfo=timezone.utc),
        properties={"eo:cloud_cover": cloud},
    )


def test_same_date_scene_with_complete_aoi_coverage_is_selected(monkeypatch):
    partial = _item("S2A_44PLV_partial", 0.1)
    complete = _item("S2A_44PMV_complete", 10.0)
    monkeypatch.setattr(satellite.Client, "open", lambda url: _Client([partial, complete]))
    monkeypatch.setattr(satellite, "_asset_aoi_coverage", lambda item, bbox: 0.151 if item is partial else 1.0)

    selected = satellite._search_scene([80.15, 13.02, 80.27, 13.08], "2026-07-15")

    assert selected is complete


def test_partial_only_scene_is_rejected_instead_of_zero_padded(monkeypatch):
    partial = _item("S2A_44PLV_partial", 0.1)
    monkeypatch.setattr(satellite.Client, "open", lambda url: _Client([partial]))
    monkeypatch.setattr(satellite, "_asset_aoi_coverage", lambda item, bbox: 0.151)

    assert satellite._search_scene([80.15, 13.02, 80.27, 13.08], "2026-07-15") is None
