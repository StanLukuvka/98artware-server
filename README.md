# 98artware-server

The hosted render server for [98artware](https://github.com/StanLukuvka/98artware): send it a scene
script, get back an MP4 of Windows 98 playing it. It runs at artware.lukuvka.com for the Kiroween
judges, behind a Cloudflare tunnel and Cloudflare Access.

This is deployment code, kept out of art98's core on purpose.

## What runs

- **The VM** (`vm/`): art98's own VM container from the 98artware repo, with an arm64 Dockerfile
  (run stage only; `guest/build` is built on an x86 host and copied in) and an override that gives it
  no network at all. It serves on a Unix socket.
- **The API** (`api/server.py`): a small standard-library HTTP job API. It runs the normal
  `art98 render` against the VM, one job at a time. Its container has no internet, a read-only root,
  runs as a normal user with no capabilities, and is capped at 4 GB and 256 processes.
- **cloudflared** (`compose.yaml`): the tunnel to `http://api:8000`. Cloudflare Access checks a
  service token before anything reaches the API.

## API

- `GET /health`: `{"status": "ok", "queued": n}`
- `POST /render`: multipart field `scene` (one `.py` file, under 512 KB) and optional `name` (the
  scene class). Replies `202 {"job", "status": "queued"}`.
- `GET /jobs/<id>`: `status` is `queued`, `running`, `done` or `failed` (with `error`).
- `GET /jobs/<id>/video`: the MP4 once done.

Renders stop after 10 minutes; jobs are kept for a day and lost on restart.

## Deploying

On an arm64 Docker host with the 98artware repo at `~/art98/repo` and its VM started:

    cd ~/artware                 # this repo
    echo 'TUNNEL_TOKEN=...' > tunnel.env && chmod 600 tunnel.env
    api/build.sh && sudo docker compose up -d

## Licence

MIT, as 98artware.
