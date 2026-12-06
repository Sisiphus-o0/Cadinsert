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
    assert "diam. 5.16 mm catalogue" in turning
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


def test_batch(tmp_path, capsys):
    listing = tmp_path / "liste.txt"
    listing.write_text(
        "# commentaire\n"
        "CNMG120408\n"
        "\n"
        "CCMT09T304 --origin corner   # options par ligne\n"
        "DCMT11T304 -o dcmt.stl\n"
        "CNMG120408XX\n"
        "CNMA120408 --thickness 0\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    code = main(["batch", str(listing), "-d", str(out), "--preview", "svg",
                 "--palette", str(out / "palette.step")])
    captured = capsys.readouterr()
    assert code == 1  # deux lignes en erreur
    assert "Erreur ligne 6 (CNMG120408XX)" in captured.err
    assert "Erreur ligne 7 (CNMA120408)" in captured.err
    assert "3 plaquette(s) generee(s), 2 erreur(s)." in captured.out
    for name in ("CNMG120408.step", "CNMG120408.svg", "CCMT09T304_org-corner.step", "dcmt.stl",
                 "dcmt.svg", "palette.step"):
        assert (out / name).stat().st_size > 0, name


def test_batch_from_stdin(tmp_path, monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("TNMG160408\n"))
    assert main(["batch", "-", "-d", str(tmp_path), "--format", "stl"]) == 0
    assert (tmp_path / "TNMG160408.stl").exists()


def test_batch_empty_list(tmp_path, capsys):
    listing = tmp_path / "vide.txt"
    listing.write_text("# rien\n", encoding="utf-8")
    assert main(["batch", str(listing)]) == 1
    assert "Aucune designation" in capsys.readouterr().err
