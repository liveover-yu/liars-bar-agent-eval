"""Run a paired short-game experiment or replay its saved decisions offline."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval_worker.shortgame_runner import restore_game
from scripts.run_model_experiment import ControlAPI, TERMINAL


def replay(run):
    cfg = run["config"]
    for row in run["steps"]:
        if json.dumps(json.loads(row["content"]), sort_keys=True) != json.dumps(row["action"], sort_keys=True):
            raise ValueError(f"{run['runId']} step {row['step']}: response differs from committed action")
    game = restore_game(cfg, cfg["seed"], run["steps"])
    if len(run["steps"]) != run["report"]["committedSteps"]:
        raise ValueError(f"{run['runId']}: committed step count mismatch")
    if run["report"]["status"] == "SUCCEEDED" and not game.reason:
        raise ValueError(f"{run['runId']}: successful run has no terminal action")


def summarize(runs):
    rows = {}
    for strategy in ("state", "history"):
        group = [r for r in runs if r["config"]["strategy"] == strategy]
        calls = sum(r["report"]["callCount"] for r in group)
        errors = Counter()
        for r in group:
            errors.update(r["report"]["errorCounts"])
        rows[strategy] = {
            "scheduled": len(group),
            "completed": sum(r["report"]["status"] == "SUCCEEDED" for r in group),
            "committedActions": sum(len(r["steps"]) for r in group),
            "reservedCalls": calls,
            "callsPerScheduledGame": calls / len(group) if group else None,
            "unknownAttempts": sum(r["report"]["unfinishedAttempts"] for r in group),
            "errorCounts": dict(errors),
            "terminalReasons": dict(Counter(r["steps"][-1]["reason"] for r in group
                                           if r["steps"] and r["steps"][-1]["terminal"])),
        }
    return rows


def run_experiment(args):
    if len(set(args.seats)) != len(args.seats) or len(set(args.seeds)) != len(args.seeds):
        raise ValueError("seats and seeds must be unique")
    if any(not 0 <= seed <= 2147483647 for seed in args.seeds):
        raise ValueError("seed outside supported range")
    if args.timeout <= 0:
        raise ValueError("timeout must be positive")
    plans = [
        {"suiteVersion": "shortgame-v1", "mode": args.mode,
         "model": args.model or ("mock-policy" if args.mode == "mock" else "deepseek-chat"),
         "strategy": strategy, "seat": seat, "seed": seed, "stepLimit": args.steps,
         "maxAttempts": 1, "maxCalls": args.steps, "maxOutputTokens": 1024,
         "timeoutSeconds": 45, "temperature": 0}
        for seed in args.seeds for seat in args.seats for strategy in ("state", "history")
    ]
    print(f"{len(plans)} runs; at most {len(plans) * args.steps} reservations; mode={args.mode}", flush=True)
    if not args.execute:
        return 0
    runs = []
    if args.out.exists():
        previous = json.loads(args.out.read_text(encoding="utf-8"))
        if (previous.get("experiment") != args.experiment or previous.get("plannedRuns") != len(plans)
                or [r["config"] for r in previous["runs"]] != plans[:len(previous["runs"])]):
            raise ValueError("output belongs to another experiment; choose another path")
        for record in previous["runs"]:
            replay(record)
        runs = previous["runs"]
    api = ControlAPI(args.server)
    for cfg in plans[len(runs):]:
        key = f"shortgame:{args.experiment}:{cfg['seed']}:{cfg['seat']}:{cfg['strategy']}"
        run = api.request("POST", "/api/runs", cfg, key)
        path = "/api/runs/" + run["runId"]
        print(f"{cfg['mode']} {cfg['seed']} {cfg['seat']} {cfg['strategy']} {run['runId']}", flush=True)
        deadline = time.monotonic() + args.timeout
        while run["status"] not in TERMINAL:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{run['runId']}: timed out; use the same experiment ID to resume export")
            time.sleep(0.25)
            run = api.request("GET", path)
        record = {"runId": run["runId"], "config": cfg, "report": api.request("GET", path + "/report"),
                  "steps": api.request("GET", path + "/steps")}
        if run["status"] != "SUCCEEDED":
            record["caseResults"] = api.request("GET", path + "/results")["items"]
        replay(record)
        runs.append(record)
        artifact = {"suiteVersion": "shortgame-v1", "experiment": args.experiment,
                    "plannedRuns": len(plans), "runs": runs, "summary": summarize(runs)}
        args.out.parent.mkdir(parents=True, exist_ok=True)
        temp = args.out.with_suffix(args.out.suffix + ".tmp")
        temp.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(args.out)
    print(json.dumps(summarize(runs), ensure_ascii=False))
    return 0 if all(run["report"]["status"] == "SUCCEEDED" for run in runs) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--server", default="http://127.0.0.1:8080")
    run.add_argument("--experiment", required=True, help="stable ID for safe resubmission")
    run.add_argument("--mode", choices=("mock", "llm"), default="mock")
    run.add_argument("--model")
    run.add_argument("--seeds", type=int, nargs="+", default=[42])
    run.add_argument("--seats", choices=["P1", "P2", "P3", "P4"], nargs="+", default=["P1", "P2", "P3", "P4"])
    run.add_argument("--steps", type=int, choices=range(1, 33), default=3)
    run.add_argument("--timeout", type=int, default=300, help="seconds per run")
    run.add_argument("--out", required=True, type=Path)
    run.add_argument("--execute", action="store_true", help="submit the plan (llm mode can incur charges)")
    verify = sub.add_parser("replay")
    verify.add_argument("artifact", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        return run_experiment(args)
    artifact = json.loads(args.artifact.read_text(encoding="utf-8"))
    pairs = Counter((r["config"]["seed"], r["config"]["seat"], r["config"]["strategy"]) for r in artifact["runs"])
    paired = all(count == 1 and pairs[(seed, seat, "state")] == pairs[(seed, seat, "history")] == 1
                 for (seed, seat, _strategy), count in pairs.items())
    for record in artifact["runs"]:
        replay(record)
    if not pairs or not paired or len(artifact["runs"]) != artifact["plannedRuns"] or summarize(artifact["runs"]) != artifact["summary"]:
        raise ValueError("incomplete experiment or summary mismatch")
    print(f"Verified {len(artifact['runs'])} runs and {sum(len(r['steps']) for r in artifact['runs'])} committed actions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
