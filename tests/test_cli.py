import pytest

from cadinsert.cli import main

EXPLICIT = ["--shape", "S", "--size", "12.7", "--thickness", "4.76", "--corner-radius", "0.8",
            "--clearance-angle", "0", "--hole-style", "plain"]


def test_info_shows_resolved_dimensions(capsys):
    assert main(["generate", "CNMG120408", "--info"]) == 0
    out = capsys.readouterr().out
    assert "cercle inscrit 12.700 mm" in out
    assert "Epaisseur: 4.763 mm" in out


def test_generate_writes_step(tmp_path, capsys):
    out = tmp_path / "ccmt.step"
    assert main(["generate", "CCMT09T304", "-o", str(out)]) == 0
    assert out.stat().st_size > 1000


def test_invalid_values_give_clean_error(capsys):
    assert main(["generate", "CNMA120408", "--thickness", "0"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("Erreur:")
    assert "Traceback" not in err


def test_missing_output_folder_gives_clean_error(tmp_path, capsys):
    assert main(["generate", "CNMA120408", "-o", str(tmp_path / "absent" / "x.step")]) == 1
    assert "Dossier de sortie inexistant" in capsys.readouterr().err


def test_kind_milling_applies_without_designation(capsys):
    main(["generate", *EXPLICIT, "--info"])
    turning = capsys.readouterr().out
    main(["generate", *EXPLICIT, "--kind", "milling", "--info"])
    milling = capsys.readouterr().out
    assert "diam. 5.08 mm" in turning
    assert "diam. 5.71 mm" in milling


def test_edge_chamfer_angle_option(capsys):
    assert main(["generate", "CNMA120408", "--edge-chamfer", "0.2", "--edge-chamfer-angle", "30",
                 "--info"]) == 0
    assert "chanfrein 0.2 mm a 30 deg" in capsys.readouterr().out


def test_warnings_are_short(capsys):
    assert main(["generate", "PNMN120408", "--info"]) == 0
    err = capsys.readouterr().err
    assert err.startswith("Attention:")
    assert "warnings.warn" not in err


def test_shapes(capsys):
    assert main(["shapes"]) == 0
    out = capsys.readouterr().out
    assert "T3=3.969" in out
    assert "Losange 50deg" in out


@pytest.mark.parametrize("argv, message", [
    (["generate", "CNMG120408", "--shape", "T", "--info"], "--shape ne s'utilise que sans designation"),
    (["generate", "CNMG120408", "--ratio", "3", "--info"], "--ratio est sans effet"),
    (["generate", "TNMG160408", "--angle", "50", "--info"], "--angle est sans effet"),
    (["generate", "CNMG120408", "--n-sides", "7", "--info"], "--n-sides est sans effet"),
    (["generate", "CNMG120408-PM/4325", "--info"], "Code fabricant invalide"),
    (["generate", "--info"], "fournissez une designation"),
])
def test_ignored_or_invalid_options_are_refused(argv, message, capsys):
    assert main(argv) == 1
    err = capsys.readouterr().err
    assert err.startswith("Erreur:") and message in err


def test_shape_options_where_they_apply(capsys):
    assert main(["generate", "SNMA120408", "--n-sides", "6", "--info"]) == 0
    assert main(["generate", "CNMG120408", "--angle", "75", "--info"]) == 0
    # Ronde en parametres explicites : pas de rayon de bec a fournir.
    assert main(["generate", "--shape", "R", "--size", "12", "--thickness", "4.76",
                 "--clearance-angle", "7", "--info"]) == 0
    assert main(["generate", "RCMT1204MO", "--info"]) == 0


def test_debug_shows_the_trace_of_value_errors():
    with pytest.raises(ValueError):
        main(["--debug", "generate", "CNMA120408", "--thickness", "0", "--info"])
