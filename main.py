"""Klondike Solitaire - CSC200 Data Structures & Algorithms mid-term project.

Run:  python main.py            (new guaranteed-winnable game)
      python main.py --seed 7   (repeatable deal)
      python main.py --draw3    (start in draw-three mode)
"""
import sys

import ui


def main():
    args = sys.argv[1:]
    seed = None
    if "--seed" in args:
        idx = args.index("--seed") + 1
        if idx < len(args):
            seed = int(args[idx])
    ui.run(seed=seed, draw_count=3 if "--draw3" in args else 1)


if __name__ == "__main__":
    main()
