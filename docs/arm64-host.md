# An arm64 host

art98's VM image is built for x86 hosts. This page is for running the VM, and the server beside
it, on an arm64 host. The files it names are in [`vm/`](../vm/). They were written for one Oracle
Cloud host, so treat them as an example and not as a script to run unchanged.

## The VM image

On an arm64 host the VM image needs [`vm/Dockerfile.arm64`](../vm/Dockerfile.arm64). The guest
programs in `guest/build` are built on an x86 host and copied in.

## The helpers

- [`vm/docker-sudo`](../vm/docker-sudo) runs Docker through `sudo`, for a user who is not in the
  `docker` group. art98's `ART98_ENGINE` variable names it.
- [`vm/env.sh`](../vm/env.sh) sets `ART98_ENGINE` and a runtime folder that persists. The default
  runtime folder, `/run/user/<uid>`, is removed when the last SSH session logs out, and the VM's
  socket lives under it.

## Watching the VM over VNC

[`vm/compose.override.yaml`](../vm/compose.override.yaml) turns on art98's view-only VNC, on the
host's loopback only. Copy it into the 98artware checkout as `compose.override.yaml`. To watch,
forward the port over SSH and point a VNC viewer at `127.0.0.1:5900`:

```bash
ssh -L 5900:127.0.0.1:5900 <host>
```

## How the API finds the VM

The VM serves on a Unix socket in the folder `$XDG_RUNTIME_DIR/art98/vm-<hash of the work path>`.
That folder is mode 700. So the API container must:

- see the same runtime folder (`ART98_RUNTIME` in `.env`),
- use the same absolute work path (`ART98_WORK`), because the hash is made from it,
- run as the user who started the VM (`ART98_UID`, `ART98_GID`).

If one of the three is wrong, the API cannot reach the VM and every render fails.
