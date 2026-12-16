"""Das Testfenster darf nie auf echte PGN-Dateien zeigen."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("testfenster", Path(__file__).parent.parent / "tools" / "testfenster.py")
tf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tf)


def test_all_pgn_sources_point_to_copies(tmp_path):
    real, folder, single = tmp_path / "real", tmp_path / "Repertoire", tmp_path / "x" / "Schottisch.pgn"
    for d in (real, folder, single.parent):
        d.mkdir(parents=True)
    (folder / "a.pgn").write_text("a")
    single.write_text("b")
    (real / "settings.json").write_text(json.dumps(
        {"pgn_sources": [str(folder), str(single), str(tmp_path / "weg.pgn")], "last_pgn_path": str(single)}))
    dest = tmp_path / "kopie"
    dest.mkdir()
    data = tf.prepare(real, dest)
    s = json.loads((data / "settings.json").read_text())
    paths = s["pgn_sources"] + [s["last_pgn_path"]]
    assert len(s["pgn_sources"]) == 2
    assert all(Path(p).is_relative_to(dest) and Path(p).exists() for p in paths)
    assert (Path(s["pgn_sources"][0]) / "a.pgn").read_text() == "a"
