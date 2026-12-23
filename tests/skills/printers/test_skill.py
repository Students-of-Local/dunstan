"""The printers skill must match the CLI it teaches and keep the safety rules."""

import gzip
import re
from dataclasses import replace
from pathlib import Path

from gantrel_printer import calibrate, slicing
from gantrel_printer.cli import parser

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills" / "plugin" / "printers" / "SKILL.md"


def rule(start: str) -> str:
    rules = SKILL.read_text().split("## Rules and checks", 1)[1]
    return next(line for line in rules.splitlines() if line.startswith(f"- {start}"))


def header(gcode: str) -> dict[str, str]:
    """What a sliced file says it was made for."""
    return dict(re.findall(r"^; ?(printer_model|nozzle_diameter|filament_type|curr_bed_type) ?[=:] ?(.+)$", gcode, re.M))


def sliced(name: str) -> dict[str, str]:
    return header(gzip.decompress((ROOT / f"stone/tests/fixtures/gcode/{name}.gcode.gz").read_bytes()).decode())


def test_frontmatter_and_sections():
    text = SKILL.read_text()
    assert re.match(r"^---\nname: printers\ndescription: .+\n---\n", text)
    for section in ("## Goal", "## Inputs", "## Steps to print", "## Rules and checks", "## Sources"):
        assert section in text


def test_every_command_in_the_skill_exists():
    text = SKILL.read_text()
    subs = set(parser()._subparsers._group_actions[0].choices)
    used = set(re.findall(r"(?:`|^ {4,})gantrel-printer ([a-z]+)", text, re.M))
    assert used and used <= subs, used - subs


def test_skill_keeps_the_safety_rules():
    text = SKILL.read_text()
    assert "You never start or resume a print yourself" in text
    assert "Never start or resume a print by any route but `print_start` and `print_resume`" in text
    assert "Never say the print started\n     unless the tool's reply says `started`" in text
    assert "a card will appear" in text
    for gone in ("gantrel-printer confirm", "gantrel-printer start", "gantrel-printer resume", "--token"):
        assert gone not in text
    assert "Pause needs no permission" in text
    assert "command -v gantrel-printer" in text
    assert chr(0x2014) not in text and chr(0x2013) not in text  # no em or en dashes


def test_stop_requests_come_before_the_print_workflow():
    """sol-F6: a stop request must not be blocked by the print steps (step 4 used to say 'stop')."""
    text = SKILL.read_text()
    stop = text.index("## First: is this a stop request?")
    steps = text.index("## Steps to print")
    assert stop < steps
    first = text[stop:steps]
    for cmd in ("gantrel-printer estop <name>", "gantrel-printer pause <name>", "gantrel-printer cancel <name>"):
        assert cmd in first
    assert "tell the person and stop." not in text


def test_skill_teaches_every_calibration_kind_and_that_it_never_starts():
    from gantrel_printer.calibrate import KINDS

    text = SKILL.read_text()
    assert "gantrel-printer calibrate <name> <kind>" in text
    for kind in KINDS:
        assert f"| {kind} |" in text
    section = text[text.index("## Calibration prints"):text.index("## Rules and checks")]
    assert "It never starts a print" in section and "--upload" in section


def test_watch_section_uses_real_flags_and_keeps_the_guard_honest():
    text = SKILL.read_text()
    assert "gantrel-printer watch <name> --guard --timelapse --background" in text
    # No measured model passed the gate, so the default step leaves the guard off (docs/PRINTERS.md).
    step = text[text.index("9. Watch"):text.index("10. ")]
    assert "--guard" not in step and "--timelapse --background" in step
    assert "experimental" in text
    watch = parser()._subparsers._group_actions[0].choices["watch"]
    flags = {o for a in watch._actions for o in a.option_strings}
    used = set(re.findall(r"gantrel-printer watch <name>((?: --[a-z-]+)+)", text))
    assert used
    for group in used:
        assert set(group.split()) <= flags, set(group.split()) - flags
    assert "It never resumes, starts or cancels" in text
    assert "## Watching a print" in text


def test_inside_local_studio_every_start_route_leads_to_print_start():
    """first-F2: step 8 starts a print through print_start inside Local Studio, so the upload step and
    the calibration and guard lines must not send the model another way."""
    text = SKILL.read_text()
    step7 = text[text.index("7. Upload"):text.index("8. Start it")]
    assert "Inside Local Studio" in step7 and "call the `upload` tool" in step7
    calibration = text[text.index("## Calibration prints"):text.index("## Watching a print")]
    assert "`print_start`" in calibration
    guard = text[text.index("`paused_by_guard`"):text.index("If watch says the printer is already")]
    assert "`print_resume`" in guard
    rules = text[text.index("## Rules and checks"):text.index("## Sources")]
    assert "A calibration print is still a print: it starts the same way as step 8" in rules
    for old in ("the person starts it on the printer", "Only they can resume it, on the printer",
                "tell the person the file name and where to start it, and watch"):
        assert old not in text, old


def test_a_sliced_file_holds_everything_to_compare_before_upload():
    """Two real slicer files with the same nozzle and filament. Only the printer and bed show they are not interchangeable."""
    text = rule("Before upload")
    assert "Stop on any mismatch" in text
    creality, elegoo = sliced("creality_washer"), sliced("orca_cube")
    fields = {"printer": "printer_model", "nozzle": "nozzle_diameter", "material": "filament_type", "bed": "curr_bed_type"}
    for word, field in fields.items():
        assert word in text and creality[field] and elegoo[field], word
    assert {f for f in creality if creality[f] != elegoo[f]} == {"printer_model", "curr_bed_type"}


def test_a_calibration_changes_with_the_nozzle_and_the_material():
    """No Gantrel code knows the sheet, so only the rule's wording covers it."""
    text = rule("Treat a calibration as unverified")
    for word in ("nozzle", "sheet", "material"):
        assert word in text
    k1 = slicing.PRINTERS["creality-k1"]
    pla, petg = slicing.material("PLA"), slicing.material("PETG")
    flow = calibrate.make("flow", k1, pla)
    swapped = calibrate.make("flow", replace(k1, nozzle=0.6), pla)
    assert header(flow.gcode)["nozzle_diameter"] != header(swapped.gcode)["nozzle_diameter"]
    assert flow.gcode.split("; BODY")[1] != swapped.gcode.split("; BODY")[1]
    towers = [[band.value for band in calibrate.make("temp-tower", k1, m).bands] for m in (pla, petg)]
    assert towers[0] != towers[1]
