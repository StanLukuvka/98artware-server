# 98artware-server

The hosted render server for [98artware](https://github.com/StanLukuvka/98artware): send it a scene
script, get back an MP4 of Windows 98 playing it. It runs at artware.lukuvka.com for the Kiroween
judges, behind a Cloudflare tunnel and Cloudflare Access.

This is deployment code, kept out of art98's core on purpose.

## What runs

- **The VM** (`vm/`): art98's own VM container from the 98artware repo, with an arm64 Dockerfile
  (run stage only; `guest/build` is built on an x86 host and copied in) and an override that gives it
  no network. It serves on a Unix socket.
- **The API** (`api/server.py`): a small standard-library HTTP server. Each render request runs
  `art98 render` against the VM in its own thread; art98's VM lock makes renders wait their turn.
  A render is stopped after 10 minutes.
- **cloudflared** (`compose.yaml`): the tunnel to `http://api:8000`.

The server has no authentication. It is meant to sit behind something that does, here Cloudflare
Access checking a service token.

## API

- `GET /health`: `{"status": "ok"}`
- `POST /render`: multipart field `scene` (one `.py` file) and optional `name` (the scene class).
  Replies `202 {"job", "status"}`.
- `GET /jobs/<id>`: `status` is `running`, `done` or `failed` (with `error`).
- `GET /jobs/<id>/video`: the MP4 once done, else 409.

Jobs are kept in memory and in `/data/jobs`, and are lost on restart.

## Client

`client/art98_remote.py` is one file with no dependencies. It sends the script, waits, and saves the
video. Its config is JSON; `${VAR}` in a header value is read from the environment:

    {"url": "https://artware.lukuvka.com",
     "headers": {"CF-Access-Client-Id": "${CF_ID}", "CF-Access-Client-Secret": "${CF_SECRET}"}}

    python3 client/art98_remote.py scene.py [Class] -o out.mp4 --remote remote.json [--wait 900]

Without `--remote`, the `ART98_REMOTE` environment variable names the config file. On failure it
prints the server's error and exits 1.

## Deploying

On an arm64 Docker host with the 98artware repo at `~/art98/repo` and its VM started:

    cd ~/artware                 # this repo
    echo 'TUNNEL_TOKEN=...' > tunnel.env && chmod 600 tunnel.env
    api/build.sh && sudo docker compose up -d

## Licence

MIT, as 98artware.
