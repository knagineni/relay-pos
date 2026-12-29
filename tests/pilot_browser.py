"""Run a staff-authenticated checkout against a disposable, isolated enterprise demo."""

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


def main():
    with tempfile.TemporaryDirectory() as directory:
        env = {**os.environ, "RELAY_TEST_DIRECTORY": directory}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        env["RELAY_TEST_URL"] = url
        options = ["--split"] if os.getenv("RELAY_TEST_SPLIT") == "1" else []
        server = subprocess.Popen(
            [sys.executable, "-m", "tests.pilot_browser", "start", "--port", url.split(":")[-1], *options],
            env=env,
        )
        try:
            with httpx.Client(trust_env=False) as client:
                for _ in range(600):
                    if server.poll() is not None:
                        raise RuntimeError("Pilot exited")
                    try:
                        if client.get(url + "/api/info").status_code == 401:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    raise TimeoutError("Staff login unavailable")
            env["RELAY_TEST_CODE"] = subprocess.check_output(
                [sys.executable, "-m", "tests.pilot_browser", "code", "AC-1001"], env=env, text=True
            ).splitlines()[0]
            subprocess.run(["node", "tests/pilot_browser.cjs"], env=env, check=True)
        finally:
            if server.poll() is None:
                server.send_signal(signal.SIGINT)
            server.wait(timeout=30)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        from relay import demo

        demo.HOME = Path(os.environ["RELAY_TEST_DIRECTORY"]) / "pilot"
        demo.main()
    else:
        main()
