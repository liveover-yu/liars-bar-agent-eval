"""Paired runs over a frozen case bank. All reported token counts come from usage."""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from .suite import build_prompt, parse_answer, validate_suite


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def plan_experiment(suite, *, repeats=3, variants=None, mode="mock", model="deepseek-chat",
                    seed=42, temperature=0.0, max_output_tokens=128, thinking=None):
    validate_suite(suite)
    if type(repeats) is not int or repeats < 1:
        raise ValueError("repeats 必须是正整数")
    all_ids = [v["id"] for v in suite["variants"]]
    groups = all_ids if variants is None else variants
    if (not isinstance(groups, (list, tuple)) or not groups or
            any(not isinstance(v, str) or v not in all_ids for v in groups) or len(set(groups)) != len(groups)):
        raise ValueError("variants 必须是至少一个不重复的题库版本 id")
    if mode not in ("mock", "llm") or not isinstance(model, str) or not model.strip():
        raise ValueError("需要有效的 mode 和 model")
    if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
        raise ValueError("seed 必须是 0–2147483647 的整数")
    if type(temperature) not in (int, float) or not math.isfinite(temperature) or not 0 <= temperature <= 2:
        raise ValueError("temperature 必须在 0–2 之间")
    if type(max_output_tokens) is not int or max_output_tokens < 1:
        raise ValueError("max_output_tokens 必须是正整数")
    if thinking not in (None, "enabled", "disabled"):
        raise ValueError("thinking 必须是 enabled、disabled 或留空")
    return {
        "schemaVersion": 1, "suiteId": suite["id"], "suiteHash": _digest(_json(suite)),
        "repeats": repeats, "variants": list(groups), "caseIds": [case["id"] for case in suite["cases"]],
        "baseline": groups[0], "planned": len(suite["cases"]) * repeats * len(groups),
        "mode": mode, "model": "mock-first-choice" if mode == "mock" else model,
        "seed": seed, "temperature": temperature, "maxOutputTokens": max_output_tokens, "thinking": thinking,
        "grading": suite.get("grading", "exact"),
        "promptProtocol": "context-eval/1", "samplingOrder": "rotating variant order per case and repeat",
    }


def _jobs(suite, plan):
    variants = {v["id"]: v for v in suite["variants"]}
    groups = plan["variants"]
    for repeat in range(plan["repeats"]):
        for i, case in enumerate(suite["cases"]):
            paired_seed = (plan["seed"] + repeat * len(suite["cases"]) + i) % 2**31
            offset = (repeat + i) % len(groups)
            for group in groups[offset:] + groups[:offset]:
                yield case, variants[group], repeat, paired_seed


def _count(value):
    return value if type(value) is int and value >= 0 else None


class _Provider:
    def __init__(self, plan, timeout):
        from llm_client import LLMClient
        if not os.environ.get("LIARS_API_KEY"):
            raise ValueError("真实运行需要 LIARS_API_KEY")
        self.client_type = LLMClient
        self.plan = plan
        self.timeout = timeout
        self.local = threading.local()
        self.clients = []
        self.lock = threading.Lock()

    def __call__(self, prompt, seed):
        if not hasattr(self.local, "client"):
            client = self.client_type(
                api_key=os.environ["LIARS_API_KEY"], base_url=os.environ.get("LIARS_API_BASE_URL"),
                temperature=self.plan["temperature"], max_retries=0, timeout=self.timeout,
                max_output_tokens=self.plan["maxOutputTokens"], thinking=self.plan["thinking"],
            )
            self.local.client = client
            with self.lock:
                self.clients.append(client)
        client = self.local.client
        client.seed = seed
        try:
            raw, _ = client.chat([{"role": "user", "content": prompt}], model=self.plan["model"])
        except Exception as exc:
            # Provider error messages can contain credential material. Record type/status only.
            metadata = dict(client.last_response)
            metadata["errorType"] = type(exc).__name__
            metadata["httpStatus"] = getattr(exc, "status_code", None)
            return None, metadata
        # Older LLMClient consumers use "model" as a display name, with the
        # request name as fallback. A benchmark must preserve a missing label.
        return raw, {**client.last_response, "model": client.last_response.get("returned_model")}

    def close(self):
        for client in self.clients:
            client.close()


def _evaluate(suite, plan, job, provider):
    case, variant, repeat, seed = job
    prompt = build_prompt(suite, case, variant)
    if plan["mode"] == "mock":
        # A transparent baseline independent of the answer key and of prompt wording.
        raw = json.dumps({"answer": suite["choices"][0]}, ensure_ascii=False)
        meta = {"model": "mock-first-choice", "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
    else:
        raw, meta = provider(prompt, seed)
    usage = meta.get("usage") or {}
    input_tokens = _count(usage.get("prompt_tokens"))
    output_tokens = _count(usage.get("completion_tokens"))
    total = _count(usage.get("total_tokens"))
    if total is None and input_tokens is not None and output_tokens is not None:
        total = input_tokens + output_tokens
    answer = parse_answer(raw, suite["choices"])
    status = "error" if meta.get("errorType") else ("invalid" if answer is None else "valid")
    accepted = case.get("accepted", [case["expected"]])
    return {
        "caseId": case["id"], "variantId": variant["id"], "repeat": repeat, "seed": seed,
        "mode": plan["mode"], "status": status, "correct": status == "valid" and answer in accepted,
        "expected": case["expected"], "accepted": accepted, "answer": answer, "prompt": prompt, "raw": raw,
        "promptHash": _digest(prompt), "contextSections": len(variant["materials"]),
        "promptTokens": input_tokens, "completionTokens": output_tokens, "totalTokens": total,
        "modelVersion": meta.get("model") if status != "error" else None,
        "requestId": meta.get("request_id"), "errorType": meta.get("errorType"),
        "httpStatus": meta.get("httpStatus"),
    }


def run_experiment(suite, out_dir, *, repeats=3, variants=None, mode="mock", model="deepseek-chat",
                   seed=42, temperature=0.0, max_output_tokens=128, thinking=None, max_calls=None, workers=1, timeout=45):
    """Create a new experiment. Never append to or overwrite a previous run."""
    suite = deepcopy(suite)
    plan = plan_experiment(suite, repeats=repeats, variants=variants, mode=mode, model=model,
                           seed=seed, temperature=temperature, max_output_tokens=max_output_tokens, thinking=thinking)
    if max_calls is not None and (type(max_calls) is not int or max_calls < 0):
        raise ValueError("max_calls 必须是非负整数")
    if mode == "llm" and (max_calls is None or plan["planned"] > max_calls):
        raise ValueError(f"真实运行计划 {plan['planned']} 次，请指定可覆盖全部样本的 max_calls")
    if type(workers) is not int or not 1 <= workers <= 32 or type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("workers 必须在 1–32 之间，timeout 必须为正数")
    provider = _Provider(plan, timeout) if mode == "llm" else None
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=False)
    manifest = dict(plan, state="running", startedAt=_now(), completed=0, maxCalls=max_calls,
                    workers=workers, timeoutSeconds=timeout, automaticRetries=0)
    _save(directory / "suite.json", suite)
    _save(directory / "manifest.json", manifest)
    try:
        jobs = iter(_jobs(suite, plan))
        halted = False
        errors = 0
        with (directory / "records.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                active = set()

                def schedule():
                    job = next(jobs, None)
                    if job is not None:
                        active.add(pool.submit(_evaluate, suite, plan, job, provider))

                for _ in range(min(workers, plan["planned"])):
                    schedule()
                while active:
                    done, active = wait(active, return_when=FIRST_COMPLETED)
                    for future in done:
                        row = future.result()
                        stream.write(_json(row) + "\n")
                        stream.flush()
                        manifest["completed"] += 1
                        errors += row["status"] != "valid"
                        if row["httpStatus"] in (400, 401, 402, 403, 404, 422):
                            halted = True
                            manifest["stopReason"] = f"provider HTTP {row['httpStatus']}"
                    if not halted:
                        for _ in done:
                            schedule()
        if halted:
            manifest["state"] = "stopped"
        elif errors:
            manifest["state"] = "completed_with_errors"
        else:
            manifest["state"] = "completed"
    except BaseException:
        manifest["state"] = "interrupted"
        raise
    finally:
        manifest["finishedAt"] = _now()
        _save(directory / "manifest.json", manifest)
        if provider is not None:
            provider.close()
    return manifest
