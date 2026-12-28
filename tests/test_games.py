"""Rules-boundary regressions against the installed game libraries."""

import chess
import pytest
from atomheart.games.checkers.state import CheckersState
from valanga import Color

from flaskapp.games import CheckersPosition, ChessPosition, InvalidGame, checkers_square


def test_chess_history_and_draw():
    moves = (["g1f3", "g8f6", "f3g1", "f6g8"] * 2)[:7]
    position = ChessPosition(moves)
    assert position.outcome()["reason"] == "threefold_repetition"
    snapshot = position.snapshot()
    assert len(snapshot.historical_boards) == len(moves)
    assert snapshot.historical_moves == moves
    from atomheart.games.chess.board import create_board_chi

    restored = create_board_chi(fen_with_history=snapshot)
    assert restored.chess_board.can_claim_threefold_repetition()


def test_chess_promotion_and_terminal():
    game = ChessPosition([], start="7k/P7/8/8/8/8/8/7K w - - 0 1")
    assert {move["name"] for move in game.legal() if move["promotion"]} == {
        "a7a8q",
        "a7a8r",
        "a7a8b",
        "a7a8n",
    }
    game.push("a7a8n")
    assert game.board.piece_at(chess.A8).piece_type == chess.KNIGHT
    mate = ChessPosition(["f2f3", "e7e5", "g2g4", "d8h4"])
    assert mate.outcome() == {"result": "0-1", "reason": "checkmate"}
    with pytest.raises(InvalidGame):
        mate.push("e2e4")
    stale = ChessPosition([], start="7k/5K2/6Q1/8/8/8/8/8 b - - 0 1")
    assert stale.outcome()["reason"] == "stalemate"
    with pytest.raises(InvalidGame):
        ChessPosition([], start="8/8/8/8/8/8/8/8 w - - 0 1")


def state_at(white, black, *, kings=(), turn=Color.WHITE):
    lookup = {checkers_square(i): i for i in range(32)}

    def bits(squares):
        return sum(1 << lookup[square] for square in squares)

    return CheckersState(wm=bits(white), wk=bits(kings), bm=bits(black), bk=0, turn=turn).to_text()


def test_checkers_mapping_mandatory_full_capture():
    assert checkers_square(0) == "g1"
    assert checkers_square(31) == "b8"
    assert len({checkers_square(i) for i in range(32)}) == 32
    game = CheckersPosition([], start=state_at(["a1", "c3"], ["d4", "f6", "h8"]))
    legal = game.legal()
    assert len(legal) == 1
    assert legal[0]["path"] == ["c3", "e5", "g7"]
    with pytest.raises(InvalidGame):
        game.push(legal[0]["name"].rsplit("x", 1)[0])
    game.push(legal[0]["name"])
    assert game.response()["last_move_path"] == ["c3", "e5", "g7"]
    assert game.response()["pieces"] == {"a1": "wm", "g7": "wm", "h8": "bm"}
    assert game.turn == "black"


def test_checkers_crowning_and_terminal_boundaries():
    game = CheckersPosition([], start=state_at(["b6"], ["c7", "e7"]))
    move = game.legal()[0]
    assert move["path"] == ["b6", "d8"]
    game.push(move["name"])
    assert game.response()["pieces"]["d8"] == "wk"
    assert game.turn == "black"
    exhausted = CheckersPosition([], start=state_at(["a1"], []))
    assert exhausted.outcome() == {"result": "1-0", "reason": "piece_exhaustion"}
    blocked = CheckersPosition([], start=state_at(["a7"], ["b8"]))
    assert blocked.outcome() == {"result": "0-1", "reason": "no_moves"}
