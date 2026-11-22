"""Run one leased short game. Java's committed steps are the only recovery log."""

from dataclasses import dataclass, field
import time
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command
from langsmith import tracing_context

from .control import ControlPlaneError
from .runner import LeaseGuard, RunFailure, Worker, event
from .shortgame import ShortGame
from .shortgame_runner import apply_decision, request_decision, restore_game


@dataclass(repr=False)
class ShortGameRun:
    worker: Worker
    claim: dict
    spec: dict
    guard: LeaseGuard
    game: ShortGame = field(init=False)


class Turn(TypedDict, total=False):
    step: int
    attempt_id: str
    attempt_number: int
    started: float
    response: dict


def restore(state: Turn, runtime: Runtime[ShortGameRun]) -> dict:
    run = runtime.context
    run.guard.check()
    rows = run.worker.client.request("GET", f"/api/runs/{run.claim['runId']}/steps", retry=True)
    run.game = restore_game(run.claim["config"], run.spec["seed"], rows)
    return {"step": run.game.step + 1}


def reserve(state: Turn, runtime: Runtime[ShortGameRun]) -> Command[Literal["decide", "__end__"]]:
    run = runtime.context
    reservation = run.worker.reserve_attempt(run.claim, run.spec["caseId"], run.guard, step=state["step"])
    if reservation is None:
        return Command(goto=END)
    return Command(goto="decide", update={
        "attempt_id": reservation["attemptId"], "attempt_number": reservation["attemptNumber"],
    })


def decide(state: Turn, runtime: Runtime[ShortGameRun]) -> Command[Literal["validate", "commit"]]:
    run = runtime.context
    run.guard.check()
    started = time.monotonic()
    response = request_decision(run.game, run.claim["config"], run.spec["seed"],
                                client_factory=run.worker.shortgame_client_factory)
    # A transport or provider failure still needs a durable attempt outcome.
    target = "validate" if response["outcome"] == "SUCCESS" else "commit"
    return Command(goto=target, update={"response": response, "started": started})


def validate(state: Turn, runtime: Runtime[ShortGameRun]) -> dict:
    return {"response": apply_decision(runtime.context.game, state["response"])}


def commit(state: Turn, runtime: Runtime[ShortGameRun]) -> Command[Literal["reserve", "backoff", "__end__"]]:
    run = runtime.context
    run.guard.check()
    result = state["response"]
    attempt_id = state["attempt_id"]
    run_id = run.claim["runId"]
    ack = run.worker.client.request(
        "POST", f"/api/worker/runs/{run_id}/attempts/{attempt_id}/step",
        {**result, "leaseToken": run.claim["leaseToken"],
         "latencyMs": max(0, round((time.monotonic() - state["started"]) * 1000))},
        retry=True,
    )
    status = ack.get("caseStatus") if isinstance(ack, dict) else None
    confirmed_terminal = status == "SUCCESS" and result["terminal"]
    confirmed_failure = status == "ERROR" and result["outcome"] == "ERROR"
    if confirmed_terminal or confirmed_failure:
        target = END
    elif status != "PENDING" or result["terminal"]:
        raise ControlPlaneError(0, "INVALID_RESPONSE", "inconsistent step acknowledgement")
    elif result["outcome"] == "SUCCESS":
        target = "reserve"
    elif result["retryable"]:
        target = "backoff"
    else:
        raise RunFailure(result["errorType"], result["errorMessage"])
    event("step_finished", runId=run_id, caseId=run.spec["caseId"], step=state["step"],
          attemptId=attempt_id, outcome=result["outcome"], errorType=result["errorType"], nextNode=target)
    return Command(goto=target, update={"step": run.game.step + 1})


def backoff(state: Turn, runtime: Runtime[ShortGameRun]) -> dict:
    run = runtime.context
    run.guard.wait(min(run.worker.retry_delay * 2 ** (state["attempt_number"] - 1), 5.0))
    return {}


def _build_graph():
    builder = StateGraph(Turn, context_schema=ShortGameRun)
    for node in (restore, reserve, decide, validate, commit, backoff):
        builder.add_node(node)
    builder.add_edge(START, "restore")
    builder.add_edge("restore", "reserve")
    builder.add_edge("validate", "commit")
    builder.add_edge("backoff", "reserve")
    return builder.compile(name="shortgame-v1", checkpointer=False)


SHORTGAME_GRAPH = _build_graph()


def run_shortgame(worker: Worker, claim: dict, spec: dict, guard: LeaseGuard) -> None:
    config = claim["config"]
    attempts = min(config["maxCalls"], config["stepLimit"] * config["maxAttempts"])
    # A retry can visit five nodes. Leave room for restore, exit, and a final budget refusal.
    graph_config = {"recursion_limit": 5 * attempts + 4}
    # Task inputs and raw model output stay in the evaluation system, including when
    # the host enables LangSmith for other applications.
    with tracing_context(enabled=False):
        SHORTGAME_GRAPH.invoke({}, config=graph_config, context=ShortGameRun(worker, claim, spec, guard))
