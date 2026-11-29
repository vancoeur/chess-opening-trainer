"""Auftrag 5 — BEGRENZTE Integrationstests gegen die ECHTE Lichess-Datenbank.
Nur mit ``OT_REAL_DB=1`` und gespeichertem Lichess-Token (QSettings der App);
höchstens ~8 Anfragen, eine nach der anderen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import opening_db as odb  # noqa: E402


def _token():
    from PySide6 import QtCore
    return QtCore.QSettings("OpeningTrainer", "OpeningTrainer").value("lichess_token", "", type=str)


pytestmark = pytest.mark.skipif(os.environ.get("OT_REAL_DB") != "1" or not _token(),
                                reason="echte Datenbanktests nur mit OT_REAL_DB=1 und Token")


@pytest.fixture(scope="module")
def client():
    return odb.ExplorerClient(_token(), min_interval_s=1.5)


def _fen(*uci):
    b = chess.Board()
    for u in uci:
        b.push_uci(u)
    return b.fen()


PROF = odb.DbSettings().profiles()


def test_real_masters_after_e4(client):
    r = client.query(PROF["historisch"], _fen("e2e4"))
    assert r.status == odb.ST_OK and r.total > 100_000 and r.source == "masters"
    assert r.moves_total <= r.total and r.move("c7c5") is not None
    c5 = r.move("c7c5")
    assert c5.total == c5.white + c5.draws + c5.black and c5.average_rating
    assert r.top_games and r.top_games[0].id and r.top_games[0].white.name
    assert r.fetched_at


def test_real_period_filter_reduces_games(client):
    allr = client.query(PROF["historisch"], _fen("e2e4", "c7c5", "c2c3"))
    recent = client.query(PROF["aktuell"], _fen("e2e4", "c7c5", "c2c3"))
    assert allr.status == recent.status == odb.ST_OK
    assert 0 < recent.total < allr.total


def test_real_empty_position(client):
    r = client.query(PROF["historisch"], _fen("h2h4", "h7h5", "h1h3", "h8h6", "h3a3", "h6a6"))
    assert r.status in (odb.ST_EMPTY, odb.ST_OK)
    if r.status == odb.ST_EMPTY:
        assert r.total == 0 and r.error is None


def test_real_player_database_is_separate(client):
    r = client.query(PROF["praxis"], _fen("e2e4"))
    assert r.status == odb.ST_OK and r.source == "lichess" and r.params["ratings"]
    assert all(g.source == "lichess" for g in r.top_games)


def test_real_master_pgn(client):
    r = client.query(PROF["historisch"], _fen("e2e4", "c7c5"))
    gid = r.top_games[0].id
    text, err = client.pgn(gid)
    assert err is None and "[Event " in text and gid in text
    missing, err2 = client.pgn("zzzzzzzz")
    assert missing is None and err2.http_status == 404


def test_real_bad_token_is_auth_error():
    c = odb.ExplorerClient("lip_ungueltig_0000000000", min_interval_s=1.5)
    r = c.query(PROF["historisch"], _fen("d2d4"))
    assert r.status in (odb.ST_FAILED, odb.ST_OK)          # Verhalten ohne gültigen Token ist nicht dokumentiert
    if r.status == odb.ST_FAILED:
        assert r.error.kind in (odb.ERR_AUTH, odb.ERR_HTTP)
