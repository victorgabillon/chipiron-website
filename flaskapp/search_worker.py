"""Persistent imports only: every search constructs fresh player, state and RNG."""

import contextlib
import ctypes
import gc
import json
import logging
import math
import os
import random
import resource
import signal
import sys
import time
from dataclasses import replace

from flaskapp.evidence import recommendation_evidence
from flaskapp.games import (
    DEFAULT_SEARCH_BUDGET,
    build_position,
    validate_request,
    validate_search_budget,
)
from flaskapp.identity import MODEL_DIR, build_identity, verify_model

CPU_SECONDS = 12


def recommend(
    game: str,
    moves: list[str],
    *,
    include_evidence: bool = False,
    search_budget: int = DEFAULT_SEARCH_BUDGET,
) -> dict:
    validate_search_budget(game, search_budget)
    from chipiron.players.player_ids import PlayerConfigTag
    from chipiron.scripts.chipiron_args import ImplementationArgs

    validation_started = time.monotonic()
    build_identity()
    position = build_position(game, moves)
    if position.response()["outcome"]:
        raise ValueError("The game is over.")
    validation_ms = round((time.monotonic() - validation_started) * 1000, 2)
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
            tree_branch_limit=search_budget,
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
            tree_branch_limit=search_budget,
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
    legal = position.legal()
    if name not in {move["name"] for move in legal}:
        raise RuntimeError("Engine returned a move outside the legal set.")
    result = {
        "move": name,
        "elapsed_ms": elapsed_ms,
        "setup_ms": setup_ms,
        "validation_ms": validation_ms,
        "tree_branch_limit": search_budget,
    }
    if include_evidence:
        try:
            evidence = recommendation_evidence(recommendation, game, moves, legal)
            if evidence is not None:
                result["evidence"] = evidence
        except Exception:
            # Optional presentation must never invalidate a legal engine reply.
            # Do not expose engine objects, internal paths or exception contents.
            logging.getLogger(__name__).warning("Optional recommendation evidence omitted")
    return result


def arm_cpu_budget() -> None:
    """RLIMIT_CPU is cumulative: advance only the soft limit from actual CPU used."""
    used = resource.getrusage(resource.RUSAGE_SELF)
    soft = math.ceil(used.ru_utime + used.ru_stime) + CPU_SECONDS
    _, hard = resource.getrlimit(resource.RLIMIT_CPU)
    if hard != resource.RLIM_INFINITY and soft > hard:
        raise RuntimeError("Inherited CPU ceiling cannot admit another complete search")
    resource.setrlimit(resource.RLIMIT_CPU, (soft, hard))


def preload() -> None:
    # Import both games before accepting a job. No player/model instance is cached.
    import torch
    from chipiron.environments.checkers.players.wiring import checkers_wiring  # noqa: F401
    from chipiron.environments.chess.players.factory import factory  # noqa: F401
    from chipiron.players import player_ids  # noqa: F401

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    build_identity()


def main() -> None:
    # Linux Cloud Run: kill an active child if its web owner dies abruptly. Check
    # the parent again to close the race between process creation and prctl.
    expected_parent = int(os.environ.get("WEBSITE_WORKER_PARENT", os.getppid()))
    if sys.platform == "linux":
        if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "Cannot bind engine process to its owner")
        if os.getppid() != expected_parent:
            return
    signal.signal(signal.SIGXCPU, signal.SIG_DFL)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    arm_cpu_budget()
    started = time.monotonic()
    with contextlib.redirect_stdout(sys.stderr):
        preload()
    print(
        json.dumps({"status": "ready", "imports_ms": (time.monotonic() - started) * 1000}),
        flush=True,
    )
    for _ in range(100):
        frame = sys.stdin.buffer.readline(32769)
        if not frame:
            return  # Parent closed its input: no orphan idle engine.
        if len(frame) > 32768 or not frame.endswith(b"\n"):
            raise ValueError("Unbounded engine input")
        data = json.loads(frame)
        if not isinstance(data, dict):
            raise ValueError("Invalid search request")
        search_budget = data.pop("search_budget", DEFAULT_SEARCH_BUDGET)
        include_evidence = data.pop("include_evidence", False)
        if not isinstance(include_evidence, bool):
            raise ValueError("Invalid evidence option")
        game, moves = validate_request(data)
        validate_search_budget(game, search_budget)
        arm_cpu_budget()
        started = time.monotonic()
        cpu_started = time.process_time()
        with contextlib.redirect_stdout(sys.stderr):
            result = recommend(
                game, moves, include_evidence=include_evidence, search_budget=search_budget
            )
            # Player/search graphs may contain cycles; retain imports, not trees.
            gc.collect()
        result["worker_ms"] = round((time.monotonic() - started) * 1000, 2)
        result["cpu_ms"] = round((time.process_time() - cpu_started) * 1000, 2)
        result["worker_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
