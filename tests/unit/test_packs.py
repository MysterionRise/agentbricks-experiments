from pathlib import Path

import pytest

from abx import cli
from abx.config import load_settings
from abx.packs import PackError, list_packs, load_pack


def _write_pack(root: Path, name: str, body: str) -> Path:
    folder = root / name
    (folder / "evals").mkdir(parents=True)
    (folder / "corpus").mkdir()
    (folder / "pack.toml").write_text(body)
    return folder


def test_repo_packs_load(repo_root: Path):
    assert "halcyon" in list_packs(repo_root / "packs")
    pack = load_pack("halcyon", repo_root / "packs")
    assert pack.frozen
    assert pack.seed_path.is_file()
    assert pack.corpus_dir.is_dir()
    assert pack.seed_file_sha8() == pack.seed_sha8, "frozen Halcyon seed was edited"
    assert pack.targets == ("ka",)


def test_missing_pack_raises(tmp_path: Path):
    with pytest.raises(PackError, match="not found"):
        load_pack("nope", tmp_path)


def test_name_mismatch_raises(tmp_path: Path):
    _write_pack(tmp_path, "a", '[pack]\nname = "b"\n')
    with pytest.raises(PackError, match="does not match"):
        load_pack("a", tmp_path)


def test_packs_dir_from_env(monkeypatch, tmp_path: Path):
    _write_pack(tmp_path, "x", '[pack]\nname = "x"\n')
    monkeypatch.setenv("ABX_PACKS_DIR", str(tmp_path))
    assert list_packs() == ["x"]
    assert load_pack("x").root == tmp_path / "x"


def test_settings_precedence_env_over_pack_over_default(monkeypatch, tmp_path: Path):
    _write_pack(
        tmp_path,
        "p",
        '[pack]\nname = "p"\n[settings]\nschema = "from_pack"\nvolume = "pack_vol"\n',
    )
    pack = load_pack("p", tmp_path)
    s = load_settings(pack, environ={})
    assert (s.catalog, s.schema_name, s.volume) == ("abx_demo", "from_pack", "pack_vol")
    # An ABX_ variable in the environment wins over the pack's default.
    monkeypatch.setenv("ABX_SCHEMA", "from_env")
    s = load_settings(pack)
    assert (s.schema_name, s.volume) == ("from_env", "pack_vol")


def test_unknown_pack_setting_is_a_typo(tmp_path: Path):
    _write_pack(tmp_path, "p", '[pack]\nname = "p"\n[settings]\nshcema = "x"\n')
    with pytest.raises(PackError, match="unknown setting 'shcema'"):
        load_settings(load_pack("p", tmp_path), environ={})


def test_paths_command_prints_resolved_names(capsys):
    assert cli.main(["--pack", "halcyon", "paths", "reports"]) == 0
    assert capsys.readouterr().out.strip() == "/Volumes/abx_demo/halcyon/ka_data/reports"


def test_unknown_pack_exits_2():
    assert cli.main(["--pack", "does-not-exist", "validate"]) == 2


def test_validate_refuses_an_edited_frozen_seed(tmp_path: Path, repo_root: Path):
    src = load_pack("halcyon", repo_root / "packs")
    folder = _write_pack(
        tmp_path,
        "halcyon",
        (src.root / "pack.toml").read_text(),
    )
    (folder / "corpus" / "doc.md").write_text("# Doc\n\nText.\n")
    seed = src.seed_path.read_text()
    (folder / "evals" / "seed.jsonl").write_text(seed + "\n")  # one extra newline
    assert cli.main(["--packs-dir", str(tmp_path), "--pack", "halcyon", "validate"]) == 2
    (folder / "evals" / "seed.jsonl").write_text(seed)
    assert cli.main(["--packs-dir", str(tmp_path), "--pack", "halcyon", "validate"]) == 0
