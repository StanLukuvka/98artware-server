# 98artware-server

The render server for [98artware](https://github.com/StanLukuvka/98artware): send it a scene
script, get back an MP4 of Windows 98 playing it. The hosted copy runs at artware.lukuvka.com for
the Kiroween judges, behind a Cloudflare tunnel and Cloudflare Access. You can run your own on any
Docker host.

This is deployment code, kept out of art98's core on purpose.

## What runs

- **The VM**: art98's own VM container, started with `art98 vm start` from a 98artware checkout. It
  serves on a Unix socket. `vm/` holds an arm64 variant (see below).
- **The API** (`api/server.py`): a small standard-library HTTP server. Each render request runs
  `art98 render` against the VM in its own thread; art98's VM lock makes renders wait their turn.
  A render is stopped after 10 minutes. Its image is built by `compose.yaml`: art98 and the
  recipes helpers are copied from the checkout that runs the VM, the guest programs from the VM image.
- **cloudflared** (`compose.tunnel.yaml`, optional): the tunnel to the API, for hosting.

The server has no authentication. It listens on 127.0.0.1 only. For public hosting put something in
front of it that checks credentials, here Cloudflare Access with a service token.

## API

- `GET /health`: `{"status": "ok"}`
- `POST /render`: multipart field `scene` (one `.py` file) and optional `name` (the scene class).
  Replies `202 {"job", "status"}`.
- `GET /jobs/<id>`: `status` is `running`, `done` or `failed` (with `error`).
- `GET /jobs/<id>/video`: the MP4 once done, else 409.

Jobs are kept in memory and in `/data/jobs`, and are lost on restart.

## Install from zero

You need Docker with Compose v2 and BuildKit (the build uses `additional_contexts`).

### 1. The VM

Clone [98artware](https://github.com/StanLukuvka/98artware) and follow its
[setup docs](https://github.com/StanLukuvka/98artware/blob/dev/docs/setup/README.md). You need your
own Windows 98 SE disc and key. Run `art98 up`, then `art98 vm start`.

On arm64 hosts the VM image needs the arm64 Dockerfile in `vm/`; `guest/build` is built on an x86
host and copied in. `vm/compose.override.yaml` is the Oracle host's override: it turns on art98's
view-only VNC on the host's loopback, so the owner can watch with
`ssh -L 5900:127.0.0.1:5900 <host>` and a VNC viewer at `127.0.0.1:5900`. `vm/docker-sudo` and `vm/env.sh`
are the Oracle host's helpers (docker through sudo, a persistent runtime folder); treat them as an
example.

### 2. This repo

    cp .env.example .env
    mkdir -p data
    docker compose up -d --build

Fill in `.env` first. Each value is explained there:

- `ART98_REPO`: absolute path of the 98artware checkout from step 1.
- `ART98_WORK`: its work folder, usually `$ART98_REPO/work`. It holds `vm.token`.
- `ART98_RUNTIME`: the `XDG_RUNTIME_DIR` the VM was started with (`echo $XDG_RUNTIME_DIR`).
- `ART98_UID`, `ART98_GID`: `id -u` and `id -g` of the user who started the VM.
- `ART98_IMAGE`, `PORT`: optional, defaults `localhost/art98:latest` and `8000`.

Run `mkdir -p data` as that same user, so the API can write its job folder.

The API finds the VM through the socket folder `$XDG_RUNTIME_DIR/art98/vm-<hash of the work path>`,
so it must see the same runtime folder and use the same absolute work path. It runs as the VM
owner's uid because that folder is mode 700.

### 3. Check

    curl http://127.0.0.1:8000/health

    curl -F scene=@scene.py -F name=MyScene http://127.0.0.1:8000/render    # -> {"job": "<id>", ...}
    curl http://127.0.0.1:8000/jobs/<id>
    curl -o out.mp4 http://127.0.0.1:8000/jobs/<id>/video

Or with the client, using a config `local.json` containing `{"url": "http://127.0.0.1:8000"}`
(`headers` is optional):

    python3 client/art98_remote.py scene.py MyScene -o out.mp4 --remote local.json [--wait 900]

Without `--remote`, the `ART98_REMOTE` environment variable names the config file. On failure it
prints the server's error and exits 1.

### 4. Hosting it

Put the tunnel token in `tunnel.env` and start both compose files. The API then has no published
port and is reachable only through the tunnel:

    echo 'TUNNEL_TOKEN=...' > tunnel.env && chmod 600 tunnel.env
    docker compose -f compose.yaml -f compose.tunnel.yaml up -d --build

Put authentication in front of the tunnel. With a Cloudflare Access service token, the client
config carries the headers; `${VAR}` in a header value is read from the environment:

    {"url": "https://artware.lukuvka.com",
     "headers": {"CF-Access-Client-Id": "${CF_ID}", "CF-Access-Client-Secret": "${CF_SECRET}"}}

## Notes

- art98 and the helpers come from the checkout that runs the VM, the guest programs from the VM
  image. Rebuild the API (`docker compose up -d --build`) after updating the checkout.
- Jobs are lost on restart.
- `compose.tunnel.yaml` uses `!reset`, which needs Compose 2.24 or newer.

## Licence

MIT, as 98artware.
