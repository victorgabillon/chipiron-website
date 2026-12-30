# Local website editing

Activate the existing approved website environment, then run this from the checkout:

```sh
./scripts/preview.sh
```

Keep **http://localhost:8080/** open. Edit the existing templates or static files;
the page reloads after a save, addition or removal. It checks every 500 ms. CSS,
JavaScript, fonts and artwork have no browser cache in this server. Reload resets
the in-memory games, including an open candidate preview. Python changes need a
server restart. The banner reports a stopped server and reconnects when the same
command starts again. No browser extension, bundler, dependency download, cloud
credential or cloud service is needed. Stop with Ctrl-C; restart the same command.
The command refuses an occupied port instead of replacing another process.

Default **simulated** mode uses the real rules adapter, picks the first legal move
in name order, and returns fixed arbitrary scores for up to 12 legal candidates.
It does not evaluate positions. The human Morpion page always uses released 5T/5D
rules and its own explicit no-AI banner; it does not simulate game legality. The page and Move explorer label the simulation;
the HTTP evidence source is `local_simulation`. Synthetic zero timings are also
labelled. Use this mode for copy, layout, controls and phone-sized review. It does
not qualify engine behavior, strength, latency or any higher search budget.

For genuine installed-engine replies, stop the preview and use:

```sh
./scripts/preview.sh --mode engine
```

The URL is unchanged. This uses the existing search owner directly: both games
remain 500-only, with one admitted search, a 20-second wall deadline, a 12-second
CPU allowance and one numerical thread. The engine is loaded only on demand.
Keep real checks small while other local work is running. Engine failure remains
visible; there is no silent fallback to simulation. Use `--port 8091` for an
explicit alternative port.

The server binds only to IPv4 loopback, accepts only localhost/127.0.0.1 Host
headers, rejects foreign browser origins and has no debugger or web console.
Phone-sized review means a desktop browser viewport; the server is deliberately
unreachable from a physical phone over the LAN. Do not expose it through a public
tunnel. Automated browsers must additionally run with outbound networking blocked
at the operating-system boundary; background-download flags alone are insufficient.

The preview files live under `scripts/`, excluded from the production image and
wheel. The only frontend adaptation changes the accepted evidence source in the
simulated JavaScript response; the checked-in production script is unchanged and
still accepts only released-engine evidence. An unexpected source-gate change
fails this adapter explicitly. Engine mode serves the original script byte-for-byte.
Production pages have no preview routes, banner or polling script.

The focused regression is `python -m pytest -q -x tests/test_local_preview.py`.
It makes no engine searches. Existing API, installed/container and browser checks
remain necessary when publishing changes to the real application. This workflow
does not deploy automatically.
