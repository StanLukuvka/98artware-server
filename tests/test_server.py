import json
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "api"))
import server

VIDEO = b"\x00\x00\x00 ftypmp42 not really a video"


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "JOBS", tmp_path)
    server.jobs.clear()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def post(base, fields):
    boundary = "xxBOUNDARYxx"
    body = b""
    for name, filename, content in fields:
        disposition = f'form-data; name="{name}"'
        if filename:
            disposition += f'; filename="{filename}"'
        body += f"--{boundary}\r\nContent-Disposition: {disposition}\r\n\r\n".encode()
        body += content + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    request = urllib.request.Request(
        base + "/render",
        body,
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(request) as reply:
            return reply.status, json.loads(reply.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def wait_for(base, job, status):
    for _ in range(500):
        reply = json.loads(get(f"{base}/jobs/{job}")[1])
        if reply["status"] == status:
            return reply
        time.sleep(0.01)
    raise AssertionError(f"job never became {status}")


def test_health(base):
    assert json.loads(get(base + "/health")[1]) == {"status": "ok"}


def test_render_then_status_then_video(base, monkeypatch):
    seen = {}

    def fake(folder, name):
        seen["name"] = name
        seen["source"] = (folder / "scene.py").read_bytes()
        (folder / "out.mp4").write_bytes(VIDEO)
        return True, ""

    monkeypatch.setattr(server, "run", fake)
    status, reply = post(
        base, [("scene", "typing.py", b"class A: pass"), ("name", None, b"A")]
    )
    assert status == 202 and reply["status"] == "running"
    done = wait_for(base, reply["job"], "done")
    assert done["job"] == reply["job"]
    assert seen == {"name": "A", "source": b"class A: pass"}
    assert get(f"{base}/jobs/{reply['job']}/video") == (200, VIDEO)


def test_failed_job_reports_the_error(base, monkeypatch):
    output = "start\nprepared image was built before x\nboom"
    monkeypatch.setattr(server, "run", lambda folder, name: (False, output))
    _, reply = post(base, [("scene", "s.py", b"x")])
    failed = wait_for(base, reply["job"], "failed")
    assert failed["error"] == "start\nboom"
    assert get(f"{base}/jobs/{reply['job']}/video")[0] == 409


def test_an_internal_exception_fails_the_job(base, monkeypatch):
    def fake(folder, name):
        raise RuntimeError("oops")

    monkeypatch.setattr(server, "run", fake)
    _, reply = post(base, [("scene", "s.py", b"x")])
    assert wait_for(base, reply["job"], "failed")["error"] == "internal error: oops"


def test_video_is_409_until_done(base, monkeypatch):
    release = threading.Event()

    def fake(folder, name):
        release.wait(10)
        (folder / "out.mp4").write_bytes(VIDEO)
        return True, ""

    monkeypatch.setattr(server, "run", fake)
    _, reply = post(base, [("scene", "s.py", b"x")])
    status, body = get(f"{base}/jobs/{reply['job']}/video")
    assert status == 409 and "error" in json.loads(body)
    release.set()
    wait_for(base, reply["job"], "done")
    assert get(f"{base}/jobs/{reply['job']}/video")[0] == 200


def test_not_found(base):
    assert get(base + "/jobs/nope")[0] == 404
    assert get(base + "/jobs/nope/video")[0] == 404
    assert get(base + "/elsewhere")[0] == 404


def test_bad_requests(base):
    assert post(base, [("name", None, b"A")])[0] == 400
    status, reply = post(base, [("scene", "s.py", b"x"), ("name", None, b"not a name")])
    assert status == 400 and "name" in reply["error"]
    assert not list(server.JOBS.iterdir())
