import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import httpx


def _pct(vals: list[float], p: float) -> float:
    s = sorted(vals)
    idx = max(0, min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    try:
        import torch

        print(
            f"torch={torch.__version__}, cuda_built={torch.version.cuda}, "
            f"cuda_available={torch.cuda.is_available()}"
        )
        if torch.cuda.is_available():
            print("gpu:", torch.cuda.get_device_name(0))
    except Exception as exc:
        print("torch check failed:", exc)

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    root_dir = Path(__file__).resolve().parents[1]

    with tempfile.TemporaryDirectory(prefix="aegisflow_probe_") as td:
        db = Path(td) / "probe.db"
        key = "probe_" + secrets.token_urlsafe(12)
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db.as_posix()}"
        env["DEMO_ADMIN_KEY"] = key
        env["AEGIS_ALLOW_EVAL_FLAGS"] = "true"
        env["USE_ML_INJECTION"] = "false"

        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(root_dir),
            env=env,
        )
        clients_to_close: list[httpx.Client] = []
        clients_lock = threading.Lock()
        try:
            ready = False
            for _ in range(150):
                try:
                    if httpx.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                        ready = True
                        break
                except Exception:
                    time.sleep(0.1)
            if not ready:
                raise RuntimeError(f"Probe server did not start on {base_url}")

            headers = {"X-API-Key": key}
            body = {
                "agent_id": "support-agent",
                "action_name": "get_order",
                "payload": {"order_id": "ORD-1"},
                "eval_skip_velocity": True,
            }

            with httpx.Client(base_url=base_url, headers=headers, timeout=30.0) as c:
                for _ in range(20):
                    c.post("/v1/actions/evaluate", json=body).raise_for_status()

            def req_new(_idx: int):
                t0 = time.perf_counter()
                r = httpx.post(
                    f"{base_url}/v1/actions/evaluate",
                    headers=headers,
                    json=body,
                    timeout=30.0,
                )
                cm = (time.perf_counter() - t0) * 1000.0
                r.raise_for_status()
                return cm, r.json()["latency_ms"], float(r.headers["X-Process-Time-Ms"])

            t_a = time.perf_counter()
            with ThreadPoolExecutor(max_workers=10) as ex:
                res_a = list(ex.map(req_new, range(100)))
            rps_a = 100.0 / (time.perf_counter() - t_a)
            print(
                f"A (10w new httpx.post, 100 req): rps={rps_a:.1f} | "
                f"client p50={_pct([x[0] for x in res_a], 50)} p95={_pct([x[0] for x in res_a], 95)} | "
                f"eval_ms p95={_pct([x[1] for x in res_a], 95)} | "
                f"full_srv p50={_pct([x[2] for x in res_a], 50)} p95={_pct([x[2] for x in res_a], 95)}"
            )

            tls = threading.local()

            def req_reuse(_idx: int):
                if not hasattr(tls, "c"):
                    tls.c = httpx.Client(base_url=base_url, headers=headers, timeout=30.0)
                    with clients_lock:
                        clients_to_close.append(tls.c)
                t0 = time.perf_counter()
                r = tls.c.post("/v1/actions/evaluate", json=body)
                cm = (time.perf_counter() - t0) * 1000.0
                r.raise_for_status()
                return cm, r.json()["latency_ms"], float(r.headers["X-Process-Time-Ms"])

            t_b = time.perf_counter()
            with ThreadPoolExecutor(max_workers=10) as ex:
                res_b = list(ex.map(req_reuse, range(100)))
            rps_b = 100.0 / (time.perf_counter() - t_b)
            print(
                f"B (10w reusable Client, 100 req): rps={rps_b:.1f} | "
                f"client p50={_pct([x[0] for x in res_b], 50)} p95={_pct([x[0] for x in res_b], 95)} | "
                f"eval_ms p95={_pct([x[1] for x in res_b], 95)} | "
                f"full_srv p50={_pct([x[2] for x in res_b], 50)} p95={_pct([x[2] for x in res_b], 95)}"
            )

            t_c = time.perf_counter()
            with ThreadPoolExecutor(max_workers=10) as ex:
                res_c = list(ex.map(req_reuse, range(300)))
            rps_c = 300.0 / (time.perf_counter() - t_c)
            print(
                f"C (10w reusable Client + WAL PRAGMAs, 300 req): rps={rps_c:.1f} | "
                f"client p50={_pct([x[0] for x in res_c], 50)} p95={_pct([x[0] for x in res_c], 95)} | "
                f"eval_ms p95={_pct([x[1] for x in res_c], 95)} | "
                f"full_srv p50={_pct([x[2] for x in res_c], 50)} p95={_pct([x[2] for x in res_c], 95)}"
            )
        finally:
            for c in clients_to_close:
                try:
                    c.close()
                except Exception:
                    pass
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            time.sleep(0.2)


if __name__ == "__main__":
    main()
