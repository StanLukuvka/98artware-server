"""Render API: send a scene script, get back an MP4 from art98.

    GET  /health            {"status": "ok"}
    POST /render            multipart field `scene` (a .py file), optional field `name`
                            (the scene class) -> 202 {"job", "status"}
    GET  /jobs/<id>         {"job", "status": running|done|failed, "error" when failed}
    GET  /jobs/<id>/video   the MP4 once done, else 409

This server has no authentication. It must sit behind something that does.
"""

import json
import os
import secrets
import shutil
import subprocess
import threading
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

JOBS = Path("/data/jobs")
TIMEOUT = 600  # seconds; a hung scene would otherwise hold art98's VM lock forever

jobs = {}


def run(folder, name):
    """Run art98 on folder/scene.py. Returns (ok, output); a video lands in folder/out.mp4."""
    cmd = ["python3", "-P", "-m", "art98.cli", "render", "scene.py"]
    if name:
        cmd.append(name)
    cmd += [
        "-o",
        "out.mp4",
        "--work",
        os.environ.get("ART98_WORK_PATH", ""),
        "--wait",
        "3600",
    ]
    try:
        result = subprocess.run(
            cmd,
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"the render took longer than {TIMEOUT} s and was stopped"
    return result.returncode == 0, result.stdout + result.stderr


def render(job_id, name):
    job = jobs[job_id]
    try:
        folder = JOBS / job_id
        ok, output = run(folder, name)
        if ok and (folder / "out.mp4").is_file():
            job["video"] = f"/jobs/{job_id}/video"
            job["status"] = "done"
        else:
            lines = [
                x
                for x in output.splitlines()
                if "prepared image was built before" not in x
            ]
            job["error"] = "\n".join(lines[-30:])
            job["status"] = "failed"
    except Exception as error:  # noqa: BLE001 - any failure must end the job
        job["error"] = f"internal error: {error}"
        job["status"] = "failed"


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data, indent=1).encode() + b"\n"
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = self.path.split("?")[0].strip("/").split("/")
        if parts in (["health"], [""]):
            return self.reply(200, {"status": "ok"})
        if parts[0] == "jobs" and len(parts) in (2, 3) and parts[1] in jobs:
            job = jobs[parts[1]]
            if len(parts) == 2:
                return self.reply(200, {"job": parts[1], **job})
            if parts[2] == "video":
                if job["status"] != "done":
                    return self.reply(
                        409, {"error": f"the job is {job['status']}, not done"}
                    )
                video = JOBS / parts[1] / "out.mp4"
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(video.stat().st_size))
                self.end_headers()
                with video.open("rb") as f:
                    shutil.copyfileobj(f, self.wfile)
                return
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path.split("?")[0].strip("/") != "render":
            return self.reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        form = BytesParser(policy=HTTP).parsebytes(
            b"Content-Type: "
            + self.headers.get("Content-Type", "").encode()
            + b"\r\n\r\n"
            + body
        )
        fields = {}
        if form.is_multipart():
            for part in form.iter_parts():
                fields[part.get_param("name", header="content-disposition")] = part
        if "scene" not in fields:
            return self.reply(
                400, {"error": 'no "scene" field: use -F "scene=@scene.py"'}
            )
        scene = fields["scene"].get_payload(decode=True) or b""
        name = (
            (fields["name"].get_payload(decode=True) or b"").decode().strip()
            if "name" in fields
            else ""
        )
        if name and not name.isidentifier():
            return self.reply(400, {"error": "name must be a scene class name"})
        job_id = secrets.token_urlsafe(12)
        (JOBS / job_id).mkdir(parents=True)
        # Always scene.py: an upload named typing.py would shadow a stdlib module.
        (JOBS / job_id / "scene.py").write_bytes(scene)
        jobs[job_id] = {"status": "running"}
        threading.Thread(target=render, args=(job_id, name), daemon=True).start()
        self.reply(202, {"job": job_id, "status": "running"})


if __name__ == "__main__":
    shutil.rmtree(JOBS, ignore_errors=True)  # jobs don't survive a restart
    JOBS.mkdir(parents=True)
    print("listening on :8000", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
