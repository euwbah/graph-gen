from ast import arg
import subprocess
from typing import Optional
from pyvis.network import Network
import argparse
import os
import json
import webbrowser
import websockets
import asyncio
import hashlib
import colorsys
from find_port import find_tinymist_preview_port


# ================= DEFAULT SETTINGS ======================

OUT_FILE = "graph.html"

CACHE_PATH = "graph-gen"
"""
Where to store cached graph data.
"""
if not os.path.exists(CACHE_PATH):
    os.makedirs(CACHE_PATH)

USE_CACHE = True
"""
Set to false to force regeneration of graph data.
"""

PROXY_WS_SERVER_PORT = 31339
"""
Change this if something else is using port 31339 on your machine.
"""

# ================= ADDITIONAL CONFIGS ======================

BACKGROUND_COLOR = "#1A1A1A"

FIGURE_COLORS = ("#6688ff", "#66aaaa", "#66aa88", "#22bb44", "#cc44cc", "#ee6688")
"""
A list of figure colors to cycle through. Each unique figure (kind, supplement) pair will have its
own color.
"""

QUESTION_COLOR = "#ee6600"

HEADING_COLOR = "#8866ff"


EXPLICIT_REF_EDGE_WEIGHT = 1
"""
How thick the edges should be for references by explicit @reference.
"""

IMPLICIT_EDGE_WEIGHT = 2
"""
How thick the edges should be for edges inferred by proximity (e.g. a definition written under a
heading).
"""

USE_CURVED_EDGES = False
"""
Whether edges are curved or straight.
"""

EDGE_LENGTH = 100 if USE_CURVED_EDGES else 140

IMPLICIT_EDGE_LENGTH_MULT = 0.4
"""
Edge length multiplier for inferred edges (e.g., a definition written under a heading).

Generally these edges should be shorter to keep related sections of the document closer together
(e.g., subheadings under a heading).
"""

EXPLICIT_REF_EDGE_LENGTH_MULT = 3
"""
Edge length multiplier for references by explicit @reference.

Generally these edges can be longer as references go across sections.
"""

SCALE_VALUE_INCOMING = True
"""
If True, the more times this node is referenced by other nodes, the larger it appears.
"""

SCALE_VALUE_OUTGOING = True
"""
If True, the more references this node makes to other nodes, the larger it appears.
"""

FONT_SIZE = 20
MAX_FONT_SIZE = 50


net = Network(
    directed=True,
    height="calc(100vh - 12px)",
    width="calc(100vw - 6px)",
    bgcolor=BACKGROUND_COLOR,
    font_color="white",
    filter_menu=True,
    select_menu=True)

net.options.interaction.hover = True
net.options.interaction.hoverConnectedEdges = True
net.options.interaction.multiselect = True
net.options.interaction.tooltipDelay = 200

net.show_buttons() # show graph config options

if USE_CURVED_EDGES:
    net.barnes_hut(
        gravity=-2100,
        spring_length=EDGE_LENGTH,
        spring_strength=0.09,
        damping=0.6,
        overlap=0.8
    )
else:
    # straight edges makes the springs stiffer. Compensate
    net.options.edges.smooth.enabled = False
    net.barnes_hut(
        gravity=-4000,
        spring_length=EDGE_LENGTH,
        spring_strength=0.035,
        damping=0.6,
        overlap=0.85
    )

net.options.physics.timestep = 0.35
net.options.physics.barnesHut.theta = 0.4
net.options.physics.barnesHut.centralGravity = 5

# ================= CMD ARGS ======================

parser = argparse.ArgumentParser(
    description="Show an interactive graph visualization of a Typst document's structure.\n"
    "In the main .typ document, make sure to include `#show: graph-gen-rules`\n"
    "To sync preview when double-clicking a node, open a typst preview first before running graph-gen.\n\n"
    "For more options, modify the configurations at the top of graph-gen.py.",
    formatter_class=argparse.RawTextHelpFormatter
)

parser.add_argument(
    "typst_doc_path",
    type=str,
    nargs=1,
    help="Path to the main .typ document to visualize."
)

parser.add_argument(
    "-p", "--port",
    type=int,
    nargs="?",
    default=PROXY_WS_SERVER_PORT,
    help=f"Port for the websocket proxy server (default: {PROXY_WS_SERVER_PORT}). Change if something else is using this port on your machine."
)

parser.add_argument(
    "-o", "--out",
    type=str,
    nargs="?",
    default=OUT_FILE,
    help=f"Output HTML file path (default: {OUT_FILE})."
)

parser.add_argument(
    "--no-cache",
    action="store_true",
    help="Do not use cached graph data; queries the typst document again.",
)

parser.add_argument(
    "-s", "--no-src-point",
    action="store_true",
    help="Set this flag to disable pointing to .typ source."
)

args = parser.parse_args()

TYPST_DOC = args.typst_doc_path[0]
PROXY_WS_SERVER_PORT = args.port
OUT_FILE = args.out
USE_CACHE = not args.no_cache
SRC_POINT = "true" if not args.no_src_point else "false"

# ================= QUERYING GRAPH ======================

cached = False

# Generate hash for typst_doc

sha256_hasher = hashlib.sha256()

with open(TYPST_DOC, "rb") as f:
    while chunk := f.read(8192):
        sha256_hasher.update(chunk)

typst_doc_hash = sha256_hasher.hexdigest()

cache_file_path = os.path.join(CACHE_PATH, f"graph-{typst_doc_hash}.json")

if USE_CACHE and os.path.exists(cache_file_path):
    print("Using cached graph data")
    try:
        with open(cache_file_path, "r") as file:
            cache = json.loads(file.read())
            nodes = cache["nodes"]
            edges = cache["edges"]
            print("Using cache")
            cached = True
    except Exception as e:
        print(f"Read cache failed: {e}")
        pass

if not cached:
    print("Generating graph data from typst document. This may take up to a minute for large documents.")
    try:
        nodes_json = subprocess.run(
            ["typst", "query", TYPST_DOC, "<graph-gen-nodes>", "--field", "value", "--one"],
            capture_output=True,
            text=True,
            check=True,
            encoding="utf-8")
        nodes: list[dict] = json.loads(nodes_json.stdout)

        edges_json = subprocess.run(
            ["typst", "query", TYPST_DOC, "<graph-gen-edges>", "--field", "value", "--one"],
            capture_output=True,
            text=True,
            check=True,
            encoding="utf-8")
        edges: list[tuple[str, str, str]] = json.loads(edges_json.stdout)

        with open(cache_file_path, "w") as file:
            json.dump({"nodes": nodes, "edges": edges}, fp=file)

    except subprocess.CalledProcessError as e:
        print("Error executing typst command:", e.stderr)
        print("Make sure you have included `#show: graph-gen-rules` in your main .typ document.\n________________________________")
        exit(1)

# print(nodes)
# print(edges)

# ================= GENERATING GRAPH ======================

def hex_to_hls(hex_color: str) -> tuple[float, float, float]:
    """
    Convert hex string to HLS tuple.
    """
    hex_color = hex_color.lstrip("#")
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    return colorsys.rgb_to_hls(r, g, b)

def hls_to_hex(h: float, l: float, s: float) -> str:
    """
    Convert HLS tuple to hex string.
    """
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return "#{:02x}{:02x}{:02x}".format(int(r * 255), int(g * 255), int(b * 255))

def saturate(hex_color: str, saturation: float) -> str:
    """
    Adjust saturation of hex string.

    `saturation` is a value in [-1, 1] which represents the relative saturation change from the
    current `hex_color`s saturation, clipped within [0, 1].
    """
    h, l, s = hex_to_hls(hex_color)
    s = max(0.0, min(1.0, s + saturation))
    return hls_to_hex(h, l, s)

def lighten(hex_color: str, lightness: float) -> str:
    """
    Adjust lightness of hex string.

    `lightness` is a value in [-1, 1] which represents the relative lightness change from the
    current `hex_color`s lightness, clipped within [0, 1].
    """
    h, l, s = hex_to_hls(hex_color)
    l = max(0.0, min(1.0, l + lightness))
    return hls_to_hex(h, l, s)

def hue_shift(hex_color: str, shift: float) -> str:
    """
    Adjust hue of hex string.

    `shift` is a value in [-1, 1] which represents the relative hue change from the
    current `hex_color`s hue, wrapped within [0, 1].
    """
    h, l, s = hex_to_hls(hex_color)
    h = (h + shift) % 1.0
    return hls_to_hex(h, l, s)


kind_supplement_idx = {}
"""
Mapping of figure (kind, supplement) to unique index for color assignment.
"""

node_values = {}

for node in nodes:
    id: str = node.get("id", "")
    title: str = node.get("human-readable", "")
    label: str = title
    level: int = int(node.get("level", 8))
    node_type: Optional[str] = node.get("type", None)
    pos: Optional[dict] = node.get("pos", None)
    ref_label: Optional[str] = node.get("label", None)

    if ref_label is not None:
        title += f"\n<{ref_label}>"

    shape = "dot"
    color = "#88aacc"
    match node_type:
        case "figure":
            shape = "dot"
            kind = node.get("kind", None)
            supplement = node.get("supplement", None)
            key = (kind, supplement)
            if key not in kind_supplement_idx:
                kind_supplement_idx[key] = len(kind_supplement_idx) % len(FIGURE_COLORS)
            color = FIGURE_COLORS[kind_supplement_idx[key]]
            title += f"\n{str(supplement).title()}"
        case "question":
            shape = "star"
            color = QUESTION_COLOR
            # Question human-readable string is fully qualified ID, but we don't want to clutter
            # with node labels (non-tooltip), so we only take the last two parts of the ID.
            label = "❓ " + " ".join(label.split(".")[-2:])
            title += "\nQuestion"
        case "heading":
            shape = "square"
            color = HEADING_COLOR
            title += "\nHeading"
            if level >= 2:
                title += f" (lv. {level})"
            if level <= 6:
                node_values[id] = [0, 50, 30, 15, 10, 6, 3][level]

    color_obj = {
        "background": saturate(color, -0.2),
        "border": lighten(color, 0.1),
        "highlight": {
            "background": color,
            "border": lighten(color, 0.2),
        },
        "hover": {
            "background": lighten(color, 0.2),
            "border": lighten(color, 0.3),
        }
    }

    net.add_node(
        id,
        label=label,
        title=title,
        level=level,
        shape=shape,
        color=color_obj,
        pos=pos,
        borderWidth=0,
        borderWidthSelected=3
    )

for edge in edges:
    src, dst, is_ref = edge
    if not is_ref:
        net.add_edge(
            src,
            dst,
            color="#ffffff88",
            width=IMPLICIT_EDGE_WEIGHT,
            length=EDGE_LENGTH * IMPLICIT_EDGE_LENGTH_MULT
        )
    else:
        net.add_edge(
            src,
            dst,
            width=EXPLICIT_REF_EDGE_WEIGHT,
            length=EDGE_LENGTH * EXPLICIT_REF_EDGE_LENGTH_MULT
        )

    if SCALE_VALUE_INCOMING:
        node_values[dst] = node_values.get(dst, 0) + 1
    if SCALE_VALUE_OUTGOING:
        node_values[src] = node_values.get(src, 0) + 1

for node in net.nodes:
    node_id = node["id"]
    # weight node size by number of neighbours
    node["value"] = node_values.get(node_id, 0) + 1
    node["mass"] = node["value"] ** 1.2
    node["font"]["size"] = min(MAX_FONT_SIZE, FONT_SIZE + node["value"] // (40 / (MAX_FONT_SIZE - FONT_SIZE)))

custom_js = """
<script type="text/javascript">
    window.ws = new WebSocket("ws://127.0.0.1:""" + str(PROXY_WS_SERVER_PORT) + """");


    network.on("doubleClick", function (params) {
        if (params.nodes.length > 0) {
            let nodeId = params.nodes[0];
            let node = nodes.get(nodeId);
            console.log("Node double-clicked:", node);

            let page_no = node.pos.page;
            let x = Number(node.pos.x.slice(0,-2)); // remove "pt" suffix
            let y = Number(node.pos.y.slice(0,-2)); // remove "pt" suffix

            if (ws.readyState == WebSocket.OPEN) {
                if (""" + SRC_POINT + """) {
                    ws.send("src-point " + JSON.stringify({
                        page_no, x, y
                    }));
                }
                ws.send(`outline-sync,${page_no} ${x} ${y}`);
            }
        }
    });
</script>
<style>
    html, body {
        margin: 0;
        padding: 0;
        background-color: """ + BACKGROUND_COLOR + """;
    }
    html {
        overflow-x: hidden;
    }
    canvas {
        outline: none;
        margin: 0;
        padding: 0;
        border: none;
    }
    #mynetwork {
        padding: 0;
        border: none;
        overflow: hidden;
        width: calc(100vw - 20px);
        height: calc(100vh - 71px);
    }
    div.card {
        border: none;
    }
    .vis-configuration-wrapper {
        filter: invert(1);
    }
    .card-header {
        background-color: #7788ff11;
        border: none;
        padding: 0 1em;
        margin-bottom: 0;
    }
    .form-select {
        background-color: #8888ff22;
        padding: 0;
    }
    div.card {
        background-color: """ + BACKGROUND_COLOR + """;
    }
    #loadingBar {
        background-color: rgba(200,200,200,0.05);
    }
    .ts-control {
        background-color: #00000088 !important;
        color: white;
    }
    .ts-dropdown {
        background-color: """ + BACKGROUND_COLOR + """aa;
        color: white;
    }
    .ts-dropdown .active, .ts-dropdown .option:hover {
        background-color: #4488ff88;
        color: white;
    }
    #loadingBar > .outerBorder {
        filter: invert(1) hue-rotate(180deg);
    }
    .btn-primary {
        background-color: #0d4e9a;
    }
</style>
"""
net_html = net.generate_html(OUT_FILE).replace("</body>", custom_js + "\n</body>")

with open(OUT_FILE, "w", encoding="utf-8") as file:
    file.write(net_html)

# ================= CREATE WS PROXY ========================

preview_port = find_tinymist_preview_port()

if preview_port is None:
    print("No open tinymist preview found. Preview sync feature deactivated. "
          "Run graph-gen.py after opening typst preview to activate preview sync.")

    webbrowser.open(OUT_FILE)
    exit(0)


print(f"Found tinymist preview on port {preview_port}. Enabling preview sync.")
proxy_uri = f"ws://127.0.0.1:{PROXY_WS_SERVER_PORT}"

async def forward_messages():
    async with websockets.serve(handle_client, "127.0.0.1", PROXY_WS_SERVER_PORT):

        webbrowser.open(OUT_FILE)

        await asyncio.Future()  # run forever

async def handle_client(websocket: websockets.ServerConnection):
    global preview_port
    preview_uri = f"ws://127.0.0.1:{preview_port}"
    spoof_origin_uri = f"http://127.0.0.1:{preview_port}"
    print(f"Client connected to proxy: {websocket.request.path}")

    while True:
        try:
            print(f"Connecting to {preview_uri}")
            async with websockets.connect(
                    preview_uri,
                    origin=websockets.Origin(spoof_origin_uri),
                    # Note: ping keepalive is seen as an unsupported message by tinymist preview websocket server.
                    ping_interval=None,
                    max_size=None
                    ) as preview_ws:

                print("Connected to tinymist preview websocket.")

                async def forward_to_preview():
                    async for message in websocket:
                        print(f"Forwarding message to preview: {message}")
                        await preview_ws.send(message)

                async def forward_to_client():
                    async for message in preview_ws:
                        if type(message) == bytes and message.startswith(bytes("diff", "utf-8")):
                            # suppress diff messages to client to reduce bandwidth
                            continue
                        print(f"Forwarding message to client: {message}")
                        await websocket.send(message)

                await asyncio.gather(forward_to_preview(), forward_to_client())
        except websockets.ConnectionClosed as e:
            print(f"Preview is closed. Press any key to reconnect.")
            input()
            preview_port = find_tinymist_preview_port()
            print(f"Found tinymist preview on port {preview_port}. Enabling preview sync.")
            preview_uri = f"ws://127.0.0.1:{preview_port}"
            spoof_origin_uri = f"http://127.0.0.1:{preview_port}"


asyncio.run(forward_messages())


