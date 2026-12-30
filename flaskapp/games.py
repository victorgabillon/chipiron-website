"""Small website adapters; chess and Atomheart remain the rules authorities."""

from __future__ import annotations

from typing import Any

import chess

MAX_HISTORY = 512
MAX_MOVE_LENGTH = 100
DEFAULT_SEARCH_BUDGET = 500
# Deployment gate: extend only after exact-image qualification for that game.
# Candidate chess tiers 1000/2000/5000/10000 are deliberately not enabled.
QUALIFIED_SEARCH_BUDGETS = {"chess": (500, 1000), "checkers": (500,)}


class InvalidGame(ValueError):
    """The submitted game cannot be replayed legally."""


def validate_search_budget(game: str, budget: Any) -> int:
    if type(budget) is not int or budget not in QUALIFIED_SEARCH_BUDGETS.get(game, ()):
        raise InvalidGame("search_budget must be an integer enabled for this game.")
    return budget


def validate_request(data: Any) -> tuple[str, list[str]]:
    if not isinstance(data, dict) or set(data) - {"game", "moves"}:
        raise InvalidGame("Send an object containing only game and moves.")
    game = data.get("game", "chess")
    moves = data.get("moves", [])
    if game not in ("chess", "checkers"):
        raise InvalidGame("Choose chess or checkers.")
    if not isinstance(moves, list) or len(moves) > MAX_HISTORY:
        raise InvalidGame(f"History must contain at most {MAX_HISTORY} moves.")
    if any(not isinstance(move, str) or not 1 <= len(move) <= MAX_MOVE_LENGTH for move in moves):
        raise InvalidGame("Each move must be a nonempty, bounded string.")
    return game, moves.copy()


class ChessPosition:
    game = "chess"

    def __init__(self, moves: list[str], *, start: str = chess.STARTING_FEN):
        self.board = chess.Board(start)
        if not self.board.is_valid():
            raise InvalidGame("Invalid chess position.")
        self.moves: list[str] = []
        self.labels: list[str] = []
        self.last_move_path: list[str] = []
        for move in moves:
            self.push(move)

    @property
    def turn(self) -> str:
        return "white" if self.board.turn else "black"

    def outcome(self) -> dict[str, Any] | None:
        # The demo automatically claims available repetition/50-move draws.
        result = self.board.outcome(claim_draw=True)
        if result is None:
            return None
        return {"result": result.result(), "reason": result.termination.name.lower()}

    def legal(self) -> list[dict[str, Any]]:
        return [
            {
                "name": move.uci(),
                "path": [chess.square_name(move.from_square), chess.square_name(move.to_square)],
                "label": self.board.san(move),
                "promotion": chess.piece_symbol(move.promotion) if move.promotion else None,
            }
            for move in self.board.legal_moves
        ]

    def push(self, name: str) -> None:
        if self.outcome() is not None:
            raise InvalidGame("A move follows a finished chess game.")
        try:
            move = chess.Move.from_uci(name)
        except ValueError as error:
            raise InvalidGame("Invalid chess move encoding.") from error
        if move not in self.board.legal_moves:
            raise InvalidGame("Illegal chess move.")
        self.labels.append(self.board.san(move))
        self.board.push(move)
        self.moves.append(name)
        self.last_move_path = [
            chess.square_name(move.from_square),
            chess.square_name(move.to_square),
        ]

    def snapshot(self) -> Any:
        from atomheart.games.chess.board.factory import create_board_chi_from_pychess_board

        return create_board_chi_from_pychess_board(
            self.board.copy(stack=True)
        ).into_fen_plus_history()

    def response(self) -> dict[str, Any]:
        pieces = {
            chess.square_name(square): ("w" if piece.color else "b") + piece.symbol().lower()
            for square, piece in self.board.piece_map().items()
        }
        return response(self, pieces, self.board.fen())


def checkers_square(index: int) -> str:
    """Rotate Atomheart's row-major 0..31 board so White starts at the bottom."""
    from atomheart.games.checkers.geometry import sq32_to_rc

    row, col = sq32_to_rc(index)
    return "abcdefgh"[7 - col] + str(row + 1)


class CheckersPosition:
    game = "checkers"

    def __init__(self, moves: list[str], *, start: str | None = None):
        from atomheart.games.checkers.dynamics import CheckersDynamics
        from atomheart.games.checkers.rules import CheckersRules
        from atomheart.games.checkers.state import CheckersState
        from chipiron.environments.checkers.checkers_rules import CheckersRules as OutcomeRules

        rules = CheckersRules(forced_capture=True, crowning_ends_turn=True)
        self.dynamics = CheckersDynamics(rules)
        self.rules = OutcomeRules(inner=rules)
        self.state = CheckersState.from_text(start) if start else CheckersState.standard()
        self.moves: list[str] = []
        self.labels: list[str] = []
        self.last_move_path: list[str] = []
        for move in moves:
            self.push(move)

    @property
    def turn(self) -> str:
        from valanga import Color

        return "white" if self.state.turn == Color.WHITE else "black"

    def outcome(self) -> dict[str, Any] | None:
        from valanga import Color

        result = self.rules.outcome(self.state)
        if result is None:
            return None
        return {"result": "1-0" if result.winner == Color.WHITE else "0-1", "reason": result.reason}

    def legal(self) -> list[dict[str, Any]]:
        actions = []
        for move in self.dynamics.legal_actions(self.state).get_all():
            start, landings, jumped, promotes = move
            path = [checkers_square(square) for square in (start, *landings)]
            label = (" × " if jumped else "–").join(path) + (" ♛" if promotes else "")
            actions.append(
                {
                    "name": self.dynamics.action_name(self.state, move),
                    "path": path,
                    "label": label,
                    "promotion": None,
                }
            )
        return actions

    def push(self, name: str) -> None:
        if self.outcome() is not None:
            raise InvalidGame("A move follows a finished checkers game.")
        legal = {move["name"]: move for move in self.legal()}
        if name not in legal:
            raise InvalidGame("Illegal checkers move; submit the complete capture path.")
        move = self.dynamics.action_from_name(self.state, name)
        self.state = self.dynamics.step(self.state, move).next_state
        self.moves.append(name)
        self.labels.append(legal[name]["label"])
        self.last_move_path = legal[name]["path"]

    def snapshot(self) -> str:
        return self.state.to_text()

    def response(self) -> dict[str, Any]:
        codes = {1: "wm", 2: "wk", -1: "bm", -2: "bk"}
        pieces = {
            checkers_square(index): codes[piece]
            for index, piece in enumerate(self.state.pieces_by_square())
            if piece
        }
        return response(self, pieces, self.state.to_text())


def response(
    position: ChessPosition | CheckersPosition, pieces: dict[str, str], notation: str
) -> dict[str, Any]:
    outcome = position.outcome()
    if outcome is None and len(position.moves) >= MAX_HISTORY:
        outcome = {"result": "*", "reason": "demo_history_limit"}
    return {
        "game": position.game,
        "moves": position.moves,
        "labels": position.labels,
        "last_move_path": position.last_move_path,
        "pieces": pieces,
        "turn": position.turn,
        "notation": notation,
        "outcome": outcome,
        "legal_moves": [] if outcome else position.legal(),
    }


def build_position(game: str, moves: list[str]) -> ChessPosition | CheckersPosition:
    if game == "chess":
        return ChessPosition(moves)
    if game == "checkers":
        return CheckersPosition(moves)
    raise InvalidGame("Unknown game.")
