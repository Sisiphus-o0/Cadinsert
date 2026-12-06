import warnings

import pytest

from cadinsert.cli import main
from cadinsert.export import export_part, write_preview
from cadinsert.iso1832 import parse_designation
from cadinsert.params import params_from_designation
from cadinsert.solid import build_turning_insert


@pytest.fixture(scope="module")
def part():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return build_turning_insert(params_from_designation(parse_designation("CCMT09T304")))


@pytest.mark.parametrize("ext, magic", [
    ("step", b"ISO-10303-21"), ("stp", b"ISO-10303-21"), ("stl", None), ("glb", b"glTF"),
    ("gltf", b"{"), ("brep", b"DBRep"),
])
def test_export_formats(part, tmp_path, ext, magic):
    out = tmp_path / f"x.{ext}"
    export_part(part, str(out))
    data = out.read_bytes()
    assert len(data) > 1000
    if magic:
        assert data.lstrip()[:len(magic)] == magic


def test_unknown_extension_is_refused(part, tmp_path):
    with pytest.raises(ValueError, match="Format de sortie inconnu"):
        export_part(part, str(tmp_path / "x.obj"))


def test_svg_preview(part, tmp_path):
    out = tmp_path / "x.svg"
    write_preview(part, str(out))
    assert out.read_text().lstrip().startswith(("<?xml", "<svg"))


def test_png_preview(part, tmp_path):
    pytest.importorskip("matplotlib")
    out = tmp_path / "x.png"
    write_preview(part, str(out), title="CCMT09T304")
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_cli_format_and_preview(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["generate", "CNMG120408", "--format", "stl", "--preview", "apercu.svg"]) == 0
    assert (tmp_path / "CNMG120408.stl").exists()
    assert (tmp_path / "apercu.svg").exists()
    # Extension inconnue refusee avant toute construction.
    assert main(["generate", "CNMG120408", "-o", "x.obj"]) == 1
    assert "Format de sortie inconnu" in capsys.readouterr().err
