"""Download the EXACT cards from your Figma file "Solitaire Klondike".

Figma renders all 52 face-up cards plus the red card back, and this script
saves them into assets/cards/ - the game then uses them automatically.

One-time setup (1 minute):
  1. Figma -> your profile menu -> Settings -> Security -> Personal access tokens
     -> "Generate new token" (allow "File content: Read-only"). Copy the token.
  2. Run:   python get_figma_cards.py            (it will ask for the token)
     or:    set FIGMA_TOKEN=your_token   then   python get_figma_cards.py
Optional:   python get_figma_cards.py --scale 2   (sharper cards, 128x184 files)

No Figma token? Alternative: in Figma select the 52 cards + the card back, add an
Export setting (PNG, 1x) and press Export; put the PNGs in assets/cards/ (the
file names Figma gives them - e.g. "Queen of hearts.png" - are what the game expects).
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

FILE_KEY = "jKy6Kb07WrnTaw8Y7ivHp1"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "cards")
RANKS = {1: "Ace", 11: "Jack", 12: "Queen", 13: "King"}


def card_nodes():
    """{file name: Figma node id} for the 52 cards and the card back."""
    first_id = {"clubs": None, "diamonds": 73, "hearts": 138, "spades": 203}
    nodes = {}
    for suit, base in first_id.items():
        for rank in range(1, 14):
            if suit == "clubs":
                node = "2:4" if rank == 1 else f"2:{13 + 5 * (rank - 2)}"
            else:
                node = f"2:{base + 5 * (rank - 1)}"
            nodes[f"{RANKS.get(rank, rank)} of {suit}.png"] = node
    nodes["Card back — red ornamental.png"] = "13:206"
    return nodes


def get(url, token=None):
    req = urllib.request.Request(url, headers={"User-Agent": "solitaire-asset-fetch"})
    if token:
        req.add_header("X-Figma-Token", token)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    scale = 4
    if "--scale" in sys.argv:
        idx = sys.argv.index("--scale") + 1
        if idx < len(sys.argv):
            scale = max(1, min(4, int(sys.argv[idx])))
    token = os.environ.get("FIGMA_TOKEN") or input("Paste your Figma personal access token: ").strip()
    nodes = card_nodes()
    ids = ",".join(nodes.values())
    api = (f"https://api.figma.com/v1/images/{FILE_KEY}?ids="
           f"{urllib.parse.quote(ids, safe=',:')}&format=png&scale={scale}")
    try:
        urls = json.loads(get(api, token))["images"]
    except urllib.error.HTTPError as e:
        sys.exit(f"Figma said {e.code} {e.reason}. Check the token and that you can open the file.")
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, node in nodes.items():
        if not urls.get(node):
            print("  missing:", name)
            continue
        with open(os.path.join(OUT_DIR, name), "wb") as f:
            f.write(get(urls[node]))
        print("  saved", name)
    print(f"\nDone - {len(os.listdir(OUT_DIR))} files in {OUT_DIR}. Now run: python main.py")


if __name__ == "__main__":
    main()
