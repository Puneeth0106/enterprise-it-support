"""Probe a real HTTP listener without provider calls or a test-only app mode."""
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def probe(base_url):
    deadline = time.monotonic() + 45
    while True:
        try:
            with urlopen(base_url + "/api/health", timeout=2) as response:
                assert response.status == 200
                assert json.load(response)["status"] == "ok"
            break
        except (OSError, URLError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)

    for path, expected in [("/", b"<html"), ("/static/css/style.css", b"{")]:
        with urlopen(base_url + path, timeout=5) as response:
            assert response.status == 200
            assert expected in response.read().lower()

    # Authentication must fail before parsing or provider access.
    boundary = "offline-probe"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"probe.txt\"\r\nContent-Type: text/plain\r\n\r\n"
            f"offline probe\r\n--{boundary}--\r\n").encode()
    request = Request(base_url + "/api/ingest", data=body, method="POST",
                      headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        urlopen(request, timeout=5).close()
    except HTTPError as exc:
        assert exc.code == 401, exc.code
        assert json.load(exc)["detail"] == "Invalid admin key"
    else:
        raise AssertionError("Unconfigured ingestion unexpectedly accepted a request")
    print("Real HTTP health, UI, CSS and disabled-ingestion probes passed")


if __name__ == "__main__":
    probe(sys.argv[1])
