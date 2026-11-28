"""冻结输入、逐次采集和离线验账。一次请求对应一行，每个格子最多调用一次。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from .allocation import RULE_VERSION
from .environment import load_stories, messages_for, observation, parse_action, run_acceptance, score

ROOT = Path(__file__).resolve().parents[1]
REPEATS = 5
PATHS = ("direct", "lookup")
BATCH_SIZE = 20
CALLS = BATCH_SIZE * len(PATHS) * REPEATS
FROZEN = (
    "docs/queryquota-protocol.md", "queryquota/allocation.py", "queryquota/environment.py",
    "queryquota/experiment.py", "queryquota/report.py", "llm_client.py", "queryquota/data/acceptance.json",
    "queryquota/data/development.json", "queryquota/data/holdout.json",
)


def fingerprints():
    # Git may check out CRLF on Windows. Archive the canonical UTF-8/LF form.
    return {name: hashlib.sha256((ROOT / name).read_text(encoding="utf-8").encode()).hexdigest()
            for name in FROZEN}


def json_hash(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def write_json(file, value):
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def record_digest(folder):
    return hashlib.sha256((folder / "records.jsonl").read_text(encoding="utf-8").encode()).hexdigest()


def check_environment():
    checks = run_acceptance()
    splits = {s: load_stories(s) for s in ("acceptance", "development", "holdout")}
    stories = [s for part in splits.values() for s in part]
    for key in ("id", "family_id"):
        if len({s[key] for s in stories}) != len(stories):
            raise ValueError(f"分区之间有重复 {key}")
    if len(splits["holdout"]) != BATCH_SIZE:
        raise ValueError("第一场留出批次必须是 20 个独立故事")
    # Fixed actions let the permutation test isolate the harness from provider sampling.
    before = json_hash(stories)
    def replay(sequence):
        return {(s["id"], p): (messages_for(s, p), score(s, p, {"action": "defer"}))
                for s in sequence for p in PATHS}
    if replay(stories) != replay(reversed(stories)) or json_hash(stories) != before:
        raise ValueError("反序重放发现状态干扰")
    for s in stories:
        direct, lookup = (observation(s, p) for p in PATHS)
        if set(direct) != {"message", "orders"} or lookup != {**direct, "history": s["history"]}:
            raise ValueError("两条路径的公开字段不符合协议")
    if not checks["passed"]:
        raise ValueError("评分器验收失败")
    return {**checks, "splitCounts": {k: len(v) for k, v in splits.items()},
            "bothPathsOrderInvariant": True}


def plan(stories):
    for repeat in range(1, REPEATS + 1):
        for idx, story in enumerate(stories):
            seed = 1000 * repeat + idx
            for path in (PATHS if (idx + repeat) % 2 else PATHS[::-1]):
                yield story, path, repeat, seed


def mock_answer(story, path):
    # Smoke-test backend receives exactly the same public view as the LLM.
    view = observation(story, path)
    for field in ("message", "history"):
        matches = [o for o in view["orders"] if o["item"] in view.get(field, "")]
        if len(matches) == 1 and matches[0]["eligible"]:
            return json.dumps({"action": "return", "order_id": matches[0]["id"]})
    return '{"action":"defer"}'


def record(story, path, repeat, seed, backend, model):
    messages = messages_for(story, path)
    row = {"storyId": story["id"], "path": path, "repeat": repeat, "seed": seed,
           "messages": messages, "promptHash": json_hash(messages), "modelVersion": None,
           "promptTokens": None, "completionTokens": None, "totalTokens": None, "latencyMs": None}
    start = time.monotonic()
    try:
        if backend == "mock":
            raw = mock_answer(story, path)
            row["modelVersion"] = "offline-fixture"
        else:
            from llm_client import LLMClient
            with LLMClient(seed=seed, temperature=0.3, max_output_tokens=128, thinking="disabled",
                           max_retries=0, timeout=60) as client:
                raw, _ = client.chat(messages, model=model)
                usage = client.last_response["usage"]
                row.update(modelVersion=client.last_response["returned_model"],
                           promptTokens=usage.get("prompt_tokens"), completionTokens=usage.get("completion_tokens"),
                           totalTokens=usage.get("total_tokens"))
    except Exception as exc:
        row.update(status="error", errorType=type(exc).__name__, raw=None, action=None, score=None)
    else:
        action = parse_action(raw)
        result = score(story, path, action)
        row.update(raw=raw, action=action, score=result,
                   status="invalid" if result["outcome"] == "invalid_action" else "valid")
    row["latencyMs"] = round((time.monotonic() - start) * 1000, 2)
    return row


def revision():
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return result.stdout.strip() or None


def collect(folder, backend="mock", model="deepseek-flash", max_calls=CALLS, workers=6):
    folder = Path(folder)
    if backend not in {"llm", "mock"} or max_calls < CALLS or not 1 <= workers <= 32:
        raise ValueError("第一场需要 200 个执行格和 1–32 个并发线程")
    if backend == "llm" and not os.environ.get("LIARS_API_KEY"):
        raise ValueError("真实采集需要环境变量 LIARS_API_KEY")
    checks = check_environment()
    stories, development = load_stories("holdout"), load_stories("development")
    manifest = {"schemaVersion": 1, "protocol": "queryquota-v1", "studyType": "single-batch-exploratory",
                "recordedAt": datetime.now(timezone.utc).isoformat(), "backend": backend,
                "model": model if backend == "llm" else "offline-fixture", "temperature": 0.3,
                "maxOutputTokens": 128, "thinking": "disabled", "maxRetries": 0,
                "batchSize": BATCH_SIZE, "quota": 6, "repeats": REPEATS, "planned": CALLS,
                "ruleVersion": RULE_VERSION, "gitRevision": revision(), "sourceHashes": fingerprints(),
                "storiesHash": json_hash(stories), "developmentHash": json_hash(development)}
    folder.mkdir(parents=True, exist_ok=False)
    for name, value in (("manifest", manifest), ("acceptance", checks), ("stories", stories),
                        ("development", development)):
        write_json(folder / f"{name}.json", value)
    errors = 0
    with (folder / "records.jsonl").open("x", encoding="utf-8") as stream, ThreadPoolExecutor(workers) as pool:
        futures = [pool.submit(record, *job, backend, model) for job in plan(stories)]
        for index, future in enumerate(as_completed(futures), 1):
            row = future.result()
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            errors += int(row["status"] == "error")
            if index % 40 == 0:
                print(f"{index}/{CALLS} 格已记录，调用错误 {errors}", flush=True)
    write_json(folder / "receipt.json", {"records": CALLS, "errors": errors,
                                         "recordsSha256": record_digest(folder)})
    if errors:
        raise ValueError(f"归档保留 {errors} 个调用错误，无法枚举完整结果表")
    return folder


def verify(folder):
    folder = Path(folder)
    manifest = read_json(folder / "manifest.json")
    if manifest["sourceHashes"] != fingerprints():
        raise ValueError("源码或冻结协议与归档不一致，请检出归档对应的版本")
    if (manifest["protocol"], manifest["ruleVersion"], manifest["quota"], manifest["batchSize"],
        manifest["repeats"], manifest["planned"]) != ("queryquota-v1", RULE_VERSION, 6, 20, 5, CALLS):
        raise ValueError("实验参数与冻结协议不一致")
    if read_json(folder / "acceptance.json") != check_environment():
        raise ValueError("评分器验收记录不一致")
    stories = read_json(folder / "stories.json")
    development = read_json(folder / "development.json")
    if (stories != load_stories("holdout") or json_hash(stories) != manifest["storiesHash"]
            or development != load_stories("development") or json_hash(development) != manifest["developmentHash"]):
        raise ValueError("样本分区与冻结版本不一致")
    pending = {(s["id"], p, r): (s, seed) for s, p, r, seed in plan(stories)}
    with (folder / "records.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["storyId"], row["path"], row["repeat"]
            if key not in pending or row["status"] not in {"valid", "invalid"}:
                raise ValueError(f"重复、未知或失败的执行格 {key}")
            story, seed = pending.pop(key)
            path = row["path"]
            messages = messages_for(story, path)
            action = parse_action(row["raw"])
            result = score(story, path, action)
            status = "invalid" if result["outcome"] == "invalid_action" else "valid"
            if (row["seed"] != seed or row["messages"] != messages or row["promptHash"] != json_hash(messages)
                    or row["action"] != action or row["score"] != result or row["status"] != status):
                raise ValueError(f"原始输入、动作或判分无法复算 {key}")
    if pending:
        raise ValueError(f"归档缺少 {len(pending)} 个执行格")
    if read_json(folder / "receipt.json") != {"records": CALLS, "errors": 0,
                                              "recordsSha256": record_digest(folder)}:
        raise ValueError("原始记录与采集完成时的 SHA-256 不一致")
    return {"verified": CALLS, "backend": manifest["backend"], "gitRevision": manifest["gitRevision"]}
