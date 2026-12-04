# 98artware-server

A render server for [art98](https://github.com/StanLukuvka/98artware). Send it a scene script over
HTTP and it plays the script on a real Windows 98 desktop and gives you back an MP4 of the screen.

![Notepad, Calculator, Paint, Minesweeper and an MS-DOS Prompt open one after another on a Windows 98 desktop, and a message box asks "Keep all of this?"](docs/assets/render.gif)

That clip was rendered through this server: one Python file went in, and the video came back.

## Why it matters

art98 makes videos, but underneath it is automation for old desktop software: start an old
operating system from a clean snapshot, drive a real program inside it, collect what it made, and
throw the state away. Plenty of work is still stuck behind a program like that. Factories and labs
run instrument software that only works on an old PC, some file formats can only be converted by
the program that wrote them, and some office programs have no API, so a person clicks through them
by hand.

This server turns that kind of work into a job you send over HTTP. Every job starts from the same
snapshot and leaves nothing behind, so there is no long-lived machine to drift. You install
Windows from your own disc, so the licence stays yours.

Today it runs Windows 98 SE and returns a video. Other guests, file outputs and several workers
are ideas for later, not built.

## Quick start

You need a Linux host with Docker, Compose v2 and BuildKit.

**1. Get art98 running on the same host.** Follow the
[98artware quick start](https://github.com/StanLukuvka/98artware#try-it) up to and including
`uv run art98 vm start`. You need your own Windows 98 SE disc and key for that.

**2. Get this repository.**

```bash
git clone https://github.com/StanLukuvka/98artware-server && cd 98artware-server
```

**3. Tell it where art98 is.** Copy the example file, then open `.env` and fill in the five
required values below. The file explains each one, and has two more with defaults that you can
leave alone: the VM image's name and the port.

```bash
cp .env.example .env
```

| Value | What to put |
| --- | --- |
| `ART98_REPO` | The absolute path of your 98artware checkout |
| `ART98_WORK` | Its work folder, usually `$ART98_REPO/work` |
| `ART98_RUNTIME` | The output of `echo $XDG_RUNTIME_DIR`, as the user who started the VM |
| `ART98_UID`, `ART98_GID` | The output of `id -u` and `id -g`, as that same user |

**4. Start the server**, as the user who started the VM. First make the `data` folder, where the
server keeps each job's scene and video; made by you, it belongs to your user and not to root.

```bash
mkdir -p data
```

```bash
docker compose up -d --build
```

**5. Check it.**

```bash
curl http://127.0.0.1:8000/health
```

**6. Render a scene** with the client, a single Python file with no dependencies. Use the path of
your own 98artware checkout:

```bash
echo '{"url": "http://127.0.0.1:8000"}' > local.json
```

```bash
python3 client/art98_remote.py /path/to/98artware/recipes/scenes/hello.py Hello -o hello.mp4 --remote local.json
```

You get `hello.mp4`. If the render fails, the client prints the server's error and exits 1. The
client waits up to 15 minutes for the video; `--wait SECONDS` changes that.

## The API

| Request | What it does |
| --- | --- |
| `GET /health` | Answers `{"status": "ok"}` |
| `POST /render` | Takes a multipart form: `scene`, one `.py` file, and optionally `name`, the scene class. Answers `202` with `{"job": "<id>", "status": "running"}` |
| `GET /jobs/<id>` | The job's `status`: `running`, `done` or `failed`. A failed job has an `error` |
| `GET /jobs/<id>/video` | The MP4 once the job is done; `409` before that |

With curl:

```bash
curl -F scene=@scene.py -F name=MyScene http://127.0.0.1:8000/render
```

```bash
curl http://127.0.0.1:8000/jobs/<id>
```

```bash
curl -o out.mp4 http://127.0.0.1:8000/jobs/<id>/video
```

Limits:

- **One file.** A scene is a single `.py` file. It can import `art98` and art98's
  `recipes/helpers`, and nothing else of yours: no images, no state files, no second module.
- **MP4 only.** No GIF, and no section renders. Make a GIF from the MP4 with ffmpeg.
- **One render at a time.** Renders wait their turn for the VM. A job is stopped 10 minutes after
  it was sent, and the wait for its turn counts, so a job behind a long queue can fail without
  having run.
- **Jobs are lost when the server restarts.** The list of jobs is kept in memory, and the files
  in `data/jobs` are deleted when the server starts. They are not deleted before that, so a
  server that runs for a long time fills its disk slowly.

## Safety

- **The server has no authentication, and a scene is Python.** Anyone who can reach the API can
  run code in the API container, as the user who owns the VM. That is why it listens on
  `127.0.0.1` only.
- The container is read-only, drops every capability and sees only the VM's socket folder, the VM
  token and its own `data/` folder.
- To open it to other people, put something in front of it that checks who they are. See below.

## Hosting it

`compose.tunnel.yaml` adds a Cloudflare tunnel. With it, the API has no published port at all and
can only be reached through the tunnel. It needs Compose 2.24 or newer.

Put the tunnel token in a file named `tunnel.env`, as one line, `TUNNEL_TOKEN=` followed by your
token. Make the file readable by you alone, and never commit it; it is gitignored.

```bash
chmod 600 tunnel.env
```

```bash
docker compose -f compose.yaml -f compose.tunnel.yaml up -d --build
```

Then put authentication in front of the tunnel, for example Cloudflare Access with a service
token. The client sends whatever headers its config file lists. A `${NAME}` in a header value is
read from the environment, so the file itself holds no secret:

```json
{"url": "https://your-server.example",
 "headers": {"CF-Access-Client-Id": "${CF_ID}", "CF-Access-Client-Secret": "${CF_SECRET}"}}
```

Set `CF_ID` and `CF_SECRET` in your shell, then pass the file with `--remote`, or name it in the
`ART98_REMOTE` environment variable. The client never follows a redirect, because that would send
your headers to another host.

## Which art98 it runs

The server has no art98 of its own. When its image is built, it copies the `art98` library and
`recipes/helpers` from the checkout named in `ART98_REPO`, and the guest programs from the VM
image. So a server runs exactly the art98 its VM runs. After you update that checkout, build
again:

```bash
docker compose up -d --build
```

## The art98 family

`art98` is the library and the command. `98artware` is the name its repositories share.

| Repository | What it is |
| --- | --- |
| [98artware](https://github.com/StanLukuvka/98artware) | art98 itself: the library, the `art98` command, the VM and the scene docs. Start here. |
| **98artware-server** (this one) | A render server. Whoever hosts it runs the VM; everyone else sends a scene file over HTTP and gets an MP4 back, with no VM of their own. |
| [98artware-kirocrew](https://github.com/StanLukuvka/98artware-kirocrew) | Artware98, a Kiro Crew app. Agents see and drive the desktop, keep scenes in git and render them. It can send its renders to this server. |
| [98artware-hermes](https://github.com/StanLukuvka/98artware-hermes) | A plugin for the Hermes agent: tools to drive the desktop and render scenes, a dashboard tab with a live view, and a scene-writing skill. |
| [98artware-claude](https://github.com/StanLukuvka/98artware-claude) | A plugin for Claude Code with the same tools as the Hermes plugin. |

To write a scene, read art98's
[tutorial](https://github.com/StanLukuvka/98artware/blob/dev/docs/scenes/tutorial.md).

## Docs

| You want to | Read |
| --- | --- |
| Run the VM on an arm64 host, or watch it over VNC | [An arm64 host](docs/arm64-host.md) |
| Understand how the API finds the VM | [How the API finds the VM](docs/arm64-host.md#how-the-api-finds-the-vm) |
| Change the server | [Development](#development) |

## Status

The server is small on purpose: one file for the API, one for the client, and the standard
library only. It is deployment code, kept out of art98 itself.

- Tried: renders through a hosted copy on an arm64 host, behind a Cloudflare tunnel and
  Cloudflare Access.
- Not built: authentication of its own, GIF output, section renders, more than one worker, and
  cleaning up old jobs while it runs.

A hosted copy runs at `artware.lukuvka.com` for the Kiroween hackathon judges, on an arm64 host
behind a Cloudflare tunnel and Cloudflare Access. It is not open to the public.

## How it was built

The server was built for the [Kiroween 2026](https://kiroween.devpost.com/) hackathon, as part
of [98artware](https://github.com/StanLukuvka/98artware).

- Claude Code wrote the first version and deployed it.
- Kiro (kiro-cli, headless) then rewrote it to the present shape from a four-line spec: accept
  a scene script, run the renderer, expose the status, and return the video or the error. That
  run cut the queue, the limits and the authentication, and wrote the one-file client and the
  tests. Two more Kiro runs made the server installable from zero on any Docker host.
- Kiro also built the matching `art98 render --remote` in art98 0.4.0.

Those runs are summarised in
[How Kiro was used](https://github.com/StanLukuvka/98artware/blob/dev/docs/kiroween.md). This repository has no `.kiro` folder. Kiro ran here from single prompts, with no spec,
steering or hooks of its own; those are in the 98artware repository.

## Development

The tests need no VM and no Docker:

```bash
uv run --no-project --with pytest python -m pytest -q tests
```

## Licence

MIT, as 98artware. See [LICENSE](LICENSE). Windows 98 comes from your own disc and key, and stays
under Microsoft's licence.
