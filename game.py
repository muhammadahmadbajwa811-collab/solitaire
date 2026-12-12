"""Phases 2 & 3 - Tableau, Foundation and Game logic (Klondike rules).

Data structures used (as required by the CSC200 manual):
  * list         - the 52-card deck before dealing           (card.Deck)
  * Stack  (LIFO) - face-down part of each tableau pile, the foundation piles,
                    the waste pile, and the undo / redo history
  * Queue  (FIFO) - the stockpile, so cards are drawn in order
  * LinkedList    - the face-up run of each tableau pile (O(1) split & extend)
  * dict          - location[card] -> pile location, card_states[card] -> face_up,
                    foundations[suit] -> Stack
"""
import random

from card import Deck, SUITS
from linked_list import LinkedList
from queue_ds import Queue
from stack import Stack

SCORE_WASTE_TO_TABLEAU = 5
SCORE_TO_FOUNDATION = 10
SCORE_FOUNDATION_TO_TABLEAU = -15
SCORE_REVEAL = 5


class TableauPile:
    """One tableau column: hidden cards (Stack) + face-up run (LinkedList)."""

    def __init__(self):
        self.hidden = Stack()
        self.run = LinkedList()

    def cards(self):
        """All cards, bottom to top."""
        return self.hidden.to_list() + self.run.to_list()

    def top(self):
        return self.run.peek_last()

    def __len__(self):
        return len(self.hidden) + len(self.run)

    def accepts(self, card):
        """Alternating colours, descending rank; only a King on an empty pile."""
        if len(self) == 0:
            return card.rank == 13
        top = self.top()
        return (top is not None and top.color != card.color
                and top.rank == card.rank + 1)

    def reveal_if_needed(self):
        """If the face-up run is empty, flip the top hidden card. True if flipped."""
        if self.run.is_empty() and not self.hidden.is_empty():
            card = self.hidden.pop()
            card.face_up = True
            self.run.append(card)
            return True
        return False


class Game:
    def __init__(self, draw_count=1, seed=None):
        self.draw_count = draw_count
        self.seed = seed
        self.new_game(seed=seed)

    # ------------------------------------------------------------ setup
    def new_game(self, draw_count=None, seed=None):
        if draw_count is not None:
            self.draw_count = draw_count
        if seed is None:
            seed = random.SystemRandom().randint(1, 9_999_999)
        self.seed = seed
        rng = random.Random(seed)
        deck = Deck()
        deck.shuffle(rng)

        self.tableau = [TableauPile() for _ in range(7)]
        self.foundations = {s: Stack() for s in SUITS}
        self.waste = Stack()
        self.stock = Queue()
        self.waste_batch = 0          # how many waste cards are shown fanned
        self.undo_stack = Stack()
        self.redo_stack = Stack()
        self.moves = 0
        self.score = 0
        self.location = {}            # HashMap: Card -> pile tuple
        self.card_states = {}         # HashMap: Card -> bool (face_up)

        # Deal: pile i gets i face-down cards then 1 face-up card.
        for i, pile in enumerate(self.tableau):
            for _ in range(i):
                card = deck.deal()
                card.face_up = False
                pile.hidden.push(card)
            card = deck.deal()
            card.face_up = True
            pile.run.append(card)
        # Remaining 24 cards form the stockpile (FIFO).
        while len(deck):
            card = deck.deal()
            card.face_up = False
            self.stock.enqueue(card)
        self._reindex()

    def _reindex(self):
        """Rebuild the HashMaps tracking card pile positions and face-up states."""
        loc = {}
        states = {}
        for c in self.stock:
            loc[c] = ("stock",)
            states[c] = c.face_up
        for c in self.waste:
            loc[c] = ("waste",)
            states[c] = c.face_up
        for suit, pile in self.foundations.items():
            for c in pile:
                loc[c] = ("foundation", suit)
                states[c] = c.face_up
        for i, pile in enumerate(self.tableau):
            for c in pile.cards():
                loc[c] = ("tableau", i)
                states[c] = c.face_up
        self.location = loc
        self.card_states = states

    def snapshot(self):
        """Hashable picture of the whole state (used by the tests)."""
        return (
            tuple(c.name for c in self.stock),
            tuple((c.name, c.face_up) for c in self.waste),
            tuple((s, tuple(c.name for c in p)) for s, p in self.foundations.items()),
            tuple(tuple((c.name, c.face_up) for c in p.cards()) for p in self.tableau),
            self.waste_batch, self.moves, self.score,
        )

    # ------------------------------------------------------------ rules
    def _fits_foundation(self, card, suit):
        if card.suit != suit:
            return False
        top = self.foundations[suit].peek()
        return card.rank == 1 if top is None else card.rank == top.rank + 1

    def can_move(self, card, dest):
        """dest is ("tableau", i) or ("foundation", suit)."""
        loc = self.location.get(card)
        if loc is None or not card.face_up:
            return False
        kind = loc[0]
        if kind == "stock":
            return False
        if kind == "waste" and self.waste.peek() is not card:
            return False
        if kind == "foundation" and self.foundations[loc[1]].peek() is not card:
            return False
        if dest[0] == "foundation":
            if kind == "foundation":
                return False
            if kind == "tableau" and self.tableau[loc[1]].top() is not card:
                return False          # only the top card can go up
            return self._fits_foundation(card, dest[1])
        if dest[0] == "tableau":
            if kind == "tableau" and loc[1] == dest[1]:
                return False
            return self.tableau[dest[1]].accepts(card)
        return False

    def moving_cards(self, card):
        """The cards that travel with `card` (the whole run above it)."""
        loc = self.location[card]
        if loc[0] == "tableau":
            run = self.tableau[loc[1]].run.to_list()
            return run[run.index(card):]
        return [card]

    # ------------------------------------------------------------ actions
    def move(self, card, dest):
        if not self.can_move(card, dest):
            return False
        src = self.location[card]
        batch_before = self.waste_batch
        detached = self._detach(card)
        cards = detached.to_list() if isinstance(detached, LinkedList) else detached
        flipped = False
        if src[0] == "tableau":
            flipped = self.tableau[src[1]].reveal_if_needed()
        self._attach(detached, dest)
        batch_after = batch_before
        if src[0] == "waste":
            batch_after = max(1, batch_before - 1) if len(self.waste) else 0
            self.waste_batch = batch_after
        delta = self._score_for(src, dest, flipped)
        action = {
            "type": "move",
            "cards": cards,
            "src": src,
            "dest": dest,
            "flipped": flipped,
            "batch": (batch_before, batch_after),
            "score": delta,
        }
        self._record(action)
        self._reindex()
        return True

    def draw(self):
        """Draw 1 or 3 cards from the stock; recycle the waste when it is empty."""
        before = self.waste_batch
        if not self.stock.is_empty():
            n = min(self.draw_count, len(self.stock))
            cards = self._stock_to_waste(n)
            self.waste_batch = n
            action = {
                "type": "draw",
                "cards": cards,
                "score": 0,
                "batch": (before, n),
            }
        elif not self.waste.is_empty():
            cards = self._waste_to_stock()
            self.waste_batch = 0
            action = {
                "type": "recycle",
                "cards": cards,
                "batch": (before, 0),
                "score": -100 if self.draw_count == 1 else -20,
            }
        else:
            return False
        self._record(action)
        self._reindex()
        return True

    def undo(self):
        if self.undo_stack.is_empty():
            return False
        a = self.undo_stack.pop()
        self._revert(a)
        self.redo_stack.push(a)
        self.moves -= 1
        self.score = a["score_before"]
        self._reindex()
        return True

    def redo(self):
        if self.redo_stack.is_empty():
            return False
        a = self.redo_stack.pop()
        self._apply(a)
        self.undo_stack.push(a)
        self.moves += 1
        self.score = a["score_after"]
        self._reindex()
        return True

    def auto_foundation(self, card):
        """Send `card` to its foundation if legal (double-click)."""
        return self.move(card, ("foundation", card.suit))

    def is_won(self):
        return all(len(p) == 13 for p in self.foundations.values())

    def can_auto_complete(self):
        """True once every card is revealed and stock/waste are clear."""
        return (not self.is_won()
                and self.stock.is_empty()
                and self.waste.is_empty()
                and all(p.hidden.is_empty() for p in self.tableau))

    def next_auto_foundation_move(self):
        """Return (card, ('foundation', suit)) for the lowest-rank legal foundation move."""
        candidates = []
        if not self.waste.is_empty():
            c = self.waste.peek()
            if self.can_move(c, ("foundation", c.suit)):
                candidates.append(c)
        for p in self.tableau:
            c = p.top()
            if c is not None and self.can_move(c, ("foundation", c.suit)):
                candidates.append(c)
        if not candidates:
            return None
        best = min(candidates, key=lambda c: c.rank)
        return best, ("foundation", best.suit)

    # ------------------------------------------------------------ hints & rewind
    def _has_playable_stock_waste(self):
        """Check without mutating state whether cycling stock/waste reveals any playable card."""
        if self.stock.is_empty() and self.waste.is_empty():
            return False
        cur_s = tuple(self.stock)
        cur_w = tuple(self.waste)
        seen = set()
        steps = 0
        max_steps = len(cur_s) + len(cur_w) + 3
        while steps <= max_steps:
            key = (cur_s, cur_w)
            if key in seen:
                break
            seen.add(key)
            if steps > 0 and cur_w:
                c = cur_w[-1]
                if self._fits_foundation(c, c.suit):
                    return True
                for pile in self.tableau:
                    if pile.accepts(c):
                        return True
            if cur_s:
                n = min(self.draw_count, len(cur_s))
                cur_w = cur_w + cur_s[:n]
                cur_s = cur_s[n:]
                steps += 1
            elif cur_w:
                cur_s = cur_w
                cur_w = ()
                steps += 1
            else:
                break
        return False

    def hint(self):
        """Return ("move", card, dest), ("draw",) or None if no productive move exists."""
        # 1. Any card -> foundation
        move = self.next_auto_foundation_move()
        if move is not None:
            return ("move", move[0], move[1])

        # 2. Move a tableau run that uncovers a hidden face-down card
        for i, pile in enumerate(self.tableau):
            if pile.hidden.is_empty() or pile.run.is_empty():
                continue
            card = pile.run.head.value
            for j in range(7):
                if self.can_move(card, ("tableau", j)):
                    return ("move", card, ("tableau", j))

        # 3. Waste top -> tableau
        if not self.waste.is_empty():
            card = self.waste.peek()
            for j in range(7):
                if self.can_move(card, ("tableau", j)):
                    return ("move", card, ("tableau", j))

        # 4. Split a face-up run if doing so immediately exposes a foundation-ready card
        for i, pile in enumerate(self.tableau):
            run_cards = pile.run.to_list()
            for idx in range(1, len(run_cards)):
                exposed = run_cards[idx - 1]
                if not self._fits_foundation(exposed, exposed.suit):
                    continue
                card = run_cards[idx]
                for j in range(7):
                    if self.can_move(card, ("tableau", j)):
                        return ("move", card, ("tableau", j))

        # 5. Move a non-King base run off a column to open an empty slot for a waiting King
        has_waiting_king = (
            any(not p.hidden.is_empty() and not p.run.is_empty()
                and p.run.head.value.rank == 13 for p in self.tableau)
            or (not self.waste.is_empty() and self.waste.peek().rank == 13)
        )
        if has_waiting_king:
            for i, pile in enumerate(self.tableau):
                if not pile.hidden.is_empty() or pile.run.is_empty():
                    continue
                card = pile.run.head.value
                if card.rank == 13:
                    continue
                for j in range(7):
                    if len(self.tableau[j]) > 0 and self.can_move(card, ("tableau", j)):
                        return ("move", card, ("tableau", j))

        # 6. Draw / recycle only if cycling actually reaches a playable card
        if self._has_playable_stock_waste():
            return ("draw",)
        return None

    def rewind_to_winnable(self, max_nodes=8000, timeout_per_check=0.45):
        """Walk back through `undo_stack` to the last state from which the game is winnable.

        Uses the DSA solver (Best-First Search + Binary Search over undo history).
        Undone moves remain on `redo_stack` so nothing is permanently lost.
        """
        import solver

        states, draw_count = solver.extract_history_states(self)
        result = solver.find_last_winnable_index(
            states,
            draw_count=draw_count,
            max_nodes=max_nodes,
            timeout_per_check=timeout_per_check,
        )
        if result["status"] == "rewound":
            for _ in range(result["steps_back"]):
                self.undo()
        suggested = solver.resolve_action(self, result["raw_action"])
        return {
            "status": result["status"],
            "steps_back": result["steps_back"],
            "suggested_move": suggested,
        }

    # ------------------------------------------------------------ internals
    def _record(self, action):
        score_before = self.score
        score_after = max(0, score_before + action["score"])
        action["score_before"] = score_before
        action["score_after"] = score_after
        self.undo_stack.push(action)
        self.redo_stack.clear()
        self.moves += 1
        self.score = score_after

    def _score_for(self, src, dest, flipped):
        pts = SCORE_REVEAL if flipped else 0
        if dest[0] == "foundation":
            pts += SCORE_TO_FOUNDATION
        elif src[0] == "waste":
            pts += SCORE_WASTE_TO_TABLEAU
        elif src[0] == "foundation":
            pts += SCORE_FOUNDATION_TO_TABLEAU
        return pts

    def _detach(self, card):
        loc = self.location[card]
        if loc[0] == "waste":
            return [self.waste.pop()]
        if loc[0] == "foundation":
            return [self.foundations[loc[1]].pop()]
        pile = self.tableau[loc[1]]
        return pile.run.split_at(pile.run.index_of(card))

    def _attach(self, detached, place):
        """Attach either a detached LinkedList (O(1) extend) or a list of Cards."""
        if place[0] == "waste":
            card = detached.head.value if isinstance(detached, LinkedList) else detached[0]
            self.waste.push(card)
        elif place[0] == "foundation":
            card = detached.head.value if isinstance(detached, LinkedList) else detached[0]
            self.foundations[place[1]].push(card)
        else:
            dest_run = self.tableau[place[1]].run
            if isinstance(detached, LinkedList):
                dest_run.extend(detached)          # O(1) linked-list splice
            else:
                sub = LinkedList()
                for c in detached:
                    sub.append(c)
                dest_run.extend(sub)

    def _stock_to_waste(self, n):
        cards = []
        for _ in range(n):
            c = self.stock.dequeue()
            c.face_up = True
            self.waste.push(c)
            cards.append(c)
        return cards

    def _waste_to_stock(self):
        cards = self.waste.to_list()          # bottom -> top = original order
        self.waste.clear()
        for c in cards:
            c.face_up = False
            self.stock.enqueue(c)
        return cards

    def _revert(self, a):
        self.waste_batch = a["batch"][0]
        if a["type"] == "draw":
            for _ in a["cards"]:
                c = self.waste.pop()
                c.face_up = False
                self.stock.enqueue_front(c)
        elif a["type"] == "recycle":
            for _ in a["cards"]:
                c = self.stock.dequeue()
                c.face_up = True
                self.waste.push(c)
        else:
            cards, src, dest = a["cards"], a["src"], a["dest"]
            if dest[0] == "foundation":
                detached = [self.foundations[dest[1]].pop()]
            else:
                pile = self.tableau[dest[1]]
                detached = pile.run.split_at(pile.run.index_of(cards[0]))
            if a["flipped"]:                  # turn the revealed card back over
                pile = self.tableau[src[1]]
                c = pile.run.pop_last()
                c.face_up = False
                pile.hidden.push(c)
            self._attach(detached, src)

    def _apply(self, a):
        """Re-do an undone action."""
        self.waste_batch = a["batch"][1]
        if a["type"] == "draw":
            self._stock_to_waste(len(a["cards"]))
        elif a["type"] == "recycle":
            self._waste_to_stock()
        else:
            cards, src, dest = a["cards"], a["src"], a["dest"]
            detached = self._detach(cards[0])
            if src[0] == "tableau":
                self.tableau[src[1]].reveal_if_needed()
            self._attach(detached, dest)
