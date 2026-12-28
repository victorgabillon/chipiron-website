"""One disposable, CPU-bounded engine process; no shared player or RNG state."""

import contextlib
import json
import random
import resource
import sys
import time
from dataclasses import replace

from flaskapp.games import build_position
from flaskapp.identity import MODEL_DIR, build_identity, verify_model

BRANCH_LIMITS = {"chess": 500, "checkers": 500}
CPU_SECONDS = 12


def recommend(game: str, moves: list[str]) -> dict:
    from chipiron.players.player_ids import PlayerConfigTag
    from chipiron.scripts.chipiron_args import ImplementationArgs

    build_identity()
    position = build_position(game, moves)
    if position.response()["outcome"]:
        raise ValueError("The game is over.")
    setup_started = time.monotonic()
    if game == "chess":
        from chipiron.environments.chess.players.factory.factory import create_chess_player
        from chipiron.models.model_bundle import ModelBundleRef

        args = PlayerConfigTag.CHIPIRON.get_players_args()
        master = args.main_move_selector.evaluator_args.master_board_evaluator
        manifest = verify_model()
        bundle = replace(
            master.board_evaluator.neural_nets_model_and_architecture,
            model_bundle=ModelBundleRef(
                uri=str(MODEL_DIR.resolve()), weights_file=manifest["weights_file"]
            ),
        )
        master.board_evaluator = replace(
            master.board_evaluator, neural_nets_model_and_architecture=bundle
        )
        args.oracle_play = False
        master.oracle_evaluation = False
        args.main_move_selector.anemone_args.stopping_criterion = replace(
            args.main_move_selector.anemone_args.stopping_criterion,
            tree_branch_limit=BRANCH_LIMITS[game],
        )
        player = create_chess_player(
            args=args,
            policy_oracle=None,
            value_oracle=None,
            terminal_oracle=None,
            random_generator=random.Random(0),
            implementation_args=ImplementationArgs(),
            universal_behavior=True,
        )
    else:
        from chipiron.environments.checkers.players.wiring.checkers_wiring import (
            BuildCheckersGamePlayerArgs,
            build_checkers_game_player,
        )
        from chipiron.players.player_args import PlayerFactoryArgs
        from valanga import Color

        args = PlayerConfigTag.CHECKERS_TREE_PIECECOUNT.get_players_args()
        args.main_move_selector.anemone_args.stopping_criterion = replace(
            args.main_move_selector.anemone_args.stopping_criterion,
            tree_branch_limit=BRANCH_LIMITS[game],
        )
        player = build_checkers_game_player(
            BuildCheckersGamePlayerArgs(
                player_factory_args=PlayerFactoryArgs(player_args=args, seed=0),
                player_role=Color.WHITE if position.turn == "white" else Color.BLACK,
                implementation_args=ImplementationArgs(),
                universal_behavior=True,
            )
        ).player
    setup_ms = round((time.monotonic() - setup_started) * 1000, 2)
    started = time.monotonic()
    recommendation = player.select_move(state_snapshot=position.snapshot(), seed=0)
    elapsed_ms = round((time.monotonic() - started) * 1000, 2)
    name = recommendation.recommended_name
    if name not in {move["name"] for move in position.legal()}:
        raise RuntimeError("Engine returned a move outside the legal set.")
    return {
        "move": name,
        "elapsed_ms": elapsed_ms,
        "setup_ms": setup_ms,
        "tree_branch_limit": BRANCH_LIMITS[game],
    }


def main() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1))
    request = json.loads(sys.stdin.read(32769))
    with contextlib.redirect_stdout(sys.stderr):
        import torch

        torch.set_num_threads(1)
        torch.set_num_interop_threads(1)
        result = recommend(request["game"], request["moves"])
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
