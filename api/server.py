"""artware render API. Simple on purpose: one queue, one render at a time.

    GET  /health            {"status": "ok", "queued": n}
    POST /render            multipart field `scene` (a .py file), optional field `name`
                            (the scene class, if the file has several) -> {"job", "status"}
    GET  /jobs/<id>         {"job", "status": queued|running|done|failed, ...}
    GET  /jobs/<id>/video   the MP4, once done

Cloudflare Access checks the token before anything reaches this. The container has no
internet, runs as a normal user, and only sees the VM socket, vm.token and /data.
"""

import json
import os
import queue
import secrets
import shutil
import subprocess
import threading
import time
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

JOBS = Path("/data/jobs")
WORK = os.environ["ART98_WORK_PATH"]  # the work path the VM was started with
TIMEOUT = 600  # seconds per render, including waiting for the VM
KEEP = 24 * 3600  # finished jobs are deleted after a day

jobs = {}
todo = queue.Queue()


def render(job_id):
    job = jobs[job_id]
    folder = JOBS / job_id
    cmd = ["python3", "-P", "-m", "art98.cli", "render", job["file"]]
    if job["name"]:
        cmd.append(job["name"])
    cmd += ["-o", "out.mp4", "--work", WORK, "--wait", "300"]
    started = time.time()
    job["status"] = "running"
    try:
        result = subprocess.run(cmd, cwd=folder, capture_output=True, text=True, timeout=TIMEOUT)
        ok, output = result.returncode == 0, result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        ok, output = False, f"the render took longer than {TIMEOUT} s and was stopped"
    job["render_seconds"] = round(time.time() - started, 1)
    job["finished"] = time.time()
    if ok and (folder / "out.mp4").is_file():
        job["video"] = f"/jobs/{job_id}/video"
        job["status"] = "done"
    else:
        lines = [l for l in output.splitlines() if "prepared image was built before" not in l]
        job["error"] = "\n".join(lines[-30:])
        job["status"] = "failed"
    print(job_id, job["status"], job["render_seconds"], "s", flush=True)


def worker():
    while True:
        job_id = todo.get()
        try:
            render(job_id)
        except Exception as error:
            jobs[job_id].update(error=f"internal error: {error}", finished=time.time(), status="failed")


def cleanup():
    while True:
        time.sleep(600)
        for job_id, job in list(jobs.items()):
            if job.get("finished", time.time()) < time.time() - KEEP:
                del jobs[job_id]
                shutil.rmtree(JOBS / job_id, ignore_errors=True)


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
            return self.reply(200, {"status": "ok", "queued": todo.qsize()})
        if parts[0] == "jobs" and len(parts) in (2, 3) and parts[1] in jobs:
            job = jobs[parts[1]]
            if len(parts) == 2:
                return self.reply(200, {"job": parts[1], **job})
            if parts[2] == "video" and job["status"] == "done":
                video = JOBS / parts[1] / "out.mp4"
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(video.stat().st_size))
                self.end_headers()
                with video.open("rb") as f:
                    shutil.copyfileobj(f, self.wfile)
                return
            if parts[2] == "video":
                return self.reply(409, {"error": f'the job is {job["status"]}, not done yet'})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path.split("?")[0].strip("/") != "render":
            return self.reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length < 512 * 1024:
            return self.reply(400, {"error": 'send a scene file under 512 KB: -F "scene=@scene.py"'})
        body = self.rfile.read(length)
        form = BytesParser(policy=HTTP).parsebytes(
            b"Content-Type: " + self.headers.get("Content-Type", "").encode() + b"\r\n\r\n" + body
        )
        fields = {}
        if form.is_multipart():
            for part in form.iter_parts():
                fields[part.get_param("name", header="content-disposition")] = part
        if "scene" not in fields:
            return self.reply(400, {"error": 'no "scene" field: use -F "scene=@scene.py"'})
        scene = fields["scene"].get_payload(decode=True) or b""
        name = (fields["name"].get_payload(decode=True) or b"").decode().strip() if "name" in fields else ""
        # Always scene.py: an upload named typing.py or art98.py would shadow a real module.
        file = "scene.py"
        if name and not name.isidentifier():
            return self.reply(400, {"error": "name must be a scene class name"})
        if todo.qsize() >= 20:
            return self.reply(503, {"error": "the queue is full, try again in a few minutes"})
        job_id = secrets.token_urlsafe(12)
        (JOBS / job_id).mkdir(parents=True)
        (JOBS / job_id / file).write_bytes(scene)
        jobs[job_id] = {"status": "queued", "file": file, "name": name}
        todo.put(job_id)
        self.reply(202, {"job": job_id, "status": "queued"})


if __name__ == "__main__":
    shutil.rmtree(JOBS, ignore_errors=True)  # jobs don't survive a restart
    JOBS.mkdir(parents=True)
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=cleanup, daemon=True).start()
    print("listening on :8000", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
