"""Bounded human-only Morpion adapter; released Atomheart owns every rule."""

from importlib.metadata import version
from threading import BoundedSemaphore

from atomheart.games.morpion import MorpionDynamics, Variant, initial_state
from atomheart.games.morpion.dynamics import DIRECTIONS

from flaskapp.games import InvalidGame
from flaskapp.search import SearchBusy

MAX_MOVES = 256
MAX_COORDINATE = 64
DYNAMICS = MorpionDynamics()
ADMISSION = BoundedSemaphore(1)
RULES_VERSION = version("atomheart")
DIRECTION_NAMES = ("Horizontal", "Vertical", "Rising diagonal", "Falling diagonal")
VARIANTS = {"5T": Variant.TOUCHING_5T, "5D": Variant.DISJOINT_5D}


def geometry(action):
    direction, x, y, missing = action
    dx, dy = DIRECTIONS[direction]
    points = [[x + i * dx, y + i * dy] for i in range(5)]
    return {
        "action": list(action),
        "points": points,
        "added": points[missing],
        "label": f"{DIRECTION_NAMES[direction]} · add ({points[missing][0]}, {points[missing][1]})",
    }


def position(data):
    if not isinstance(data, dict) or set(data) not in ({"moves"}, {"moves", "variant"}):
        raise InvalidGame("Send moves and, optionally, a 5T or 5D variant.")
    variant = data.get("variant", "5T")
    if not isinstance(variant, str) or variant not in VARIANTS:
        raise InvalidGame("Choose the supported Morpion variant 5T or 5D.")
    moves = data["moves"]
    if not isinstance(moves, list) or len(moves) > MAX_MOVES:
        raise InvalidGame(f"This web demonstration supports at most {MAX_MOVES} moves.")
    for action in moves:
        if (
            not isinstance(action, list)
            or len(action) != 4
            or any(type(value) is not int for value in action)
            or action[0] not in range(4)
            or action[3] not in range(5)
            or any(abs(value) > MAX_COORDINATE for value in action[1:3])
        ):
            raise InvalidGame("Invalid or out-of-bounds Morpion action.")
    if not ADMISSION.acquire(blocking=False):
        raise SearchBusy("A Morpion position is being checked. Try again shortly.")
    try:
        state = initial_state(VARIANTS[variant])
        original = sorted(state.points)
        for index, action in enumerate(moves):
            try:
                state = DYNAMICS.next_state(state, tuple(action))
            except (ValueError, TypeError) as error:
                raise InvalidGame(f"Illegal Morpion move at position {index + 1}.") from error
        legal = DYNAMICS.all_legal_actions(state)
        return {
            "schema": 1,
            "game": "morpion",
            "variant": variant,
            "rules": f"Atomheart {RULES_VERSION}",
            "original": original,
            "points": sorted(state.points),
            "moves": moves,
            "lines": [geometry(action) for action in moves],
            "legal_moves": [geometry(action) for action in legal],
            "legal_count": len(legal),
            "terminal": not legal,
            "limit_reached": len(moves) == MAX_MOVES,
            "max_moves": MAX_MOVES,
            "coordinate_limit": MAX_COORDINATE,
        }
    finally:
        ADMISSION.release()
