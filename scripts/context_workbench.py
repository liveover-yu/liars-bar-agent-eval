"""Local, single-process HTTP runner for the context evaluation workbench."""
import argparse
import json
import os
import sys
import threading
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from context_eval import plan_experiment, run_experiment, validate_suite
from context_eval.report import write_report

MAX_CALLS = 1536
LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def create_app(runs_dir, dist, *, live=False, model="deepseek-flash", workers=4, thinking=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=2 * 1024 * 1024,
                      TRUSTED_HOSTS=[*LOCAL_NAMES, "context-workbench"])
    runs_dir = Path(runs_dir)
    dist = Path(dist)
    slot = threading.Lock()
    active = set()

    def status_file(folder, data):
        temp = folder / "status.tmp"
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, folder / "status.json")

    @app.before_request
    def check_browser_origin():
        origin = request.headers.get("Origin")
        if request.path.startswith("/context-api/") and (
            request.headers.get("Sec-Fetch-Site") == "cross-site"
            or (origin and urlsplit(origin).hostname not in LOCAL_NAMES)
        ):
            abort(403, "工作台只接受本机页面请求")

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(409)
    @app.errorhandler(413)
    @app.errorhandler(415)
    @app.errorhandler(429)
    def error(exc):
        return jsonify(error=str(exc.description)), exc.code

    @app.get("/context-api/options")
    def options():
        return jsonify(llm=live, model=model, maxCalls=MAX_CALLS)

    @app.post("/context-api/runs")
    def submit():
        body = request.get_json()
        if not isinstance(body, dict) or not isinstance(body.get("suite"), dict):
            abort(400, "请提供完整题库")
        repeats = body.get("repeats", 3)
        mode = body.get("mode", "mock")
        variants = body.get("variants")
        if type(repeats) is not int or not 1 <= repeats <= 20:
            abort(400, "每种配置可重复 1 到 20 次")
        if mode not in ("mock", "llm") or (mode == "llm" and not live):
            abort(400, "当前服务未启用所选运行模式")
        if not isinstance(variants, list) or not variants or any(not isinstance(v, str) for v in variants):
            abort(400, "请选择资料版本")
        config = dict(mode=mode, model=model, variants=variants, repeats=repeats,
                      temperature=0.3, max_output_tokens=128, thinking=thinking if mode == "llm" else None)
        try:
            suite = validate_suite(body["suite"])
            plan = plan_experiment(suite, **config)
        except (TypeError, ValueError, KeyError) as exc:
            abort(400, str(exc))
        planned = plan["planned"]
        if planned > MAX_CALLS:
            abort(400, f"每次最多运行 {MAX_CALLS} 个样本")
        if not slot.acquire(blocking=False):
            abort(429, "已有实验运行中，请等它完成")
        run_id = uuid.uuid4()
        folder = runs_dir / str(run_id)
        output = folder / "experiment"
        starting = dict(state="running", id=str(run_id), completed=0, planned=planned)

        def execute():
            try:
                manifest = run_experiment(suite, output, max_calls=planned, workers=workers, **config)
                write_report(output)
                status_file(folder, dict(starting, state="done", completed=manifest["completed"],
                                         executionState=manifest["state"]))
            except Exception as exc:
                app.logger.error("Run %s stopped: %s", run_id, type(exc).__name__)
                status_file(folder, dict(starting, state="error", error="实验未完成，已写入的逐题记录保存在本机"))
            finally:
                active.discard(run_id)
                slot.release()
        try:
            folder.mkdir(parents=True)
            status_file(folder, starting)
            active.add(run_id)
            threading.Thread(target=execute, daemon=True, name="context-run").start()
        except Exception:
            active.discard(run_id)
            slot.release()
            raise
        return jsonify(starting), 202

    def state(run_id):
        folder = runs_dir / str(run_id)
        if not (folder / "status.json").is_file():
            abort(404, "找不到实验")
        data = read_json(folder / "status.json")
        if data["state"] != "done":
            records = folder / "experiment/records.jsonl"
            if records.is_file():
                with records.open("rb") as stream:
                    data["completed"] = sum(line.endswith(b"\n") for line in stream)
            if data["state"] == "running" and run_id not in active:
                data.update(state="error", error="服务已重启，请从本机实验目录查看已保存的记录")
        return data

    @app.get("/context-api/runs/<uuid:run_id>")
    def progress(run_id):
        return jsonify(state(run_id))

    @app.get("/context-api/runs/<uuid:run_id>/results")
    def results(run_id):
        if state(run_id)["state"] != "done":
            abort(409, "实验尚未完成")
        output = runs_dir / str(run_id) / "experiment"
        with (output / "records.jsonl").open(encoding="utf-8") as stream:
            records = [json.loads(line) for line in stream if line.strip()]
        return jsonify(report=read_json(output / "report.json"), manifest=read_json(output / "manifest.json"),
                       suite=read_json(output / "suite.json"), records=records)

    @app.get("/")
    def home():
        if not (dist / "index.html").is_file():
            return "请先在 frontend 目录执行 npm ci 和 npm run build，或使用 Vite 开发服务。", 503
        markup = (dist / "index.html").read_text(encoding="utf-8")
        return Response(markup.replace("</head>", '<meta name="context-standalone" content="1"></head>', 1),
                        mimetype="text/html")

    @app.get("/<path:asset>")
    def static_asset(asset):
        return send_from_directory(dist, asset)

    return app


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", choices=["127.0.0.1", "localhost", "0.0.0.0"], default="127.0.0.1")
    cli.add_argument("--port", type=int, default=8091)
    cli.add_argument("--runs-dir", type=Path, default=ROOT / ".local/context-workbench")
    cli.add_argument("--enable-llm", action="store_true")
    cli.add_argument("--model", default=os.environ.get("CONTEXT_EVAL_MODEL", "deepseek-flash"))
    cli.add_argument("--thinking", choices=["disabled", "enabled"], default=os.environ.get("CONTEXT_EVAL_THINKING") or None)
    args = cli.parse_args()
    live = args.enable_llm or os.environ.get("CONTEXT_EVAL_ENABLE_LLM") == "1"
    if live and not os.environ.get("LIARS_API_KEY"):
        cli.error("启用真实调用需要配置 LIARS_API_KEY")
    create_app(args.runs_dir, ROOT / "frontend/dist", live=live, model=args.model, thinking=args.thinking).run(
        host=args.host, port=args.port, threaded=True)
