# Klondike Solitaire — CSC200 Mid-Term Project

Python 3 + PyQt5 (HiDPI responsive GUI, zero-blur vector cards + high-resolution royal court art).

## Run
```bash
cd solitaire
python main.py            # new guaranteed-winnable game (Draw 1)
python main.py --seed 7   # repeatable deal
python main.py --draw3    # start in Draw-3 mode
python -m unittest -v     # run all unit & solver tests
```

## Where Each Required Data Structure & Algorithm Is Used
| Structure / Algorithm | Used for | File |
|---|---|---|
| **Array / List** | 52-card deck & in-place Fisher-Yates shuffle | `card.py` |
| **Stack (LIFO)** | Face-down tableau cards, foundations, waste pile, undo/redo history | `stack.py`, `game.py` |
| **Queue (FIFO)** | Stockpile (draw 1 or 3, recycle preserves exact draw order) | `queue_ds.py`, `game.py` |
| **Singly Linked List** | Face-up run of each tableau pile (`O(1)` `split_at` & `extend` run splicing) | `linked_list.py`, `game.py` |
| **HashMap / Dictionary** | `Game.location` (card → pile), `Game.card_states` (card → face-up), `Game.foundations` (suit → Stack), solver transposition table | `game.py`, `solver.py` |
| **Priority Queue + Binary Search** | **Rewind to Winnable** — Best-First Klondike solver + binary search over `undo_stack` to jump back to the last winnable turn | `solver.py`, `game.py` |

## Highlights & Controls
- **Fully Maximizable / Fullscreen (`F11`) HiDPI Board**: Resolution-independent cubic-Bézier suit glyphs + high-resolution royal court artwork (`460×740`) — crystal clear at any window size or 4K fullscreen.
- **4 Luxury Casino Themes (`T`)**: *Royal Emerald*, *Midnight Sapphire*, *Burgundy Royale*, and *Obsidian Lounge*, each with matched ornamental card backs.
- **Rewind to Winnable (`R`)**: Stuck with no moves left? Click **Rewind to Winnable** to backtrack through your undo stack to the most recent turn from which the game is still winnable, highlighting the winning move forward.
- **Auto-Finish**: Appears automatically once all cards are face-up and stock/waste are clear, flying the remaining cards straight into the foundations.
- **Shortcuts**: Drag cards/runs · Double-click or Right-click to send to foundation · Click stock (or `Space`) to draw · `Ctrl+Z` Undo · `Ctrl+Y` Redo · `H` Hint · `R` Rewind to Winnable · `N` New Game · `T` Theme · `F11` Fullscreen.
