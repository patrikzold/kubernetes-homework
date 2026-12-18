import math
import os
import signal
import socket
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Flask, jsonify, request

VERSION = "1.0"
MESSAGE = "Hello from Python!"
MAX_SECONDS = 15.0

app = Flask(__name__)


# ---------- server mode ----------

@app.get("/api/message")
def message():
    return jsonify(message=MESSAGE, application="Kubernetes homework")


@app.get("/api/info")
def info():
    return jsonify(hostname=socket.gethostname(), version=VERSION)


@app.get("/api/compute")
def compute():
    try:
        seconds = float(request.args.get("seconds", "5"))
    except ValueError:
        return jsonify(error="seconds must be a number"), 400
    if not math.isfinite(seconds) or seconds < 0:
        return jsonify(error="seconds must be a non-negative number"), 400

    start = time.monotonic()
    result = largest_prime(min(seconds, MAX_SECONDS))
    return jsonify(
        hostname=socket.gethostname(),
        execution_time=round(time.monotonic() - start, 2),
        calculation="prime numbers",
        result=result,
    )


@app.get("/health")
def health():
    return jsonify(status="ok")


def largest_prime(seconds):
    """Search for primes until the time is up, return the last one found."""
    deadline = time.monotonic() + seconds
    last, n = 2, 3
    while time.monotonic() < deadline:
        if all(n % d for d in range(3, math.isqrt(n) + 1, 2)):
            last = n
        n += 2
    return last


# ---------- load-generator mode ----------

def send_request(url, duration):
    try:
        r = requests.get(url, params={"seconds": duration}, timeout=duration + 30)
        r.raise_for_status()
        data = r.json()
        print(f"OK host={data['hostname']} time={data['execution_time']}s", flush=True)
    except (requests.RequestException, ValueError, KeyError) as e:
        print(f"ERROR {type(e).__name__}: {e}", flush=True)


def run_load_generator():
    url = os.environ["BACKEND_URL"].rstrip("/") + "/api/compute"
    interval = float(os.environ["REQUEST_INTERVAL"])
    duration = float(os.environ["COMPUTE_DURATION"])
    concurrent = int(os.environ["CONCURRENT_REQUESTS"])
    print(f"Load generator: url={url} interval={interval}s "
          f"duration={duration}s concurrent={concurrent}", flush=True)

    with ThreadPoolExecutor(max_workers=concurrent) as pool:
        while True:
            list(pool.map(lambda _: send_request(url, duration), range(concurrent)))
            time.sleep(interval)


if __name__ == "__main__":
    # As PID 1 in a container, Python ignores SIGTERM unless it is handled
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))

    mode = os.environ.get("APP_MODE", "server")
    if mode == "server":
        app.run(host="0.0.0.0", port=5000, threaded=True)
    elif mode == "load-generator":
        run_load_generator()
    else:
        raise SystemExit(f"Unknown APP_MODE: {mode}")
