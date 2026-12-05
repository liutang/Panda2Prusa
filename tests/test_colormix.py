"""Bambu mixed filaments become PrusaSlicer ColorMix virtual extruders."""

import json
import zipfile

import lxml.etree as ET
import pytest

from panda2prusa.colormix import FULL_SPECTRUM_JSON, parse_mixes
from panda2prusa.convert import convert_file, describe, too_few_tools, used_filaments, used_mixes
from panda2prusa.paint import used_states

C = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
SLIC3RPE = "http://schemas.slic3r.org/3mf/2017/06"

PAINT_5 = "2C"  # one leaf painted with filament 5


def _settings(**overrides):
    ps = {
        "filament_colour": ["#0086D6", "#EC008C", "#000000", "#F4EE2A", "#221745", "#71B246"],
        "filament_type": ["PLA"] * 6,
        "filament_is_mixed": ["0", "0", "0", "0", "1", "1"],
        "filament_mixed_components": ["", "", "", "", "1,2,3", "1,4"],
        "filament_mixed_sublayer_ratios": ["", "", "", "", "0.2000,0.1500,0.6500", "0.3500,0.6500"],
        "filament_mixed_gradient": ["0"] * 6,
    }
    ps.update(overrides)
    return ps


def _make_sample(path, object_extruder="3", paint=PAINT_5, ps=None):
    verts = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x in (0, 10) for y in (0, 10) for z in (0, 10))
    tris = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
            (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    t = "".join(
        f'<triangle v1="{a}" v2="{b}" v3="{c}"' + (f' paint_color="{paint}"' if paint and i == 0 else "") + "/>"
        for i, (a, b, c) in enumerate(tris)
    )
    root = f'''<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xmlns="{C}">
    <metadata name="Application">BambuStudio-02.09.02.62</metadata><resources>
    <object id="1" type="model"><mesh><vertices>{verts}</vertices><triangles>{t}</triangles></mesh></object>
    </resources><build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 100 100 0" printable="1"/></build></model>'''
    ms = f'''<?xml version="1.0"?><config>
    <object id="1"><metadata key="name" value="Obj"/><metadata key="extruder" value="{object_extruder}"/></object>
    <plate><metadata key="plater_id" value="1"/><model_instance><metadata key="object_id" value="1"/></model_instance></plate></config>'''
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", root)
        z.writestr("Metadata/model_settings.config", ms)
        z.writestr("Metadata/project_settings.config", json.dumps(ps or _settings()))


def _output(path):
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        spectrum = json.loads(z.read(FULL_SPECTRUM_JSON)) if FULL_SPECTRUM_JSON in names else None
        model = ET.fromstring(z.read("3D/3dmodel.model"))
        config = ET.fromstring(z.read("Metadata/Slic3r_PE_model.config"))
    paint = {
        s
        for tri in model.iter(f"{{{C}}}triangle")
        if (code := tri.get(f"{{{SLIC3RPE}}}mmu_segmentation"))
        for s in used_states(code)
    }
    extruder = next(md.get("value") for md in config.iter("metadata") if md.get("key") == "extruder")
    return spectrum, paint, extruder


def test_parse_mixes_normalizes_and_skips_bad_entries():
    mixes = parse_mixes(_settings(
        filament_mixed_components=["", "", "", "", "1,2,3", "4"],
        filament_mixed_sublayer_ratios=["", "", "", "", "2,1,1", "1"],
        filament_mixed_gradient=["0", "0", "0", "0", "1", "0"],
    ))
    assert list(mixes) == [5]  # a single component is no blend
    assert mixes[5].components == [(1, 0.5), (2, 0.25), (3, 0.25)]
    assert mixes[5].gradient


def test_only_real_filaments_are_mapped(tmp_path):
    src = tmp_path / "in.3mf"
    _make_sample(src)
    project = describe(str(src))
    assert used_filaments(project) == [1, 2, 3]  # 3 directly, 1 and 2 through mix 5
    assert used_mixes(project) == [5]  # mix 6 is not used


def test_mix_becomes_virtual_extruder(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    stats = convert_file(str(src), str(out)).stats
    spectrum, paint, extruder = _output(out)
    assert stats.virtual_extruders == {5: 9}  # after the 8 tool heads of a Prusa printer
    assert paint == {9} and extruder == "3"
    assert spectrum["version"] == 1
    assert [p["id"] for p in spectrum["physical_extruders"]] == list(range(1, 9))
    assert spectrum["physical_extruders"][0]["color"] == "#0086D6"
    assert spectrum["physical_extruders"][3]["color"] == "#808080"  # no filament on T4
    (ve,) = spectrum["virtual_extruders"]
    assert ve["id"] == 9 and ve["kind"] == "fullspectrum" and ve["color"] == "#221745"
    assert ve["components"] == [
        {"extruder": 1, "ratio": 0.2}, {"extruder": 2, "ratio": 0.15}, {"extruder": 3, "ratio": 0.65}
    ]


def test_mix_follows_custom_tool_heads(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    # A mapping for the mixed filament itself is ignored.
    stats = convert_file(str(src), str(out), extruder_map={1: 1, 2: 5, 3: 2, 5: 1}).stats
    spectrum, paint, extruder = _output(out)
    assert stats.virtual_extruders == {5: 9}
    assert paint == {9} and extruder == "2"
    assert [p["color"] for p in spectrum["physical_extruders"]] == [
        "#0086D6", "#000000", "#808080", "#808080", "#EC008C", "#808080", "#808080", "#808080"
    ]
    assert spectrum["virtual_extruders"][0]["components"] == [
        {"extruder": 1, "ratio": 0.2}, {"extruder": 2, "ratio": 0.65}, {"extruder": 5, "ratio": 0.15}
    ]


def test_gradient_mix_is_converted_with_a_warning(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src, ps=_settings(filament_mixed_gradient=["0", "0", "0", "0", "1", "0"]))
    stats = convert_file(str(src), str(out)).stats
    assert stats.virtual_extruders == {5: 9}
    assert any("gradient" in w for w in stats.warnings)


def test_no_mixes_writes_no_colormix_file(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src, paint=None, ps=_settings(filament_is_mixed=["0"] * 6))
    stats = convert_file(str(src), str(out)).stats
    spectrum, _, extruder = _output(out)
    assert spectrum is None and stats.virtual_extruders is None
    assert extruder == "1"  # filament 3 alone, compacted onto tool 1


def test_mixes_follow_a_tool_head_past_8(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    stats = convert_file(str(src), str(out), extruder_map={1: 1, 2: 2, 3: 10}).stats
    spectrum, _, _ = _output(out)
    assert stats.virtual_extruders == {5: 11}
    assert len(spectrum["physical_extruders"]) == 10


def _painting_version(path):
    with zipfile.ZipFile(path) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
    return next(md.text for md in model.iter(f"{{{C}}}metadata") if md.get("name") == "slic3rpe:MmPaintingVersion")


def test_painting_version_2_only_when_extruders_pass_16(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    convert_file(str(src), str(out))
    assert _painting_version(out) == "1"  # blend on extruder 9
    convert_file(str(src), str(out), extruder_map={1: 1, 2: 2, 3: 16})
    assert _painting_version(out) == "2"  # blend on extruder 17


def _application(path):
    with zipfile.ZipFile(path) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
    return next(md.text for md in model.iter(f"{{{C}}}metadata") if md.get("name") == "Application")


def test_producer_reads_as_prusaslicer_only_with_blends(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    convert_file(str(src), str(out))
    assert _application(out) == "PrusaSlicer-2.9.7+panda2prusa"
    _make_sample(src, paint=None, ps=_settings(filament_is_mixed=["0"] * 6))
    convert_file(str(src), str(out))
    assert _application(out) == "panda2prusa"


def test_too_many_extruders_is_an_error(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    with pytest.raises(ValueError, match="up to 32"):
        convert_file(str(src), str(out), extruder_map={1: 1, 2: 2, 3: 32})


def test_mixes_follow_the_printers_tool_count(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    stats = convert_file(str(src), str(out), tools=4).stats
    spectrum, paint, _ = _output(out)
    assert stats.virtual_extruders == {5: 5}  # after the 4 tool heads of an INDX 4T
    assert paint == {5}
    assert [p["id"] for p in spectrum["physical_extruders"]] == [1, 2, 3, 4]
    assert spectrum["virtual_extruders"][0]["id"] == 5


def test_mixes_follow_a_filament_past_the_tool_count(tmp_path):
    src, out = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _make_sample(src)
    stats = convert_file(str(src), str(out), extruder_map={1: 1, 2: 2, 3: 5}, tools=4).stats
    assert stats.virtual_extruders == {5: 6}


def test_too_few_tools_warning(tmp_path):
    src = tmp_path / "in.3mf"
    _make_sample(src)
    project = describe(str(src))  # filaments 1, 2 and 3
    assert too_few_tools(project, 4) is None
    assert too_few_tools(project, 1) == (
        "This file uses 3 filaments, but your printer has 1 tool head. "
        "Filaments on tool heads past T1 won't print."
    )
