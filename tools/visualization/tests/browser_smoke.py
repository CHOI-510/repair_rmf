"""One local Chrome session. Requires Chrome and the Python websockets package."""
import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parents[1]


def start(port, args):
    command = [sys.executable, str(ROOT / "serve.py"), "--port", str(port), *args]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    url = process.stdout.readline().strip().split(" · ")[-1]
    if not url:
        process.wait(timeout=5)
        raise RuntimeError("dashboard startup failed")
    return process, url


def stop(process):
    if process.poll() is None:
        process.send_signal(2)
        process.wait(timeout=8)
    if process.stdout:
        process.stdout.close()


async def verify(url, chrome_ws, restart, screenshot, has_map, has_benchmark):
    async with connect(chrome_ws, max_size=10*1024*1024) as ws:
        number = 0

        async def call(method, params=None):
            nonlocal number
            number += 1
            await ws.send(json.dumps({"id": number, "method": method, "params": params or {}}))
            while True:
                result = json.loads(await asyncio.wait_for(ws.recv(), 5))
                if result.get("id") == number:
                    if "error" in result:
                        raise RuntimeError(result["error"])
                    return result["result"]

        async def condition(expression):
            for _ in range(56):
                result = await call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
                if result["result"].get("value") is True:
                    return
                await asyncio.sleep(.25)
            raise AssertionError(expression)

        await call("Emulation.setDeviceMetricsOverride",
                   {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        await call("Page.navigate", {"url": url})
        await condition("document.querySelector('#connection')?.dataset.health === 'up'")
        await condition("document.querySelector('#provenance').textContent.includes('FIXTURE')")
        await condition("document.querySelector('#map path') !== null")
        await condition("document.querySelector('#map polyline[stroke-dasharray]') !== null")
        await condition("document.querySelector('#map polyline[stroke=\"#66e3c5\"]') !== null")
        if has_map:
            await condition("document.querySelector('#map image') !== null")
            await condition("document.querySelector('#map polyline[stroke=\"#ff8488\"]') !== null")
            with urlopen(url + "/map.png", timeout=3) as response:
                assert response.read(8) == b"\x89PNG\r\n\x1a\n"
        else:
            await condition("document.querySelector('#traffic').textContent.includes('YIELDING')")
            await condition("document.querySelector('#robots').textContent.includes('WAITING') && document.querySelector('#robots').textContent.includes('STALE')")
            await condition("document.querySelector('#traffic').textContent.includes('LOCKED')")
            await condition("document.querySelector('#tasks').textContent.includes('perform_action')")
            await condition("document.querySelector('#tasks').textContent.includes('completed')")
        if has_benchmark:
            await condition("document.querySelector('#benchmark tbody tr') !== null")
        if screenshot:
            result = await call("Page.captureScreenshot", {"format": "png"})
            screenshot.write_bytes(base64.b64decode(result["data"]))
        restart("stop")
        await condition("document.querySelector('#connection').dataset.health === 'down'")
        restart("start")
        await condition("document.querySelector('#connection').dataset.health === 'up'")
        print("Chrome verified graphical layers, evidence labels and reconnect")


def main():
    args = sys.argv[1:]
    print("Launching local browser validation", flush=True)
    processes = []
    try:
        server, url = start(0, args)
        processes.append(server)
        port = int(url.rsplit(":", 1)[1])

        def restart(action):
            if action == "stop":
                stop(processes[-1])
            else:
                processes.append(start(port, args)[0])

        with tempfile.TemporaryDirectory(prefix="viz-chrome-") as folder:
            browser = subprocess.Popen([
                "google-chrome", "--headless", "--disable-gpu", "--no-first-run",
                "--disable-background-networking", "--remote-debugging-port=0",
                "--disable-default-apps", "--disable-component-update",
                f"--user-data-dir={folder}", "about:blank",
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                devtools = Path(folder) / "DevToolsActivePort"
                deadline = time.monotonic() + 8
                while not devtools.exists() and browser.poll() is None and time.monotonic() < deadline:
                    time.sleep(.1)
                if not devtools.exists():
                    raise RuntimeError("Chrome DevTools startup failed")
                debug_port = devtools.read_text().splitlines()[0]
                with urlopen(f"http://127.0.0.1:{debug_port}/json/list", timeout=3) as response:
                    page = next(item for item in json.load(response) if item["type"] == "page")
                destination = os.environ.get("VIZ_SCREENSHOT")
                asyncio.run(verify(url, page["webSocketDebuggerUrl"], restart,
                                   Path(destination) if destination else None,
                                   "--map" in args, "--benchmark" in args))
            finally:
                if browser.poll() is None:
                    browser.terminate()
                    browser.wait(timeout=8)
    finally:
        for process in processes:
            stop(process)


if __name__ == "__main__":
    main()
