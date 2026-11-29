"""两批扩样：采集与揭分分开。可用 python -m queryquota.expansion --help 查看入口。"""

import argparse
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .environment import messages_for, parse_action, score
from .experiment import ROOT, fingerprints, json_hash, plan, read_json, record, write_json
from .expansion_inputs import check_inputs, load_inputs
from .expansion_report import write_report

BATCHES = ("batch-a", "batch-b")
CALLS = 400
FROZEN = (
    "docs/queryquota-study.md", "docs/queryquota-two-batch-registration.md",
    "docs/queryquota-expansion-authoring.md", "queryquota/expansion.py",
    "queryquota/expansion_inputs.py", "queryquota/expansion_report.py",
    *(f"queryquota/data/expansion/{name}.json" for name in ("pilot", *BATCHES)),
)
SETTINGS = {"protocol": "queryquota-expansion-v1", "batches": list(BATCHES), "quota": 6,
            "batchSize": 20, "repeats": 5, "backend": "llm", "model": "deepseek-flash",
            "temperature": 0.3, "maxOutputTokens": 128, "thinking": "disabled",
            "maxRetries": 0, "plannedCalls": CALLS}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8").strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_hashes():
    return {**fingerprints(),
            **{p: hashlib.sha256((ROOT / p).read_text(encoding="utf-8").encode()).hexdigest()
               for p in FROZEN}}


def formal_batches():
    inputs = load_inputs()
    return {key: inputs[key] for key in BATCHES}


def git_path(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def assert_committed(paths):
    # Reject untracked as well as staged/unstaged changes to the evidence being frozen.
    if git("status", "--porcelain", "--", *paths):
        raise ValueError("请先提交冻结文件或工程决定，再运行此阶段")
    for path in paths:
        git("cat-file", "-e", f"HEAD:{path}")


def collect(folder, sealed, workers):
    if not os.environ.get("LIARS_API_KEY") or not 1 <= workers <= 32:
        raise ValueError("真实采集需要 LIARS_API_KEY 和 1–32 个线程")
    if folder.resolve().is_relative_to(sealed.resolve()) or sealed.resolve().is_relative_to(folder.resolve()):
        raise ValueError("公开清单与本地封存区须使用两个分离目录")
    if folder.exists() or sealed.exists():
        raise FileExistsError("运行目录已存在，请核对工程清单或封存文件；同一批次不得重复采集")
    hashes = source_hashes()
    assert_committed(list(hashes))
    checks = check_inputs()
    if not checks["passed"]:
        raise ValueError("题库验收未通过")
    batches = formal_batches()
    head = git("rev-parse", "HEAD")
    folder.mkdir(parents=True, exist_ok=False)
    sealed.mkdir(parents=True, exist_ok=False)
    write_json(folder / "manifest.json", {
        **SETTINGS, "freezeCommit": head, "startedAt": utc_now(), "sourceHashes": hashes,
        "storyHashes": {b: json_hash(items) for b, items in batches.items()}, "preflight": checks,
    })
    receipts = {}
    started = time.monotonic()
    for batch, stories in batches.items():
        destination = sealed / f"{batch}.zip"
        count = errors = 0
        logical = hashlib.sha256()
        # Keep a flushed local journal while calls are in flight. A crash preserves
        # received responses; the existing directories prevent accidental recollection.
        journal = sealed / f"{batch}.partial.jsonl"
        with journal.open("xb") as stream, ThreadPoolExecutor(workers) as pool:
            futures = [pool.submit(record, *job, "llm", SETTINGS["model"]) for job in plan(stories)]
            for future in as_completed(futures):
                row = future.result()
                data = (json.dumps(row, ensure_ascii=False) + "\n").encode()
                stream.write(data)
                stream.flush()
                logical.update(data)
                count += 1
                errors += row["status"] == "error"
                if count % 40 == 0:
                    print(f"{batch}: {count}/200 格，接口错误 {errors}", flush=True)
        with ZipFile(destination, "x", compression=ZIP_DEFLATED) as archive:
            archive.write(journal, "records.jsonl")
        journal.unlink()
        receipts[batch] = {"received": count, "errors": errors, "recordsSha256": logical.hexdigest(),
                           "zipSha256": digest(destination)}
        write_json(folder / "engineering.json", {"batches": receipts, "recordedAt": utc_now(),
                   "collectionSeconds": round(time.monotonic() - started, 3)})
    return {"received": sum(x["received"] for x in receipts.values()),
            "errors": sum(x["errors"] for x in receipts.values()), "sealed": True}


def validate_run(folder):
    manifest = read_json(folder / "manifest.json")
    if any(manifest.get(k) != v for k, v in SETTINGS.items()) or source_hashes() != manifest["sourceHashes"]:
        raise ValueError("采集参数或代码、数据指纹与冻结版本不符")
    if manifest["preflight"] != check_inputs():
        raise ValueError("冻结输入验收无法复现")
    batches = formal_batches()
    if {b: json_hash(s) for b, s in batches.items()} != manifest["storyHashes"]:
        raise ValueError("批次故事与冻结输入不符")
    receipts = read_json(folder / "engineering.json")["batches"]
    if set(receipts) != set(BATCHES):
        raise ValueError("工程清单缺少批次")
    return batches, receipts


def decide(folder):
    # The decision consumes only frozen inputs, engineering counts and already
    # committed hashes. Raw paths and their outcomes are not opened here.
    _, receipts = validate_run(folder)
    assert_committed([git_path(folder / name) for name in ("manifest.json", "engineering.json")])
    decision = folder / "decision.json"
    complete = all(r["received"] == 200 and r["errors"] == 0 for r in receipts.values())
    payload = {"outcome": "stop-at-two", "complete": complete, "recordedAt": utc_now(),
               "engineeringCommit": git("rev-parse", "HEAD"),
               "engineeringHash": json_hash(read_json(folder / "engineering.json")),
               "explanation": "本轮预留 400 次调用、两批合成故事，额外三批预算为零。"}
    with decision.open("x", encoding="utf-8") as out:
        json.dump(payload, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return payload


def check_decision(folder):
    decision = read_json(folder / "decision.json")
    if decision["outcome"] != "stop-at-two" or not decision["complete"]:
        raise ValueError("本轮缺格或尚未决定结束扩样，不能生成两批成绩")
    if decision["engineeringHash"] != json_hash(read_json(folder / "engineering.json")):
        raise ValueError("扩样决定与当前工程清单不一致")


def decode_records(data, stories, receipt):
    # Normalize checkout line endings so Git clones on Windows verify as well.
    data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != receipt["recordsSha256"]:
        raise ValueError("原始响应与揭分前提交的指纹不同")
    if receipt["received"] != 200 or receipt["errors"] != 0:
        raise ValueError("当批未完成")
    pending = {(s["id"], p, r): (s, seed) for s, p, r, seed in plan(stories)}
    rows = []
    for line in data.splitlines():
        row = json.loads(line)
        key = row["storyId"], row["path"], row["repeat"]
        if key not in pending or type(key[2]) is not int or not isinstance(row["raw"], str):
            raise ValueError(f"未知、重复或缺失响应的执行格 {key}")
        story, seed = pending.pop(key)
        msgs = messages_for(story, row["path"])
        action = parse_action(row["raw"])
        result = score(story, row["path"], action)
        expected = {"seed": seed, "messages": msgs, "promptHash": json_hash(msgs), "action": action,
                    "score": result, "status": "invalid" if result["outcome"] == "invalid_action" else "valid"}
        if any(row.get(k) != v for k, v in expected.items()):
            raise ValueError(f"原始回答、输入或判分无法复核 {key}")
        rows.append(row)
    if pending:
        raise ValueError("缺少执行格")
    return rows


def publish(folder, sealed=None):
    batches, receipts = validate_run(folder)
    check_decision(folder)
    if sealed is not None:
        assert_committed([git_path(folder / name) for name in ("manifest.json", "engineering.json", "decision.json")])
    rows = {}
    # Validate both batches before making any primary result visible.
    with TemporaryDirectory(dir=folder) as tmp:
        staging = Path(tmp)
        for b in BATCHES:
            if sealed is None:
                data = (folder / b / "records.jsonl").read_bytes()
            else:
                archive = sealed / f"{b}.zip"
                if digest(archive) != receipts[b]["zipSha256"]:
                    raise ValueError("封存压缩包指纹不一致")
                with ZipFile(archive) as z:
                    data = z.read("records.jsonl")
            rows[b] = decode_records(data, batches[b], receipts[b])
            raw_dir = staging / b
            raw_dir.mkdir()
            (raw_dir / "records.jsonl").write_bytes(data.replace(b"\r\n", b"\n"))
        write_report(staging, batches, rows)
        for file in staging.rglob("*"):
            if file.is_file():
                dest = folder / file.relative_to(staging)
                dest.parent.mkdir(exist_ok=True, parents=True)
                if sealed is None and dest.name == "records.jsonl":
                    continue
                file.replace(dest)
    return {"verified": sum(map(len, rows.values())), "report": str(folder / "report.md")}


def main():
    parser = argparse.ArgumentParser(description="QueryQuota 双批封存与离线揭分")
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("check")
    for name in ("collect", "decide", "reveal", "report"):
        command = actions.add_parser(name)
        command.add_argument("folder", type=Path)
        if name in {"collect", "reveal"}:
            command.add_argument("--sealed", required=True, type=Path)
        if name == "collect":
            command.add_argument("--workers", default=6, type=int)
    args = parser.parse_args()
    if args.command == "check":
        output = check_inputs()
    elif args.command == "collect":
        output = collect(args.folder, args.sealed, args.workers)
    elif args.command == "decide":
        output = decide(args.folder)
    else:
        output = publish(args.folder, getattr(args, "sealed", None))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
