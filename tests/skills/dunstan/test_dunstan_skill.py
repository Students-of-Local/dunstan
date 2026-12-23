"""The root skill's hazard rule, and the hand-offs between skills."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from gantrel_printer.plan import mech_verify, pcb_verify

ROOT = Path(__file__).resolve().parents[3]
SKILLS = ROOT / "skills"
# "use the `name` skill", with or without a link to its file.
HANDOFF = re.compile(r"use the (?:`([a-z0-9-]+)`|\[`([a-z0-9-]+)`\]\(([^)]+)\)) skill([^.\n]*)")


def handoffs() -> list[tuple[str, str, str, str]]:
    """(set/skill, skill it sends work to, link, rest of the sentence) for every hand-off in the repository."""
    return [
        (path.parent.relative_to(SKILLS).as_posix(), m[1] or m[2], m[3] or "", m[4])
        for path in sorted(SKILLS.glob("*/*/SKILL.md"))
        for m in HANDOFF.finditer(path.read_text(encoding="utf-8"))
    ]


def passing_checks() -> dict[str, dict]:
    return {
        # An 80 kg person on a 200 mm arm: SF 2.7 on a 30 x 30 mm section that yields at 95 MPa.
        "people": mech_verify.check_rectangular_beam_bending(
            moment_n_mm=80 * 9.81 * 200, width_mm=30, height_mm=30, yield_mpa=95),
        # Mains needs millimetres of creepage. The fab check only asks whether the shop can etch the gap.
        "mains voltage": pcb_verify.check_pcb_fab_dfm(
            trace_mm=0.2, space_mm=0.2, via_drill_mm=0.3, via_pad_mm=0.6, copper_to_edge_mm=0.3),
        "pressure": mech_verify.check_thin_cylinder_pressure(
            pressure_mpa=1.0, inner_radius_mm=50, wall_mm=2, yield_mpa=60),
        # 121 C at the junction is inside the part's limit and burns skin.
        "heat": pcb_verify.check_ldo_thermal(vin_v=12, vout_v=5, iout_a=0.3, ta_c=25, rth_ja_c_per_w=46),
    }


@pytest.mark.parametrize("hazard", ["people", "mains voltage", "pressure", "heat"])
def test_a_passing_check_on_a_hazard_still_needs_a_qualified_reviewer(hazard):
    assert passing_checks()[hazard]["ok"] is True
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    invariants = text[text.index("## 3. Core physical engineering invariants"):]
    rule = next(line for line in invariants.splitlines() if "Qualified review" in line)
    assert hazard in rule
    assert "needs a qualified reviewer before use" in rule


def test_every_handoff_can_be_followed():
    """Local Studio loads skills/plugin only, so a plugin skill must link a skill from another set."""
    found = handoffs()
    assert found
    for source, target, link, rest in found:
        here = SKILLS / source
        if "suite" in rest:
            suite = re.search(r"in the (\w+) suite", rest)[1].lower()
            assert f"| **{suite}** |" in (ROOT / "SKILL.md").read_text(encoding="utf-8"), (source, suite)
            continue
        folder = (here / link).resolve().parent if link else here.parent / target
        if not link and not folder.is_dir():
            folder = SKILLS / "plugin" / target
        assert (folder / "SKILL.md").is_file(), f"{source} sends work to {target}, which it cannot reach"
        assert re.search(rf"^name: {target}$", (folder / "SKILL.md").read_text(encoding="utf-8"), re.M)


@pytest.mark.parametrize("source,target,job", [
    ("plugin/forma", "architecture-home-design", "floor plans"),
    ("plugin/print-plan", "printers", "see a printer's status"),
    ("runtime/parametric-cad-dfm", "smoothstone", "tested parametric recipes"),
    ("runtime/parametric-cad-dfm", "mechanical-tolerance-dfm", "tolerance stack-ups"),
])
def test_a_handoff_goes_to_the_skill_that_claims_the_job(source, target, job):
    assert (source, target) in {(s, t) for s, t, _, _ in handoffs()}
    skill = next(SKILLS.glob(f"*/{target}/SKILL.md")).read_text(encoding="utf-8")
    assert job in re.search(r"^description: (.+)$", skill, re.M)[1]


def test_general_model_evaluation_goes_to_kolbe():
    assert ("runtime/model-tiers", "kolbe-ai-ml") in {(s, t) for s, t, _, _ in handoffs()}
    kolbe = next(line for line in (ROOT / "SKILL.md").read_text(encoding="utf-8").splitlines() if line.startswith("| **kolbe** |"))
    assert "AI/ML" in kolbe
