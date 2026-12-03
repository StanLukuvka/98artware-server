"""Render a scene on a hosted art98 server: send the script, poll, download the MP4.

    python3 art98_remote.py SCENE.py [Class] -o out.mp4 [--remote CONFIG.json] [--wait SECONDS]

CONFIG.json is {"url": "https://host", "headers": {"Name": "${ENV_VAR}"}}. Without
--remote, the ART98_REMOTE environment variable names the file.
"""

import argparse
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

POLL_SECONDS = 2.0  # tests patch this
REQUEST_TIMEOUT = 60.0


class RemoteError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    """A redirect would re-send the secret headers to another host."""

    def redirect_request(self, *args, **kwargs):
        return None


OPENER = build_opener(NoRedirect)


def load_config(path):
    """Return (url, headers) from the config file, with ${VAR} expanded."""
    try:
        data = json.loads(Path(path).read_text())
    except OSError as error:
        raise RemoteError(f"can't read {path}: {error.strerror or error}") from None
    except ValueError as error:
        raise RemoteError(f"{path} is not valid JSON: {error}") from None
    url = data.get("url") if isinstance(data, dict) else None
    headers = data.get("headers", {}) if isinstance(data, dict) else None
    if not isinstance(url, str) or urlparse(url).scheme not in ("http", "https"):
        raise RemoteError(f'{path} needs "url": "https://host"')
    if not isinstance(headers, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in headers.items()
    ):
        raise RemoteError(f'"headers" in {path} must be an object of strings')

    def expand(match):
        if match.group(1) not in os.environ:
            raise RemoteError(f"{match.group(1)} (used in {path}) is not set")
        return os.environ[match.group(1)]

    headers = {k: re.sub(r"\$\{(\w+)\}", expand, v) for k, v in headers.items()}
    for key, value in headers.items():
        for part, text in (("name", key), ("value", value)):
            where = f"the {part} of header {json.dumps(key)} in {path}"
            if any(c < " " or c == "\x7f" for c in text):
                raise RemoteError(
                    f"{where} has a control character (check for a trailing newline)"
                )
            try:
                text.encode("latin-1")
            except UnicodeEncodeError:
                raise RemoteError(f"{where} has a character outside latin-1") from None
    return url.rstrip("/"), headers


def as_json(body, url):
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise RemoteError(
            f"{url} did not answer with JSON: check the url "
            "(Cloudflare Access may be showing a login page)"
        )
    return data


def call(url, headers, data=None):
    """One request. Returns the body of a 2xx reply; anything else is a RemoteError."""
    request = Request(url, data, {"User-Agent": "art98-remote", **headers})
    try:
        with OPENER.open(request, timeout=REQUEST_TIMEOUT) as reply:
            return reply.read()
    except HTTPError as error:
        status, location = error.code, error.headers.get("Location") or ""
        try:
            body = error.read()
        except OSError:
            body = b""
    except OSError:
        raise RemoteError(f"can't reach {url}") from None
    except ValueError:  # http.client rejects a bad header, and its text holds the value
        raise RemoteError(
            f"the request to {url} was refused: check the headers"
        ) from None
    if 300 <= status < 400:
        host = urlparse(location).hostname or "another address"
        raise RemoteError(f"{url} redirected to {host}: check the url and the headers")
    if status in (401, 403):
        raise RemoteError(f"access refused by {url}: check the headers")
    try:
        message = json.loads(body).get("error")
    except (ValueError, AttributeError):
        message = None
    raise RemoteError(str(message) if message else f"HTTP {status} from {url}")


def multipart(fields):
    boundary = uuid.uuid4().hex
    body = b""
    for name, filename, content in fields:
        disposition = f'form-data; name="{name}"'
        if filename:
            disposition += '; filename="' + filename.replace('"', "_") + '"'
        body += f"--{boundary}\r\nContent-Disposition: {disposition}\r\n\r\n".encode()
        body += content + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return f"multipart/form-data; boundary={boundary}", body


def render(config_path, scene, name, output, wait):
    url, headers = load_config(config_path)
    try:
        source = scene.read_bytes()
    except OSError:
        raise RemoteError(f"can't read {scene}") from None
    fields = [("scene", scene.name, source)]
    if name:
        fields.append(("name", None, name.encode()))
    content_type, body = multipart(fields)
    reply = call(f"{url}/render", {**headers, "Content-Type": content_type}, body)
    job = quote(str(as_json(reply, url).get("job", "")), safe="")
    if not job:
        raise RemoteError(f"{url}/render did not return a job id")
    print(f"rendering on {url} (job {job})", file=sys.stderr)

    job_url = f"{url}/jobs/{job}"
    deadline = time.monotonic() + wait
    while True:
        info = as_json(call(job_url, headers), job_url)
        status = info.get("status")
        if status == "failed":
            raise RemoteError(str(info.get("error") or f"job {job} failed"))
        if status == "done":
            break
        if status != "running":
            raise RemoteError(f"unknown job status {status!r} from {job_url}")
        if time.monotonic() >= deadline:
            raise RemoteError(f"gave up waiting for job {job}; it may still be running")
        time.sleep(POLL_SECONDS)

    video = call(f"{job_url}/video", headers)
    if video[4:8] != b"ftyp":
        raise RemoteError(
            f"the server sent something that isn't an MP4 for job {job}: check the url"
        )
    part = output.with_name(output.name + ".part")
    try:
        part.write_bytes(video)
        part.replace(output)
    except OSError as error:
        part.unlink(missing_ok=True)
        raise RemoteError(f"can't write {output}: {error.strerror or error}") from None
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Render a scene on a hosted art98 server."
    )
    parser.add_argument("scene", type=Path)
    parser.add_argument(
        "name", nargs="?", help="the scene class, if the file has several"
    )
    parser.add_argument("-o", "--output", type=Path, help="default: <scene>.mp4")
    parser.add_argument(
        "--remote", type=Path, help="config file (default: $ART98_REMOTE)"
    )
    parser.add_argument(
        "--wait", type=float, default=900.0, help="give up after SECONDS"
    )
    args = parser.parse_args(argv)
    try:
        config = args.remote or os.environ.get("ART98_REMOTE")
        if not config:
            raise RemoteError("no config: use --remote FILE or set ART98_REMOTE")
        output = args.output or Path(args.scene.stem + ".mp4")
        print(render(config, args.scene, args.name, output, args.wait))
    except RemoteError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
