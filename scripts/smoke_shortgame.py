"""Crash-point worker and assertions for the short-game leg of smoke_platform."""

import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval_worker.control import ControlClient
from eval_worker.runner import Worker


class PausedBeforeSecondCommit(ControlClient):
    def __init__(self, server, key, marker):
        super().__init__(server, key)
        self.marker = marker

    def request(self, method, path, body=None, **kwargs):
        if path.endswith("/step") and body["step"] == 2:
            # The real worker has reserved and evaluated step 2. Give the parent
            # its unsent write to try after takeover, then wait for process kill.
            temp = self.marker.with_suffix(".tmp")
            temp.write_text(json.dumps({"path": path, "body": body}), encoding="utf-8")
            temp.replace(self.marker)
            threading.Event().wait()
        return super().request(method, path, body, **kwargs)


def check_takeover(request, run_worker, server, environment, directory):
    config = {"suiteVersion": "shortgame-v1", "mode": "mock", "strategy": "history",
              "seed": 42, "seat": "P1", "stepLimit": 3, "maxAttempts": 2, "maxCalls": 4}
    def create():
        return request("POST", "/api/runs", config, str(uuid.uuid4()), 201)["runId"]

    def finish_pending():
        worker = run_worker()
        assert worker.returncode == 0, (worker.stdout, worker.stderr)

    reference = create()
    finish_pending()
    expected = request("GET", f"/api/runs/{reference}/steps")
    assert len(expected) == 3 and expected[-1]["terminal"]

    run_id = create()
    marker = Path(directory) / "paused-step.json"
    child = subprocess.Popen([sys.executable, __file__, server, str(marker)], cwd=ROOT, env=environment)
    try:
        deadline = time.monotonic() + 30
        while not marker.exists():
            if child.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError("worker did not reach the second commit")
            time.sleep(0.05)
        delayed = json.loads(marker.read_text(encoding="utf-8"))
        path = f"/api/runs/{run_id}"
        before = request("GET", path + "/steps")
        assert [row["step"] for row in before] == [1]
        assert request("GET", path + "/report")["unfinishedAttempts"] == 1
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
    # The isolated smoke server has a five-second lease.
    time.sleep(5.2)
    finish_pending()
    late = request("POST", delayed["path"], delayed["body"], expected=409)
    assert late["code"] == "LEASE_LOST", late
    actual = request("GET", path + "/steps")
    for field in ("step", "action", "events", "stateHash", "terminal", "reason"):
        assert [row[field] for row in expected] == [row[field] for row in actual], field
    report = request("GET", path + "/report")
    assert (report["status"], report["callCount"], report["unfinishedAttempts"]) == ("SUCCEEDED", 4, 1), report
    print("PASS: killed worker after step 2 evaluation; 3 identical committed actions, 4 reservations, "
          "1 unknown attempt, stale write rejected")


if __name__ == "__main__":
    import os
    client = PausedBeforeSecondCommit(sys.argv[1], os.environ["LIARS_CONTROL_API_KEY"], Path(sys.argv[2]))
    Worker(client, "shortgame-crash-worker").run_once()
