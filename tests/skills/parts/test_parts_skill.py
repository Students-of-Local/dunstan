"""The parts skill's two selection rules, run on the enclosure check and the part catalog."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from gantrel_backplane import cli as backplane
from gantrel_parts import catalog, pin

SKILL = Path(__file__).resolve().parents[3] / "skills" / "plugin" / "parts" / "SKILL.md"
BOARD = """(kicad_pcb (general (thickness 1.6))
(gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts"))
(footprint "Capacitor" (layer "F.Cu") (at 20 15) (property "Reference" "C1")))"""


def rule(start: str) -> str:
    rules = SKILL.read_text(encoding="utf-8").split("## Rules", 1)[1]
    return next(line for line in rules.splitlines() if line.startswith(f"- {start}"))


def test_the_maximum_dimension_decides_the_fit(tmp_path, monkeypatch, capsys):
    """A 5.8 +/-0.3 mm capacitor clears a 13 mm tall case at its typical height and hits the rim at its maximum."""
    assert "maximum dimension, not the typical one" in rule("Use")
    monkeypatch.chdir(tmp_path)
    Path("board.kicad_pcb").write_text(BOARD)

    def fit(height: float) -> dict:
        box = {"size_mm": [6.6, 6.6, height], "offset_mm": [0, 0], "source": "capacitor drawing"}
        Path("boxes.json").write_text(json.dumps({"C1": box}))
        backplane.main(["enclosure", "board.kicad_pcb", "--height", "13", "--envelopes", "boxes.json"])
        return json.loads(capsys.readouterr().out)["fit"]

    assert fit(5.8)["ok"] is True
    worst = fit(6.1)
    assert worst["ok"] is False
    assert worst["parts"][0]["conflicts"] == ["rim"]


def test_only_the_full_part_number_selects_a_part(tmp_path, monkeypatch):
    """Invented rows: the pinned CC-BY-SA catalog is never copied into this repository."""
    assert "full part number" in rule("Match")
    rows = [{"id": f"Module__Board_9{suffix}", "title": f"Board 9{suffix}", "size_mm": [21, height, 52]}
            for suffix, height in (("W", 3.7), ("WH", 14.1))]
    raw = "\n".join(json.dumps(r) for r in rows).encode()
    (tmp_path / pin.METADATA_FILE).write_bytes(raw)
    monkeypatch.setattr(pin, "METADATA_SHA256", hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(pin, "METADATA_BYTES", len(raw))

    assert catalog.search_parts("Board 9", cache=tmp_path)["total_matches"] == 2
    with pytest.raises(catalog.PartsError, match="not found"):
        catalog.find_by_id("Module__Board_9", cache=tmp_path)
    flat, with_header = (catalog.cutout_spec(catalog.find_by_id(r["id"], cache=tmp_path)) for r in rows)
    assert with_header["keepout_cad_zup_mm"][2] - flat["keepout_cad_zup_mm"][2] == pytest.approx(10.4)
