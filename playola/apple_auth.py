"""apple music authentication: sign a developer token and capture a user token.

two very different credentials are needed to write to a user's library:

- a **developer token** - a short-lived ES256 JWT we sign ourselves from the
  ``.p8`` key. fully automated; :func:`developer_token`.
- a **Music-User-Token (MUT)** - proof the user authorized us. apple only issues
  it through an interactive MusicKit-JS browser flow (no server-only OAuth), so
  :func:`capture_user_token` serves a tiny local page, opens the browser, and
  catches the token on a loopback callback. it's long-lived (~6 months) and
  non-renewable, so we cache it and only re-run this when it expires.
"""

from __future__ import annotations

import http.server
import json
import sys
import threading
import time
import urllib.parse
import webbrowser

import jwt

from .config import Config, ConfigError, save_token

#: MusicKit JS, loaded client-side to run the authorization pop-up.
MUSICKIT_JS = "https://js-cdn.music.apple.com/musickit/v3/musickit.js"

#: apple's hard ceiling on developer-token lifetime (~6 months).
MAX_TTL_S = 15_777_000
#: default lifetime - short, since a token is minted per invocation.
DEFAULT_TTL_S = 12 * 60 * 60


def developer_token(cfg: Config, *, ttl_s: int = DEFAULT_TTL_S, now: int | None = None) -> str:
    """sign an ES256 developer token from the configured ``.p8`` key.

    ``now`` (epoch seconds) is injectable for testing; ``ttl_s`` is clamped to
    apple's :data:`MAX_TTL_S` ceiling.
    """
    issued = int(time.time()) if now is None else int(now)
    ttl = min(int(ttl_s), MAX_TTL_S)
    private_key = cfg.private_key_path.read_text(encoding="utf-8")
    return jwt.encode(
        {"iss": cfg.team_id, "iat": issued, "exp": issued + ttl},
        private_key,
        algorithm="ES256",
        headers={"kid": cfg.key_id},
    )


def _auth_page(dev_token: str) -> str:
    """the local HTML page that runs MusicKit's authorize() and posts the MUT back."""
    token_literal = json.dumps(dev_token)  # safely embed as a JS string literal
    return f"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>playola - authorize apple music</title></head>
<body style="font-family: system-ui; max-width: 32rem; margin: 4rem auto;">
  <h1>authorize apple music</h1>
  <p>sign in with the Apple ID whose library playola should write to.</p>
  <button id="go" style="font-size: 1rem; padding: 0.6rem 1rem;">authorize</button>
  <pre id="status"></pre>
  <script src="{MUSICKIT_JS}" data-web-components async></script>
  <script>
    document.addEventListener('musickitloaded', async () => {{
      const status = document.getElementById('status');
      try {{
        await MusicKit.configure({{
          developerToken: {token_literal},
          app: {{ name: 'playola', build: '0.1.0' }},
        }});
      }} catch (e) {{ status.textContent = 'configure failed: ' + e; return; }}
      const music = MusicKit.getInstance();
      document.getElementById('go').addEventListener('click', async () => {{
        status.textContent = 'waiting for apple id sign-in...';
        try {{
          const mut = await music.authorize();
          await fetch('/callback?token=' + encodeURIComponent(mut));
          status.textContent = 'done - you can close this tab.';
        }} catch (e) {{ status.textContent = 'authorization failed: ' + e; }}
      }});
    }});
  </script>
</body>
</html>
"""


def capture_user_token(
    cfg: Config,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
    timeout_s: int = 300,
) -> str:
    """run the one-time browser authorization and cache the returned MUT.

    serves the MusicKit page on a loopback port, opens the browser, and blocks
    until the page reports back a token (or ``timeout_s`` elapses). the captured
    token is written via :func:`playola.config.save_token` and also returned.
    """
    page = _auth_page(developer_token(cfg))
    captured: dict[str, str] = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - name mandated by BaseHTTPRequestHandler
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/callback":
                token = (urllib.parse.parse_qs(parsed.query).get("token") or [""])[0]
                if token:
                    captured["token"] = token
                self._respond(200, "text/plain", b"apple music authorized - you can close this tab.")
                done.set()
            elif parsed.path in ("/", "/index.html"):
                self._respond(200, "text/html; charset=utf-8", page.encode("utf-8"))
            else:
                self._respond(404, "text/plain", b"not found")

        def _respond(self, code: int, ctype: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # keep the console quiet
            pass

    server = http.server.HTTPServer((host, port), Handler)
    url = f"http://{host}:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        print(f"opening {url}", file=sys.stderr)
        print("  (if the browser doesn't open, visit that URL and click 'authorize')", file=sys.stderr)
        if open_browser:
            webbrowser.open(url)
        if not done.wait(timeout=timeout_s):
            raise ConfigError(f"timed out after {timeout_s}s waiting for apple music authorization")
    finally:
        server.shutdown()
        server.server_close()

    token = captured.get("token")
    if not token:
        raise ConfigError("authorization finished without returning a token; try again")
    save_token(cfg, token)
    return token
