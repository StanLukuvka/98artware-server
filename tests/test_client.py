"""The client against a stub server on 127.0.0.1: no VM and no network needed."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "client"))
import art98_remote as remote

JOB = "abc"
VIDEO = b"\x00\x00\x00 ftypmp42 not really a video"
DONE = (200, {"job": JOB, "status": "done"})
RUNNING = (200, {"job": JOB, "status": "running"})


class Stub:
    """What the server answers, and every request it got."""

    def __init__(self):
        self.submit = (202, {"job": JOB, "status": "running"})
        self.polls = [DONE]  # the last one repeats
        self.video = (200, VIDEO)
        self.seen = []  # (method, path, headers, body)
        self.location = None  # sent as Location on a 3xx

    def answer(self, method, path):
        if method == "POST":
            return self.submit
        if path.endswith("/video"):
            return self.video
        return self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]


def serve(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle_any(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(size)
            headers = {k.lower(): v for k, v in self.headers.items()}
            state.seen.append((self.command, self.path, headers, body))
            code, payload = state.answer(self.command, self.path)
            if isinstance(payload, str):
                payload = payload.encode()
            data = (
                payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            )
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            if state.location:
                self.send_header("Location", state.location)
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = handle_any

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    return httpd


@pytest.fixture
def stub():
    state = Stub()
    httpd = serve(state)
    yield state
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    monkeypatch.setattr(remote, "POLL_SECONDS", 0.01)
    monkeypatch.delenv("ART98_REMOTE", raising=False)
    monkeypatch.chdir(tmp_path)  # default outputs land here


def write_config(tmp_path, url, headers=None):
    path = tmp_path / "remote.json"
    data = {"url": url} if headers is None else {"url": url, "headers": headers}
    path.write_text(json.dumps(data))
    return path


@pytest.fixture
def scene(tmp_path):
    path = tmp_path / "demo.py"
    path.write_text("class Demo:\n    pass\n")
    return path


@pytest.fixture
def config(stub, tmp_path):
    return write_config(tmp_path, stub.url, {"X-Test": "yes"})


def test_a_done_job_writes_the_video(stub, config, scene, tmp_path, capsys):
    stub.polls = [RUNNING, RUNNING, DONE]
    out = tmp_path / "out.mp4"
    assert remote.render(config, scene, "Demo", out, 30) == out
    assert out.read_bytes() == VIDEO
    assert not (tmp_path / "out.mp4.part").exists()
    assert capsys.readouterr().err == f"rendering on {stub.url} (job {JOB})\n"
    paths = [(method, path) for method, path, _, _ in stub.seen]
    assert paths[0] == ("POST", "/render")
    assert paths[-1] == ("GET", f"/jobs/{JOB}/video")
    assert paths.count(("GET", f"/jobs/{JOB}")) == 3
    assert all(headers["x-test"] == "yes" for _, _, headers, _ in stub.seen)


def test_the_scene_goes_up_as_a_multipart_form(stub, config, scene, tmp_path):
    remote.render(config, scene, "Demo", tmp_path / "out.mp4", 30)
    _, _, headers, body = stub.seen[0]
    assert headers["content-type"].startswith("multipart/form-data; boundary=")
    assert b'name="scene"; filename="demo.py"' in body
    assert b"class Demo:\n    pass\n" in body
    assert b'name="name"\r\n\r\nDemo\r\n' in body


def test_main_defaults_the_output_to_the_scene_stem(stub, config, scene, tmp_path):
    assert remote.main([str(scene), "--remote", str(config)]) == 0
    assert (tmp_path / "demo.mp4").read_bytes() == VIDEO
    assert b'name="name"' not in stub.seen[0][3]


def test_the_environment_variable_selects_the_config(
    stub, config, scene, tmp_path, monkeypatch
):
    monkeypatch.setenv("ART98_REMOTE", str(config))
    assert remote.main([str(scene), "-o", str(tmp_path / "o.mp4")]) == 0
    assert (tmp_path / "o.mp4").read_bytes() == VIDEO


def test_the_option_wins_over_the_variable(stub, config, scene, tmp_path, monkeypatch):
    monkeypatch.setenv("ART98_REMOTE", str(tmp_path / "missing.json"))
    assert remote.main([str(scene), "--remote", str(config)]) == 0


def test_no_config_is_one_error(scene, capsys):
    assert remote.main([str(scene)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: no config") and err.count("\n") == 1


def test_a_failed_job_prints_the_servers_error(stub, config, scene, tmp_path, capsys):
    stub.polls = [RUNNING, (200, {"job": JOB, "status": "failed", "error": "boom"})]
    out = tmp_path / "out.mp4"
    assert remote.main([str(scene), "--remote", str(config), "-o", str(out)]) == 1
    assert capsys.readouterr().err.endswith("error: boom\n")
    assert not out.exists()


@pytest.mark.parametrize("code", [401, 403])
def test_access_refused_says_to_check_the_headers(stub, config, scene, tmp_path, code):
    stub.submit = (code, "<html>Cloudflare Access login</html>")
    with pytest.raises(remote.RemoteError, match="access refused.*headers"):
        remote.render(config, scene, None, tmp_path / "o.mp4", 30)


def test_a_400_on_submit_gives_the_servers_error(stub, config, scene, tmp_path):
    stub.submit = (400, {"error": "name must be a scene class name"})
    with pytest.raises(remote.RemoteError, match="^name must be a scene class name$"):
        remote.render(config, scene, None, tmp_path / "o.mp4", 30)


def test_a_reply_that_is_not_json_is_an_error(stub, config, scene, tmp_path):
    stub.submit = (200, "<html>sign in</html>")
    with pytest.raises(remote.RemoteError, match="did not answer with JSON"):
        remote.render(config, scene, None, tmp_path / "o.mp4", 30)


def test_a_redirect_is_not_followed_and_leaks_nothing(stub, config, scene, tmp_path):
    other = Stub()
    httpd = serve(other)
    try:
        stub.location = other.url + "/login"
        stub.submit = (302, "")
        with pytest.raises(remote.RemoteError, match="redirected to") as info:
            remote.render(config, scene, None, tmp_path / "o.mp4", 30)
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert other.seen == []
    assert "yes" not in str(info.value)


def test_an_html_page_instead_of_a_video_is_refused(stub, config, scene, tmp_path):
    stub.video = (200, "<html>sign in</html>")
    out = tmp_path / "out.mp4"
    with pytest.raises(remote.RemoteError, match="isn't an MP4"):
        remote.render(config, scene, None, out, 30)
    assert not out.exists()
    assert not (tmp_path / "out.mp4.part").exists()


def test_a_write_failure_is_one_error_and_leaves_no_part(stub, config, scene, tmp_path):
    out = tmp_path / "no-such-folder" / "out.mp4"
    with pytest.raises(remote.RemoteError, match="can't write .*no-such-folder"):
        remote.render(config, scene, None, out, 30)
    assert not out.exists()


def test_a_409_video_gives_the_servers_error(stub, config, scene, tmp_path):
    stub.video = (409, {"error": "the job is running, not done"})
    with pytest.raises(remote.RemoteError, match="not done"):
        remote.render(config, scene, None, tmp_path / "o.mp4", 30)


def test_a_server_that_is_not_there_is_cant_reach(tmp_path, scene):
    config = write_config(tmp_path, "http://127.0.0.1:1")
    with pytest.raises(remote.RemoteError, match="can't reach http://127.0.0.1:1"):
        remote.render(config, scene, None, tmp_path / "o.mp4", 30)


def test_a_job_that_never_finishes_gives_up_naming_the_job(stub, config, scene, capsys):
    stub.polls = [RUNNING]
    argv = [str(scene), "--remote", str(config), "--wait", "0.05"]
    assert remote.main(argv) == 1
    assert f"gave up waiting for job {JOB}" in capsys.readouterr().err


def test_a_missing_scene_file_is_one_error(config, tmp_path, capsys):
    assert remote.main([str(tmp_path / "nope.py"), "--remote", str(config)]) == 1
    assert "can't read" in capsys.readouterr().err


def test_header_values_expand_variables(monkeypatch, tmp_path):
    monkeypatch.setenv("ART98_TEST_ID", "abc123")
    path = write_config(tmp_path, "https://x.example/", {"Id": "${ART98_TEST_ID}.z"})
    assert remote.load_config(path) == ("https://x.example", {"Id": "abc123.z"})


def test_an_unset_variable_is_named(monkeypatch, tmp_path):
    monkeypatch.delenv("ART98_TEST_MISSING", raising=False)
    path = write_config(tmp_path, "https://x.example", {"Id": "${ART98_TEST_MISSING}"})
    with pytest.raises(remote.RemoteError, match="ART98_TEST_MISSING"):
        remote.load_config(path)


@pytest.mark.parametrize(
    "data",
    [
        {"url": "ftp://x.example"},
        {"headers": {}},
        {"url": "https://x.example", "headers": ["a"]},
        {"url": "https://x.example", "headers": {"a": 1}},
        ["https://x.example"],
    ],
)
def test_a_bad_config_is_one_error(tmp_path, data):
    path = tmp_path / "remote.json"
    path.write_text(json.dumps(data))
    with pytest.raises(remote.RemoteError):
        remote.load_config(path)


def test_the_headers_are_optional(tmp_path):
    path = write_config(tmp_path, "http://x.example")
    assert remote.load_config(path) == ("http://x.example", {})


@pytest.mark.parametrize("secret", ["sekret\nx", "sekret\x7fx", "sekret\u2603x"])
def test_a_bad_header_value_is_refused_without_printing_it(tmp_path, secret):
    path = write_config(tmp_path, "http://x.example", {"X-Key": secret})
    with pytest.raises(remote.RemoteError) as caught:
        remote.load_config(path)
    assert "sekret" not in str(caught.value)
    assert '"X-Key"' in str(caught.value)


def test_a_variable_that_expands_to_a_newline_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("ART98_TEST_SECRET", "sekret\nx")
    path = write_config(tmp_path, "http://x.example", {"X-Key": "${ART98_TEST_SECRET}"})
    with pytest.raises(remote.RemoteError, match="trailing newline") as caught:
        remote.load_config(path)
    assert "sekret" not in str(caught.value)


def test_a_bad_header_name_is_refused(tmp_path):
    path = write_config(tmp_path, "http://x.example", {"X\nY": "v"})
    with pytest.raises(remote.RemoteError, match="name of header"):
        remote.load_config(path)


def test_a_header_error_from_http_client_does_not_leak_the_value(monkeypatch):
    def refuse(*args, **kwargs):
        raise ValueError("Invalid header value b'sekret\\nx'")

    monkeypatch.setattr(remote.OPENER, "open", refuse)
    with pytest.raises(remote.RemoteError) as caught:
        remote.call("http://x.example/render", {"X-Key": "v"})
    assert "sekret" not in str(caught.value)
    assert "http://x.example/render" in str(caught.value)
