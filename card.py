"""Phase 1 - Card and Deck.

The deck is a plain Python list (array) of 52 Card objects, shuffled with a
hand-written Fisher-Yates shuffle.
"""
import random

# Same order as the rows in the Figma deck: Clubs, Diamonds, Hearts, Spades.
SUITS = ("♣", "♦", "♥", "♠")
SUIT_NAMES = {"♣": "Clubs", "♦": "Diamonds", "♥": "Hearts", "♠": "Spades"}
RED_SUITS = ("♦", "♥")
RANK_LABELS = {1: "A", 11: "J", 12: "Q", 13: "K"}


class Card:
    """A playing card: suit, rank (1=Ace .. 13=King) and face-up/down state."""

    __slots__ = ("suit", "rank", "face_up")

    def __init__(self, suit, rank, face_up=False):
        self.suit = suit
        self.rank = rank
        self.face_up = face_up

    @property
    def color(self):
        return "red" if self.suit in RED_SUITS else "black"

    @property
    def label(self):
        return RANK_LABELS.get(self.rank, str(self.rank))

    @property
    def name(self):
        return f"{self.label}{self.suit}"

    def __repr__(self):
        return f"Card({self.name}, {'up' if self.face_up else 'down'})"


class Deck:
    """Standard 52-card deck kept in a list before shuffling and dealing."""

    def __init__(self):
        self.cards = [Card(s, r) for s in SUITS for r in range(1, 14)]

    def shuffle(self, rng=None):
        """Fisher-Yates shuffle (in place)."""
        rng = rng or random
        for i in range(len(self.cards) - 1, 0, -1):
            j = rng.randint(0, i)
            self.cards[i], self.cards[j] = self.cards[j], self.cards[i]

    def deal(self):
        """Remove and return the top card of the deck."""
        return self.cards.pop()

    def __len__(self):
        return len(self.cards)
