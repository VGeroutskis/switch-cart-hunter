import sys

import pytest

from switch_cart_hunter.__main__ import main


def test_check_unknown_game_exits_2(synthetic_db, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["prog", "--check-game", "Nope", "--check-store", "Skroutz"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "Nope" in capsys.readouterr().err
