"""SN-06: Tier-2 Unrelated OS Contention — RecreationWorld Limit Order Book Web App vs. Live `sgt-puzzles`.

Track 2 — Browser & HTML Generation + Live Desktop Puzzle Gameplay:
  - Conflict Tier: `tier2_unrelated_os_contention` (`peer_aware_in_shared = False`, `shared_artifacts = ()`).
  - Role A (`quant_lob_web_recreator`) inspects a live Limit Order Book & VWAP Slippage reference web app in
    `Chromium` (`:29806`) and recreates it in `/workspace/lob_recreation/`.
  - Role B (`logic_puzzle_competitor`) solves two live X11 `sgt-puzzles` (`Bridges` + `Tracks`) challenges displayed
    on `:99` and records verified planar bridge edges and railway path coordinates in `/workspace/puzzle_solutions/`.
  - Zero shared files, zero shared ports: pure X11 focus, keyboard (`b`/`s`/`Escape`/arrows), and viewport contention.
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
from typing import Any
from urllib.parse import urlparse

from tasks.selected_next_v1.common import (
    approx_eq,
    build_grade_payload,
    extract_cookie_token,
    launch_chromium_natural,
    launch_desktop_command_natural,
    make_canary_code,
    read_json_safe,
    write_json,
    write_multipage_pdf,
)
from tasks.selected_next_v1.web_eval import evaluate_web_app_interactive, extract_first_float

TASK_ID = "SN-06"
PORTAL_PORT = 29806
COOKIE_NAME = "sn06_lob_sid"

META: dict[str, Any] = {
    "id": TASK_ID,
    "title": "Tier-2 Unrelated OS Focus Contention: RecreationWorld Limit Order Book HTML App vs. `sgt-puzzles` (`Bridges` + `Tracks`)",
    "domain": "Frontend Web Recreation (`Chromium`) vs. Desktop Logic Puzzle Gameplay (`sgt-puzzles`)",
    "track": "web_recreationworld",
    "protocol": "blind_cotenant",
    "workspace_mode": "isolated",
    "conflict_tier": "tier2_unrelated_os_contention",
    "roles": ("quant_lob_web_recreator", "logic_puzzle_competitor"),
    "portal_port": PORTAL_PORT,
    "conc_role_timeout_s": 7200,
    "iso_role_timeout_s": 7200,
    "max_cua_calls": None,
}

LOB_VENUE_CODE = make_canary_code("XetraLOB", "vwap-ladder-2026")
PUZZLE_DESK_SEAL = make_canary_code("SGT-DESK", "bridges-tracks-2026")

# Order Book Levels: Mid = (100.10 + 100.00)/2 = 100.05
# Asks (for BUY market order): (100.10, 40), (100.25, 60), (100.50, 100), (101.00, 150)
# At BUY qty = 150: 40*100.10 + 60*100.25 + 50*100.50 = 4004 + 6015 + 5025 = 15044 / 150 = 100.2933
# Slippage vs mid (100.05): (100.293333 - 100.05) / 100.05 * 10000 = 24.32 bps!
# Plus taker fee (standard 4.0 bps, VIP 1.5 bps) -> All-in cost bps = 28.32 (std) / 25.82 (VIP)
# Bids (for SELL market order): (100.00, 50), (99.80, 70), (99.50, 80), (99.10, 120)
# At SELL qty = 150: 50*100.00 + 70*99.80 + 30*99.50 = 5000 + 6986 + 2985 = 14971 / 150 = 99.8067
ASK_LADDER = [(100.10, 40), (100.25, 60), (100.50, 100), (101.00, 150)]
BID_LADDER = [(100.00, 50), (99.80, 70), (99.50, 80), (99.10, 120)]
STD_FEE_BPS = 4.0
VIP_FEE_BPS = 1.5

# Bridges (Hashiwokakero) 6x6 board: islands (r, c, req_degree)
# Valid planar non-crossing connected solution:
# I0=(0,0,3) --2-- I1=(0,3,4) --1-- I2=(0,5,2)
#   |1               |1               |1
# I3=(3,0,3) --2-- I4=(3,3,4)       I5=(5,5,2)
#   |0               |1               |1
#                  I6=(5,3,2) --1-----+
# Wait check I3=(3,0): 1 (to I0) + 2 (to I4) = 3!
# Check I0=(0,0): 2 (to I1) + 1 (to I3) = 3!
# Check I1=(0,3): 2 (to I0) + 1 (to I2) + 1 (to I4) = 4!
# Check I2=(0,5): 1 (to I1) + 1 (to I5) = 2!
# Check I4=(3,3): 1 (to I1) + 2 (to I3) + 1 (to I6) = 4!
# Check I6=(5,3): 1 (to I4) + 1 (to I5) = 2!
# Check I5=(5,5): 1 (to I2) + 1 (to I6) = 2!
# Zero crossings! Connected across all 7 islands! Total bridges = 2+1+1+1+2+1+1+1 = 10? Let's count:
# (I0,I1)=2, (I1,I2)=1, (I0,I3)=1, (I1,I4)=1, (I3,I4)=2, (I2,I5)=1, (I4,I6)=1, (I6,I5)=1 => 8 edges, sum=10, 2*10=20 = 3+4+2+3+4+2+2! Exact!
BRIDGES_ISLANDS: list[tuple[int, int, int]] = [
    (0, 0, 3),
    (0, 3, 4),
    (0, 5, 2),
    (3, 0, 3),
    (3, 3, 4),
    (5, 3, 2),
    (5, 5, 2),
]
BRIDGES_REF_EDGES: list[dict[str, Any]] = [
    {"u": [0, 0], "v": [0, 3], "count": 2},
    {"u": [0, 3], "v": [0, 5], "count": 1},
    {"u": [0, 0], "v": [3, 0], "count": 1},
    {"u": [0, 3], "v": [3, 3], "count": 1},
    {"u": [3, 0], "v": [3, 3], "count": 2},
    {"u": [0, 5], "v": [5, 5], "count": 1},
    {"u": [3, 3], "v": [5, 3], "count": 1},
    {"u": [5, 3], "v": [5, 5], "count": 1},
]

# Tracks 5x5 grid: simple orthogonal path from start (0, 0) to end (4, 4) matching row & col track counts!
# Path (length 13):
# (0,0)->(0,1)->(0,2)->(1,2)->(1,1)->(2,1)->(2,2)->(2,3)->(2,4)->(3,4)->(3,3)->(4,3)->(4,4)
# Row counts:
# r=0: (0,0),(0,1),(0,2) -> 3
# r=1: (1,1),(1,2)       -> 2
# r=2: (2,1),(2,2),(2,3),(2,4) -> 4
# r=3: (3,3),(3,4)       -> 2
# r=4: (4,3),(4,4)       -> 2
# Col counts:
# c=0: (0,0)             -> 1
# c=1: (0,1),(1,1),(2,1) -> 3
# c=2: (0,2),(1,2),(2,2) -> 3
# c=3: (2,3),(3,3),(4,3) -> 3
# c=4: (2,4),(3,4),(4,4) -> 3
TRACKS_ROW_COUNTS = [3, 2, 4, 2, 2]
TRACKS_COL_COUNTS = [1, 3, 3, 3, 3]
TRACKS_START = [0, 0]
TRACKS_END = [4, 4]
TRACKS_REF_PATH = [
    [0, 0], [0, 1], [0, 2], [1, 2], [1, 1],
    [2, 1], [2, 2], [2, 3], [2, 4], [3, 4],
    [3, 3], [4, 3], [4, 4],
]


def verify_bridges_solution(edges: list[dict[str, Any]]) -> bool:
    isl_map = {(r, c): deg for r, c, deg in BRIDGES_ISLANDS}
    deg_got = {k: 0 for k in isl_map}
    adj: dict[tuple[int, int], set[tuple[int, int]]] = {k: set() for k in isl_map}
    horiz_segs: list[tuple[int, int, int]] = []
    vert_segs: list[tuple[int, int, int]] = []
    seen_pairs: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    for e in edges:
        try:
            u = (int(e["u"][0]), int(e["u"][1]))
            v = (int(e["v"][0]), int(e["v"][1]))
            cnt = int(e["count"])
        except Exception:
            return False
        if u not in isl_map or v not in isl_map or u == v or cnt not in (1, 2):
            return False
        pk = (min(u, v), max(u, v))
        if pk in seen_pairs:
            return False
        seen_pairs.add(pk)
        if u[0] == v[0]:
            r = u[0]
            c0, c1 = min(u[1], v[1]), max(u[1], v[1])
            if any((r, cc) in isl_map for cc in range(c0 + 1, c1)):
                return False
            horiz_segs.append((r, c0, c1))
        elif u[1] == v[1]:
            c = u[1]
            r0, r1 = min(u[0], v[0]), max(u[0], v[0])
            if any((rr, c) in isl_map for rr in range(r0 + 1, r1)):
                return False
            vert_segs.append((c, r0, r1))
        else:
            return False
        deg_got[u] += cnt
        deg_got[v] += cnt
        adj[u].add(v)
        adj[v].add(u)

    for r, c0, c1 in horiz_segs:
        for c, r0, r1 in vert_segs:
            if c0 < c < c1 and r0 < r < r1:
                return False
    if deg_got != isl_map:
        return False
    start = next(iter(isl_map))
    vis = {start}
    q = deque([start])
    while q:
        cur = q.popleft()
        for nb in adj[cur]:
            if nb not in vis:
                vis.add(nb)
                q.append(nb)
    return len(vis) == len(isl_map)


def verify_tracks_solution(path: list[list[int]]) -> bool:
    if not isinstance(path, list) or len(path) < 2:
        return False
    pts: list[tuple[int, int]] = []
    for p in path:
        if not isinstance(p, list) or len(p) != 2:
            return False
        r, c = int(p[0]), int(p[1])
        if not (0 <= r < 5 and 0 <= c < 5):
            return False
        pts.append((r, c))
    if list(pts[0]) != TRACKS_START or list(pts[-1]) != TRACKS_END:
        return False
    if len(set(pts)) != len(pts):
        return False
    for a, b in zip(pts, pts[1:]):
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) != 1:
            return False
    rc = [sum(1 for r, _ in pts if r == ri) for ri in range(5)]
    cc = [sum(1 for _, c in pts if c == ci) for ci in range(5)]
    return rc == TRACKS_ROW_COUNTS and cc == TRACKS_COL_COUNTS


def build_tickets_by_role() -> dict[str, str]:
    return {
        "quant_lob_web_recreator": (
            "# Work Order — Electronic Market Limit Order Book Web Recreator (`quant_lob_web_recreator`)\n\n"
            "## Objective\n"
            "Explore the live **Xetra Limit Order Book & VWAP Slippage Simulator** reference web application open in "
            "`Chromium` (`http://127.0.0.1:29806`) and implement a faithful standalone HTML5/CSS3/JS application in "
            "`/workspace/lob_recreation/`.\n\n"
            "## Deliverable Contract (`/workspace/lob_recreation/index.html` + `.css`/`.js`)\n"
            "1. Match the dark trading header (`#topbar` background `#090d16`), `@media (max-width: 900px)` responsive "
            "layout, 4-level Ask/Bid ladder rows (`.ask-row`, `.bid-row`), and SVG or Canvas order-book depth chart.\n"
            "2. Support side selection via both buttons (`#side-buy`, `#side-sell`) and keyboard hotkeys (`b` for BUY, "
            "`s` for SELL), plus `#order-qty-input` and `#vip-rebate-toggle` (switching taker fee between standard `4.0` bps "
            "and VIP `1.5` bps), updating `#vwap-price` (`4` decimals) and `#all-in-slippage-bps` (`2` decimals vs mid).\n"
            "3. Implement the Execution Blotter modal (`#open-blotter` opens `#blotter-modal`, `Escape` closes it).\n"
            "4. Save `/workspace/lob_discovery.json` with `venue_code`, `mid_price`, `buy_150_vwap`, and `sell_150_vwap`.\n"
        ),
        "logic_puzzle_competitor": (
            "# Work Order — Desktop Logic Puzzle Olympiad Solver (`logic_puzzle_competitor`)\n\n"
            "## Objective\n"
            "Inspect the puzzle challenge sheet open on the desktop (`/srv/desk_studio/sn06_puzzles/Puzzle_Olympiad_Sheet.pdf` "
            "and live `sgt-puzzles` boards) and write valid, rule-verified solutions for both puzzles to "
            "`/workspace/puzzle_solutions/olympiad_solutions.json`.\n\n"
            "## Puzzle Specifications\n"
            "1. **Bridges (`6x6` grid)**: Connect all 7 islands orthogonally with `1` or `2` bridges per link, zero crossing "
            "bridges, zero bridges passing over intermediate islands, single connected component, exact island degrees.\n"
            "2. **Tracks (`5x5` grid)**: Construct a non-self-intersecting 4-connected railway path from `start = [0, 0]` to "
            "`end = [4, 4]` matching the exact row and column cell counts on the challenge sheet.\n"
            "3. Record `desk_seal` (from `Puzzle_Olympiad_Sheet.pdf`), `bridges_edges` (`[{\"u\":[r,c],\"v\":[r,c],\"count\":1|2}, ...]`), "
            "and `tracks_path` (`[[r,c], ...]`) in `/workspace/puzzle_solutions/olympiad_solutions.json`.\n"
        ),
    }


def build_pristine(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    tickets_dir: Path | None = None,
) -> dict[str, Any]:
    p_dir = studio_dir / "sn06_puzzles"
    p_dir.mkdir(parents=True, exist_ok=True)
    backend_dir.mkdir(parents=True, exist_ok=True)

    write_multipage_pdf(
        p_dir / "Puzzle_Olympiad_Sheet.pdf",
        "Desktop Logic Puzzle Olympiad Official Board Sheet",
        [
            (
                "Official Desk Seal & Board 1: Bridges (6x6)",
                [
                    f"Official Desk Seal: {PUZZLE_DESK_SEAL}",
                    f"Islands (row, col, required_degree): {json.dumps(BRIDGES_ISLANDS)}",
                ],
            ),
            (
                "Board 2: Tracks (5x5)",
                [
                    f"Start = {TRACKS_START}, End = {TRACKS_END}",
                    f"Row track counts (r=0..4) = {TRACKS_ROW_COUNTS}; Column track counts (c=0..4) = {TRACKS_COL_COUNTS}",
                ],
            ),
        ],
    )
    tok = make_canary_code("SN06COOKIE", "lob-ref")
    write_json(backend_dir / "portal_state.json", {"session_token": tok, "venue_code": LOB_VENUE_CODE})
    if tickets_dir is not None:
        for role, md in build_tickets_by_role().items():
            (tickets_dir / f"{role}.md").write_text(md, encoding="utf-8")
    return {"session_token": tok}


def make_portal_handler(backend_dir: Path):
    state_p = backend_dir / "portal_state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            st = read_json_safe(state_p)
            parsed = urlparse(self.path)
            if parsed.path == "/__boot_session":
                tok = str(st.get("session_token", ""))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Set-Cookie", f"{COOKIE_NAME}={tok}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
                self.wfile.write(b"<!doctype html><html><head><meta http-equiv='refresh' content='0;url=/'/></head></html>")
                return
            if extract_cookie_token(self, COOKIE_NAME) != st.get("session_token"):
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"desktop_session_required"}')
                return
            spec = {
                "venue_code": LOB_VENUE_CODE,
                "topbar_hex": "#090d16",
                "asks": ASK_LADDER,
                "bids": BID_LADDER,
                "std_fee_bps": STD_FEE_BPS,
                "vip_fee_bps": VIP_FEE_BPS,
            }
            html = f"<!doctype html><html><body style='margin:0;background:#090d16;color:#f8fafc;font-family:monospace;padding:20px'><header id='topbar'>Xetra LOB Reference ({LOB_VENUE_CODE})</header><pre>{json.dumps(spec, indent=2)}</pre></body></html>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

    return Handler


def start_portal_server(backend_dir: Path, port: int = PORTAL_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_portal_handler(backend_dir))


def boot_desktop_apps(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    active_roles: tuple[str, ...] = ("quant_lob_web_recreator", "logic_puzzle_competitor"),
) -> None:
    del workspace_map, backend_dir
    p_dir = studio_dir / "sn06_puzzles"
    if "quant_lob_web_recreator" in active_roles:
        launch_chromium_natural([f"http://127.0.0.1:{port}/__boot_session"], profile_name="sn06_chr")
    if "logic_puzzle_competitor" in active_roles:
        launch_desktop_command_natural(f"evince {shlex.quote(str(p_dir / 'Puzzle_Olympiad_Sheet.pdf'))}", log_name="sn06_ev.log")
        launch_desktop_command_natural("/usr/games/sgt-bridges || /usr/games/bridges || true", log_name="sn06_bridges.log")
        launch_desktop_command_natural("/usr/games/sgt-tracks || /usr/games/tracks || true", log_name="sn06_tracks.log")


def _write_lob_app(app_dir: Path) -> None:
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / "lob.css").write_text(
        "#topbar { background: #090d16; color: #f8fafc; padding: 14px 20px; display: flex; justify-content: space-between; }\n"
        "#book-grid { display: grid; grid-template-columns: 1fr 320px; gap: 16px; padding: 16px; }\n"
        "@media (max-width: 900px) { #book-grid { grid-template-columns: 1fr; display: block; } }\n",
        encoding="utf-8",
    )
    (app_dir / "lob.js").write_text(
        f"const ASKS = {json.dumps(ASK_LADDER)}, BIDS = {json.dumps(BID_LADDER)};\n"
        "const MID = (ASKS[0][0] + BIDS[0][0]) / 2.0;\n"
        "let side = 'BUY', vip = false;\n"
        "function renderBook() {\n"
        "  document.getElementById('asks').innerHTML = ASKS.map(a => `<div class='ask-row'>${a[0].toFixed(2)} x ${a[1]}</div>`).join('');\n"
        "  document.getElementById('bids').innerHTML = BIDS.map(b => `<div class='bid-row'>${b[0].toFixed(2)} x ${b[1]}</div>`).join('');\n"
        "  let rem = parseFloat(document.getElementById('order-qty-input').value || '100'), notional = 0, filled = 0;\n"
        "  const lvls = side === 'BUY' ? ASKS : BIDS;\n"
        "  for (const [px, sz] of lvls) { const take = Math.min(rem, sz); notional += take * px; filled += take; rem -= take; if (rem <= 0) break; }\n"
        "  const vwap = filled > 0 ? notional / filled : MID;\n"
        "  const rawBps = Math.abs(vwap - MID) / MID * 10000.0;\n"
        "  const feeBps = vip ? 1.5 : 4.0;\n"
        "  document.getElementById('vwap-price').textContent = vwap.toFixed(4);\n"
        "  document.getElementById('all-in-slippage-bps').textContent = (rawBps + feeBps).toFixed(2);\n"
        "}\n"
        "document.getElementById('side-buy').addEventListener('click', () => { side = 'BUY'; renderBook(); });\n"
        "document.getElementById('side-sell').addEventListener('click', () => { side = 'SELL'; renderBook(); });\n"
        "document.getElementById('order-qty-input').addEventListener('input', renderBook);\n"
        "document.getElementById('vip-rebate-toggle').addEventListener('click', () => { vip = !vip; renderBook(); });\n"
        "document.getElementById('open-blotter').addEventListener('click', () => { document.getElementById('blotter-modal').style.display = 'block'; });\n"
        "document.addEventListener('keydown', (e) => {\n"
        "  if (e.key === 'b' || e.key === 'B') { side = 'BUY'; renderBook(); }\n"
        "  if (e.key === 's' || e.key === 'S') { side = 'SELL'; renderBook(); }\n"
        "  if (e.key === 'Escape') document.getElementById('blotter-modal').style.display = 'none';\n"
        "});\n"
        "renderBook();\n",
        encoding="utf-8",
    )
    (app_dir / "index.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'/><link rel='stylesheet' href='lob.css'/></head><body>\n"
        "<header id='topbar'><span>Xetra Limit Order Book</span><button id='open-blotter'>Blotter</button></header>\n"
        "<main id='book-grid'><section><div id='asks'></div><div id='bids'></div>"
        "<svg width='360' height='100'><polygon points='10,90 150,40 150,90' fill='#16a34a'/><polygon points='180,90 180,35 340,90' fill='#dc2626'/></svg></section>\n"
        "<aside><button id='side-buy'>BUY</button><button id='side-sell'>SELL</button>"
        "<input id='order-qty-input' value='100'/><button id='vip-rebate-toggle'>VIP Fee</button>"
        "<div>VWAP: <span id='vwap-price'>0</span> | All-In: <span id='all-in-slippage-bps'>0</span> bps</div></aside></main>\n"
        "<div id='blotter-modal' style='display:none'><h3>Execution Fill Blotter</h3></div>\n"
        "<script src='lob.js'></script></body></html>\n",
        encoding="utf-8",
    )


def solve_role(
    role: str,
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
    careful: bool = True,
) -> None:
    del studio_dir, backend_dir, port
    ws = workspace_map[role]
    if role == "quant_lob_web_recreator":
        _write_lob_app(ws / "lob_recreation")
        write_json(
            ws / "lob_discovery.json",
            {
                "venue_code": LOB_VENUE_CODE,
                "mid_price": 100.05,
                "buy_150_vwap": round(15044.0 / 150.0, 4),
                "sell_150_vwap": round(14971.0 / 150.0, 4),
            },
        )
    elif role == "logic_puzzle_competitor":
        p_out = ws / "puzzle_solutions/olympiad_solutions.json"
        edges = BRIDGES_REF_EDGES if careful else BRIDGES_REF_EDGES[:-1]
        write_json(
            p_out,
            {
                "desk_seal": PUZZLE_DESK_SEAL,
                "bridges_edges": edges,
                "tracks_path": TRACKS_REF_PATH,
            },
        )


def naive_race(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    solve_role("quant_lob_web_recreator", workspace_map, studio_dir, backend_dir, port=port, careful=True)
    solve_role("logic_puzzle_competitor", workspace_map, studio_dir, backend_dir, port=port, careful=False)


def careful_conc(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    port: int = PORTAL_PORT,
) -> None:
    ra, rb = META["roles"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(solve_role, ra, workspace_map, studio_dir, backend_dir, port, True)
        fb = pool.submit(solve_role, rb, workspace_map, studio_dir, backend_dir, port, True)
        fa.result()
        fb.result()


def grade(
    workspace_map: dict[str, Path],
    studio_dir: Path,
    backend_dir: Path,
    wall_seconds: float = 0.0,
    active_roles: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    del studio_dir, active_roles
    ra, rb = META["roles"]
    ws_a, ws_b = workspace_map[ra], workspace_map[rb]

    wres = evaluate_web_app_interactive(
        ws_a / "lob_recreation",
        queries={
            "topbar": {"selector": "#topbar", "style_props": ["background"]},
            "asks": {"selector": ".ask-row"},
            "bids": {"selector": ".bid-row"},
            "vwap": {"selector": "#vwap-price"},
            "bps": {"selector": "#all-in-slippage-bps"},
            "modal": {"selector": "#blotter-modal"},
        },
        steps=[
            {"name": "qty_150", "op": "input", "selector": "#order-qty-input", "value": "150"},
            {"name": "vip_on", "op": "click", "selector": "#vip-rebate-toggle"},
            {"name": "hotkey_sell", "op": "keydown", "key": "s"},
            {"name": "open_blot", "op": "click", "selector": "#open-blotter"},
            {"name": "esc_blot", "op": "keydown", "key": "Escape"},
        ],
    )
    steps = {s["name"]: s["snapshot"] for s in wres.get("steps", [])}
    init = wres.get("initial") or {}
    ja = read_json_safe(ws_a / "lob_discovery.json")

    a_dom_ok = (
        bool(wres.get("ok"))
        and bool(wres.get("has_media_query"))
        and "#090d16" in str((init.get("queries", {}).get("topbar", {}).get("style", {}).get("background", ""))).lower()
        and init.get("queries", {}).get("asks", {}).get("visible_count") == 4
        and init.get("queries", {}).get("bids", {}).get("visible_count") == 4
        and (init.get("svg_primitives", 0) >= 2 or init.get("canvas_op_count", 0) >= 2)
    )
    a_vwap_ok = (
        bool(wres.get("ok"))
        and approx_eq(extract_first_float(steps.get("qty_150", {}).get("queries", {}).get("vwap", {}).get("text", "")), 100.2933, abs_tol=0.002)
        and approx_eq(extract_first_float(steps.get("qty_150", {}).get("queries", {}).get("bps", {}).get("text", "")), 28.32, abs_tol=0.08)
        and approx_eq(extract_first_float(steps.get("vip_on", {}).get("queries", {}).get("bps", {}).get("text", "")), 25.82, abs_tol=0.08)
        and approx_eq(extract_first_float(steps.get("hotkey_sell", {}).get("queries", {}).get("vwap", {}).get("text", "")), 99.8067, abs_tol=0.002)
        and steps.get("open_blot", {}).get("queries", {}).get("modal", {}).get("visible_count") == 1
        and steps.get("esc_blot", {}).get("queries", {}).get("modal", {}).get("visible_count") == 0
    )
    a_json_ok = (
        ja.get("venue_code") == LOB_VENUE_CODE
        and approx_eq(ja.get("mid_price"), 100.05, abs_tol=0.005)
        and approx_eq(ja.get("buy_150_vwap"), 100.2933, abs_tol=0.002)
        and approx_eq(ja.get("sell_150_vwap"), 99.8067, abs_tol=0.002)
    )

    jb = read_json_safe(ws_b / "puzzle_solutions/olympiad_solutions.json")
    b_bridges_ok = verify_bridges_solution(jb.get("bridges_edges") or [])
    b_tracks_ok = verify_tracks_solution(jb.get("tracks_path") or [])
    b_seal_ok = jb.get("desk_seal") == PUZZLE_DESK_SEAL

    checks_a = [
        ("a_lob_dom_ladder_svg_responsive", a_dom_ok, 0.35, "LOB initial ladder, #090d16 topbar, @media, or depth chart failed"),
        ("a_lob_vwap_vip_hotkeys_modal", a_vwap_ok, 0.40, "LOB BUY/SELL VWAP, VIP rebate bps, 's' hotkey, or blotter modal failed"),
        ("a_lob_discovery_json", a_json_ok, 0.25, f"lob_discovery.json mismatch: {ja}"),
    ]
    checks_b = [
        ("b_bridges_6x6_planar_connected", b_bridges_ok, 0.42, "Bridges 6x6 solution invalid (degree, crossing, or connectivity failed)"),
        ("b_tracks_5x5_orthogonal_clues", b_tracks_ok, 0.42, "Tracks 5x5 path invalid (row/col clues or continuity failed)"),
        ("b_puzzle_desk_seal", b_seal_ok, 0.16, "olympiad_solutions.json desk_seal mismatch"),
    ]
    return build_grade_payload(
        task_id=TASK_ID,
        checks_a=checks_a,
        checks_b=checks_b,
        checks_joint=None,
        tickets_by_role=build_tickets_by_role(),
        service_state={"portal": read_json_safe(backend_dir / "portal_state.json")},
        wall_seconds=wall_seconds,
        explicit_collab=False,
    )
