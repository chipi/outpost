# Put Caddy in front of a sensor reader

**Status: written 2026-12-23 against the remote entrance as built that day. Not run.** No Caddy was
started, no certificate was fetched and no browser on another machine opened a reader. The reader's
side is tested with a stand-in that does no TLS
([ADR-0042's amendment of 2026-12-23](../adr/ADR-0042-one-sensor-viewer.md)); this page is what
the deploy step does, written before it was done.

## What this is for

A sensor reader (`outpost-sensor serve`) listens on loopback only. This puts a TLS terminator, Caddy,
on the same machine so that a browser on another machine can see the reader's live picture, view
only, at an `https://` page (the Observatory's `/workshop/` mount) without mixed content. The
operator decided on 2026-12-17 that Caddy terminates TLS, and on 2026-12-23 how the rest works:

- The reader stays on loopback. Caddy is the only thing that listens beyond it.
- Caddy ends TLS and does nothing else. It is not an app that forwards a stream
  ([ADR-0042 decision 5](../adr/ADR-0042-one-sensor-viewer.md)): the reader asks for the token.
- One shared token, in the reader's environment (`OUTPOST_SENSOR_TOKEN`). The person types it in the
  unit page once. To change it, restart the reader with a new value.
- Remote use is view only. The control seam is not behind Caddy, and the page shows no settings and
  no stream switches.

## Before you start

You need:

- Caddy 2, installed on the machine the reader runs on. The example is
  `deploy/caddy/Caddyfile.example` in the repository.
- A public name for the reader that resolves to that machine, and a way for Caddy to have a
  certificate for it (below).
- The lab's installation file, and the reader started with the token and the allowed hosts.

## Steps

1. **Make a token.** At least 16 and at most 128 characters of `A-Z a-z 0-9 . _ ~ -`. For example
   `openssl rand -base64 36 | tr '+/' '._' | tr -d '='` gives 48 characters. Keep it where you keep
   other secrets. It is never an argument, never in a file in the repository, and never in
   the installation file.

2. **Start the reader with it.** The token goes in the environment, and each public host the browser
   uses goes in `--allow-host`: the reader's own name, and the name of the page that opens it (the
   Observatory's, with its port when it is not the default):

   ```sh
   OUTPOST_SENSOR_TOKEN=... outpost-sensor serve --device oak --name cam \
     --ws-port 8787 --control-port 8788 --recordings-port 8789 \
     --allow-host reader.example.net --allow-host lab.example.net:8445
   ```

   The reader prints `remote entrance: ... for hosts: ...` and never prints the token. With the
   token set and no `--allow-host`, the reader starts and refuses every remote request; with
   `--allow-host` and no token, it does not start.

3. **Name the public bases in the installation file**, beside the loopback ports:

   ```json
   "readers": {"oak": {"control": 8788, "ws": 8787, "recordings": 8789,
                       "ws_public": "wss://reader.example.net/",
                       "recordings_public": "https://reader.example.net/rec/"}}
   ```

   `ws_public` is `wss://` and `recordings_public` is `https://`, each with a host and no query:
   the token is never written here. The Workshop gives the unit page both beside the loopback
   addresses, and the page chooses by where it is opened.

4. **Give the Workshop the token too**, in its own environment (`OUTPOST_SENSOR_TOKEN`). The
   Workshop asks for it only of a POST that came through the Observatory's `/workshop/` mount from a
   Host that is not loopback; without it every such POST is refused. Remote use is view only, so a
   Workshop that has no token is a correct setting, and the page does not make such a POST.

5. **Decide how Caddy gets its certificate.** Three ways, any one:
   - *Caddy fetches one from an ACME authority* (the default for a public name): the name must
     resolve to this machine and the authority must reach port 443 (or 80). Nothing else to write.
   - *Caddy's own authority*, `tls internal`: no outside party, but every device that opens the page
     must trust Caddy's root certificate. Use it on a network that is yours.
   - *A certificate you hold*, `tls /path/cert.pem /path/key.pem`. For a tailnet name, `tailscale
     cert NAME` writes one. Caddy does not renew a file it was given: you do.

   Which of the three the lab uses is the operator's, and is not chosen here.

6. **Write the Caddyfile** from `deploy/caddy/Caddyfile.example`: the name, the two ports, and the
   certificate line you chose. Keep the `log` block: it removes `token` from the access log, where the
   query string would otherwise be written. Check it, then start Caddy:

   ```sh
   caddy validate --config /etc/caddy/Caddyfile
   systemctl reload caddy
   ```

7. **Open the unit page** at the Observatory's address, `/workshop/units/<label>`. The page asks for
   the token once (a field in the page, kept in that tab's session storage only) and draws the live
   view. A reload in the same tab does not ask again; "Use another token" forgets it.

## What the reader does with a request

A request is local, and answered as before (an `Origin` it carries must be a loopback
page's), when its `Host` is the reader's own loopback
address and it carries none of `X-Forwarded-For`, `X-Forwarded-Host`, `X-Forwarded-Proto`,
`Forwarded`, `Via` and `X-Real-IP`. Caddy's connection is from loopback too, so the headers decide,
not the address it comes from. Anything else is remote and needs all of these, in this order:

1. a `Host` that is one of `--allow-host` (otherwise 403 `bad_host`);
2. an `Origin`, when the request has one, that is a loopback page or one of `--allow-host`
   (otherwise 403 `bad_origin`);
3. the token as the query parameter `token` (otherwise 401 `unauthorized`).

The token is a query parameter and not a WebSocket subprotocol because the viewer already sends it
so, and because Lichtblick and Foxglove can be given a URL and nothing else. That is why the Caddyfile
removes it from the log.

## What the deploy step needs

- Caddy 2 on the machine; the Caddyfile at the place its service reads; its log folder writable.
- A name and a certificate way (step 5). On the X3 the Observatory is already reached through
  `tailscale serve` at port 8445, so Caddy needs a port of its own beside it (443, or another such
  as 8446: then the allowed host is `NAME:8446`).
- The reader started with `OUTPOST_SENSOR_TOKEN` and `--allow-host`. The host service starts a reader
  for a `real` robot and passes it neither: **a host-started reader has no remote entrance until the
  host service gives it the flags and the variable. That is not built.** A reader started by hand has
  it.
- The installation file's `ws_public` and `recordings_public`.
- `OUTPOST_SENSOR_TOKEN` in the Workshop's environment, if a remote POST is to be possible at all.
  `scripts/deploy.py` does not set it today.
- The Workshop's image rebuilt: it now depends on the `mcp` package (the read-only MCP server).

## Not tested

No Caddy ran. No TLS was spoken to a browser: the page test reaches the reader through a forward that
does none. No machine other than the one the test ran on opened a reader. A certificate was not
fetched or renewed. The Caddyfile's log filter and `handle` blocks are written from Caddy's
documentation and were not run.
