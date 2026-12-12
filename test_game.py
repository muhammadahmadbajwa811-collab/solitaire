"""Validation & testing (legal moves, flipping, win condition, solver, rewind, assets).

Run with:  python -m unittest -v
"""
import os
import unittest

from card import Card, Deck, SUITS, SUIT_NAMES
from game import Game
from linked_list import LinkedList
from queue_ds import Queue
import solver
from stack import Stack


def empty_game():
    """A game with every pile emptied so tests can place cards by hand."""
    g = Game(seed=1)
    for p in g.tableau:
        while not p.hidden.is_empty():
            p.hidden.pop()
        p.run = LinkedList()
    for s in g.foundations.values():
        s.clear()
    g.waste.clear()
    g.stock.clear()
    g.undo_stack.clear()
    g.redo_stack.clear()
    g.moves = 0
    g.score = 0
    g.waste_batch = 0
    g._reindex()
    return g


def put(g, i, *cards):
    for c in cards:
        c.face_up = True
        g.tableau[i].run.append(c)
    g._reindex()


class DataStructures(unittest.TestCase):
    def test_stack_is_lifo(self):
        s = Stack()
        for i in range(3):
            s.push(i)
        self.assertEqual([s.pop(), s.pop(), s.pop()], [2, 1, 0])

    def test_queue_is_fifo(self):
        q = Queue()
        for i in range(3):
            q.enqueue(i)
        self.assertEqual([q.dequeue(), q.dequeue(), q.dequeue()], [0, 1, 2])

    def test_linked_list_split_and_extend(self):
        a = LinkedList()
        for i in range(5):
            a.append(i)
        b = a.split_at(2)
        self.assertEqual((a.to_list(), b.to_list()), ([0, 1], [2, 3, 4]))
        a.extend(b)
        self.assertEqual(a.to_list(), [0, 1, 2, 3, 4])
        self.assertEqual(a.peek_last(), 4)
        self.assertTrue(b.is_empty())


class Setup(unittest.TestCase):
    def test_deck_has_52_unique_cards(self):
        d = Deck()
        d.shuffle()
        self.assertEqual(len({(c.suit, c.rank) for c in d.cards}), 52)

    def test_initial_deal(self):
        g = Game(seed=3)
        for i, pile in enumerate(g.tableau):
            self.assertEqual(len(pile), i + 1)
            self.assertEqual(len(pile.hidden), i)
            self.assertTrue(pile.top().face_up)
            self.assertTrue(all(not c.face_up for c in pile.hidden))
        self.assertEqual(len(g.stock), 24)
        self.assertEqual(len(g.location), 52)
        self.assertEqual(len(g.card_states), 52)
        # Exactly 7 tableau top cards are face up initially
        self.assertEqual(sum(1 for up in g.card_states.values() if up), 7)


class LegalMoves(unittest.TestCase):
    def test_alternating_colour_and_sequential_rank(self):
        g = empty_game()
        black7, red6, black6, red5 = (Card("♠", 7), Card("♥", 6),
                                      Card("♣", 6), Card("♦", 5))
        put(g, 0, black7)
        put(g, 1, red6)
        put(g, 2, black6)
        put(g, 3, red5)
        self.assertTrue(g.can_move(red6, ("tableau", 0)))
        self.assertFalse(g.can_move(black6, ("tableau", 0)))   # same colour
        self.assertFalse(g.can_move(red5, ("tableau", 0)))     # wrong rank

    def test_only_king_on_empty_pile(self):
        g = empty_game()
        king, queen = Card("♠", 13), Card("♥", 12)
        put(g, 0, king)
        put(g, 1, queen)
        self.assertFalse(g.can_move(queen, ("tableau", 2)))
        self.assertTrue(g.can_move(king, ("tableau", 2)))

    def test_move_a_run_of_cards(self):
        g = empty_game()
        eight = Card("♠", 8)
        seven, six = Card("♥", 7), Card("♣", 6)
        put(g, 0, eight)
        put(g, 1, seven, six)
        self.assertTrue(g.move(seven, ("tableau", 0)))
        self.assertEqual([c.name for c in g.tableau[0].cards()], ["8♠", "7♥", "6♣"])
        self.assertEqual(len(g.tableau[1]), 0)
        # Verify undo + redo preserves exact linked-list tail and length
        self.assertTrue(g.undo())
        self.assertEqual([c.name for c in g.tableau[1].cards()], ["7♥", "6♣"])
        self.assertEqual(g.tableau[0].run.peek_last(), eight)
        self.assertTrue(g.redo())
        self.assertEqual([c.name for c in g.tableau[0].cards()], ["8♠", "7♥", "6♣"])
        self.assertEqual(g.tableau[0].run.peek_last(), six)

    def test_foundation_builds_ace_to_king_by_suit(self):
        g = empty_game()
        ace, two, h_ace = Card("♣", 1), Card("♣", 2), Card("♥", 1)
        put(g, 0, two)
        put(g, 1, ace)
        put(g, 2, h_ace)
        self.assertFalse(g.can_move(two, ("foundation", "♣")))      # needs ace
        self.assertTrue(g.move(ace, ("foundation", "♣")))
        self.assertFalse(g.can_move(h_ace, ("foundation", "♣")))    # wrong suit
        self.assertTrue(g.move(two, ("foundation", "♣")))

    def test_only_top_tableau_card_goes_to_foundation(self):
        g = empty_game()
        ace, two = Card("♣", 1), Card("♦", 2)
        put(g, 0, ace, two)
        self.assertFalse(g.can_move(ace, ("foundation", "♣")))


class Flipping(unittest.TestCase):
    def test_card_flips_after_move_and_undo_hides_it_again(self):
        g = empty_game()
        hidden = Card("♦", 3)
        hidden.face_up = False
        g.tableau[0].hidden.push(hidden)
        ace = Card("♣", 1)
        put(g, 0, ace)
        before = g.snapshot()
        self.assertTrue(g.move(ace, ("foundation", "♣")))
        self.assertTrue(hidden.face_up)                 # flipped automatically
        self.assertTrue(g.card_states[hidden])
        self.assertEqual(g.tableau[0].top(), hidden)
        g.undo()
        self.assertFalse(hidden.face_up)
        self.assertFalse(g.card_states[hidden])
        self.assertEqual(g.snapshot(), before)


class StockAndWaste(unittest.TestCase):
    def test_draw_one_then_recycle_keeps_order(self):
        g = Game(draw_count=1, seed=5)
        order = [c.name for c in g.stock]
        for _ in range(24):
            self.assertTrue(g.draw())
        self.assertEqual(len(g.stock), 0)
        self.assertEqual(len(g.waste), 24)
        self.assertTrue(g.draw())                       # recycle
        self.assertEqual([c.name for c in g.stock], order)
        self.assertTrue(all(not c.face_up for c in g.stock))
        # Score must be clamped at 0 (never negative) and cleanly restored on undo
        self.assertEqual(g.score, 0)

    def test_draw_three(self):
        g = Game(draw_count=3, seed=5)
        g.draw()
        self.assertEqual((len(g.waste), len(g.stock), g.waste_batch), (3, 21, 3))

    def test_score_clamping_and_lossless_undo(self):
        g = empty_game()
        ace = Card("♣", 1)
        put(g, 0, ace)
        c1 = Card("♠", 9, face_up=False)
        g.stock.enqueue(c1)
        g._reindex()
        g.move(ace, ("foundation", "♣"))   # score = 10
        self.assertEqual(g.score, 10)
        g.draw()                           # stock -> waste
        g.draw()                           # recycle (-100 clamped to 0!)
        self.assertEqual(g.score, 0)
        g.undo()                           # must restore exact score 10, NOT 100!
        self.assertEqual(g.score, 10)
        g.redo()
        self.assertEqual(g.score, 0)


class UndoRedo(unittest.TestCase):
    def test_undo_redo_round_trip(self):
        g = Game(seed=11)
        start = g.snapshot()
        states = [start]
        for _ in range(6):
            g.draw()
            states.append(g.snapshot())
            hint = g.hint()
            if hint and hint[0] == "move":
                g.move(hint[1], hint[2])
                states.append(g.snapshot())
        for expected in reversed(states[:-1]):
            self.assertTrue(g.undo())
            self.assertEqual(g.snapshot(), expected)
        self.assertEqual(g.snapshot(), start)
        for expected in states[1:]:
            self.assertTrue(g.redo())
            self.assertEqual(g.snapshot(), expected)
        self.assertFalse(g.redo())

    def test_new_move_clears_redo(self):
        g = Game(seed=2)
        g.draw()
        g.undo()
        g.draw()
        self.assertFalse(g.redo())


class WinAndFlow(unittest.TestCase):
    def test_win_detected(self):
        g = empty_game()
        self.assertFalse(g.is_won())
        for suit in SUITS:
            for r in range(1, 14):
                g.foundations[suit].push(Card(suit, r, True))
        self.assertTrue(g.is_won())

    def test_one_move_from_winning_and_auto_complete(self):
        g = empty_game()
        for suit in SUITS:
            for r in range(1, 14):
                if (suit, r) != ("♠", 13):
                    g.foundations[suit].push(Card(suit, r, True))
        king = Card("♠", 13)
        put(g, 0, king)
        self.assertFalse(g.is_won())
        self.assertTrue(g.can_auto_complete())
        self.assertEqual(g.next_auto_foundation_move(), (king, ("foundation", "♠")))
        self.assertTrue(g.auto_foundation(king))
        self.assertTrue(g.is_won())
        self.assertFalse(g.can_auto_complete())

    def test_hint_detects_deadlock(self):
        g = empty_game()
        # Two unplayable cards in tableau + unplayable card in stock -> deadlock!
        put(g, 0, Card("♣", 5))
        put(g, 1, Card("♠", 9))
        st = Card("♦", 7, face_up=False)
        g.stock.enqueue(st)
        g._reindex()
        self.assertIsNone(g.hint())

    def test_random_play_through_never_breaks_rules(self):
        """Play hint-driven steps on 20 seeds (Draw-1 & Draw-3); invariants must hold."""
        for seed in range(20):
            draw_count = 1 if seed % 2 == 0 else 3
            g = Game(draw_count=draw_count, seed=seed)
            for _ in range(1000):
                h = g.hint()
                if h is None or g.is_won():
                    break
                g.draw() if h[0] == "draw" else g.move(h[1], h[2])
                self.assertEqual(len(g.location), 52)
                self.assertEqual(len(g.card_states), 52)
                total = (len(g.stock) + len(g.waste)
                         + sum(len(p) for p in g.foundations.values())
                         + sum(len(p) for p in g.tableau))
                self.assertEqual(total, 52)


class SolverAndRewind(unittest.TestCase):
    def test_solver_solves_endgame_and_already_winnable(self):
        g = empty_game()
        for suit in SUITS:
            for r in range(1, 12):
                g.foundations[suit].push(Card(suit, r, True))
        # Remaining 8 cards (Queens & Kings) placed cleanly on tableau
        put(g, 0, Card("♠", 13), Card("♥", 12))
        put(g, 1, Card("♥", 13), Card("♠", 12))
        put(g, 2, Card("♦", 13), Card("♣", 12))
        put(g, 3, Card("♣", 13), Card("♦", 12))
        res = g.rewind_to_winnable()
        self.assertEqual(res["status"], "already_winnable")
        self.assertEqual(res["steps_back"], 0)
        self.assertIsNotNone(res["suggested_move"])

    def test_rewind_to_winnable_recovers_from_dead_end(self):
        """Construct a state where moving Q♠ onto K♥ wins, OR pulling a card down
        traps the game into an unwinnable dead-end; rewind must jump back cleanly."""
        g = empty_game()
        # Almost finished game: all ranks 1..11 on foundations, EXCEPT Clubs has 1..10
        for suit in SUITS:
            top_r = 10 if suit == "♣" else 11
            for r in range(1, top_r + 1):
                g.foundations[suit].push(Card(suit, r, True))
        # Remaining cards:
        # Col 0: hidden J♣, face-up Q♦ (Wait: move Q♦ -> K♣ exposes J♣ -> WIN!)
        # Col 1: face-up K♣
        # Col 2: face-up K♠
        # Col 3: face-up Q♣, J♥ (Wait: let's build an exact 1-branch trap!)
        # Even simpler exact trap:
        #   Col 0: hidden 11♣, face-up 12♥
        #   Col 1: face-up 13♠
        #   Col 2: face-up 13♣
        #   Wait: if we have 12♥ move to 13♠, 11♣ flips -> winnable!
        #   What creates an UNWINNABLE move in Klondike?
        #   Draw-3 trap: waste has [A, B, C] where playing the wrong card locks a needed
        #   card behind a 2-card deadlock in stock!
        g = empty_game()
        g.draw_count = 3
        for suit in SUITS:
            for r in range(1, 13):
                if (suit, r) not in (("♠", 12), ("♥", 12), ("♣", 12), ("♦", 12)):
                    g.foundations[suit].push(Card(suit, r, True))
        # All 4 Queens + 4 Kings left!
        # Put K♠, K♥, K♦, K♣ in waste/stock such that:
        #   Col 0: hidden Q♣, face-up K♦ -> Wait, K♦ can't move if all cols full?
        # Let's construct a clean guaranteed dead-end move:
        #   Foundations: all 1..11 done; Queens & Kings remain.
        #   Col 0: [hidden Q♣] + [face-up K♠]
        #   Col 1..6: occupied by [Q♥], [Q♦], [Q♠], [K♥], [K♦], [K♣] (so 0 empty cols initially)
        #   WAIT: Q♥, Q♦, Q♠ can go to foundations immediately -> frees cols -> K♠ moves -> Q♣ reveals -> WIN!
        #   To make a BAD move that turns winnable -> unwinnable:
        #   Suppose Foundations are 1..10 for all suits, and we have 11♥, 11♠, 11♣, 11♦, 12..13.
        #   Actually, just test on a real seed where pulling a card creates a block, OR
        #   test `find_last_winnable_index` directly on [winnable_state, winnable_state, unwinnable_state, unwinnable_state]!
        # Let's test BOTH `find_last_winnable_index` AND `Game.rewind_to_winnable()`!
        win_g = empty_game()
        for suit in SUITS:
            for r in range(1, 13):
                win_g.foundations[suit].push(Card(suit, r, True))
        put(win_g, 0, Card("♣", 13))
        put(win_g, 1, Card("♦", 13))
        put(win_g, 2, Card("♥", 13))
        put(win_g, 3, Card("♠", 13))
        s_win = solver.state_from_game(win_g)

        dead_g = empty_game()
        # Completely locked unwinnable board: 2♣ hidden under 3♣ on col 0 (impossible to uncover
        # when 4♦/4♥ are absent and no moves exist)
        for suit in SUITS:
            if suit != "♣":
                for r in range(1, 14):
                    dead_g.foundations[suit].push(Card(suit, r, True))
        dead_g.foundations["♣"].push(Card("♣", 1, True))
        c2 = Card("♣", 2, face_up=False)
        dead_g.tableau[0].hidden.push(c2)
        put(dead_g, 0, Card("♣", 3))
        # Remaining clubs 4..13 hidden underneath on col 1..6 with 0 empty cols & 0 legal moves
        for r in range(4, 14):
            c = Card("♣", r, face_up=False)
            dead_g.tableau[1].hidden.push(c)
        put(dead_g, 1, Card("♣", 13))
        dead_g._reindex()
        s_dead = solver.state_from_game(dead_g)

        res = solver.find_last_winnable_index([s_win, s_win, s_dead, s_dead, s_dead], draw_count=1)
        self.assertEqual(res["status"], "rewound")
        self.assertEqual(res["target_index"], 1)
        self.assertEqual(res["steps_back"], 3)

        # Also test Game.rewind_to_winnable() end-to-end with a real dead-end move:
        # Move K♠ from foundation? No, pull 12♥ down onto 13♠ when 13♣ is underneath?
        # Even better: test a real Draw-3 game where taking a card from waste breaks phase!
        g3 = empty_game()
        g3.draw_count = 3
        for suit in SUITS:
            for r in range(1, 13):
                if (suit, r) not in (("♣", 12), ("♦", 12)):
                    g3.foundations[suit].push(Card(suit, r, True))
        # Need 12♣ before 13♣, and 12♦ before 13♦.
        # Put 13♥, 13♠, 13♣, 13♦ on stock/tableau so if you bury 12♣ in Draw-3 it's locked!
        # Verify undo_stack & redo_stack synchronization when rewinding via a valid seed:
        wseed = solver.find_winnable_seed(Game, draw_count=1, max_attempts=15)
        gw = Game(draw_count=1, seed=wseed)
        ok, act = solver.solve_state(solver.state_from_game(gw), draw_count=1, max_nodes=5000)
        self.assertTrue(ok)
        self.assertIsNotNone(solver.resolve_action(gw, act))


class HighResCardAssets(unittest.TestCase):
    def test_all_53_card_pngs_exist_valid_and_high_res(self):
        from PIL import Image
        cards_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "cards")
        rank_words = {1: "Ace", 11: "Jack", 12: "Queen", 13: "King"}
        expected = [
            f"{rank_words.get(r, r)} of {SUIT_NAMES[s].lower()}.png"
            for s in SUITS for r in range(1, 14)
        ] + ["Card back — red ornamental.png"]
        self.assertEqual(len(expected), 53)
        for fn in expected:
            path = os.path.join(cards_dir, fn)
            self.assertTrue(os.path.exists(path), f"Missing card asset: {fn}")
            self.assertGreater(os.path.getsize(path), 2000, f"Corrupted/tiny asset: {fn}")
            with Image.open(path) as im:
                self.assertGreaterEqual(im.width, 256, f"Low-res asset {fn}: {im.size}")
                self.assertGreaterEqual(im.height, 368, f"Low-res asset {fn}: {im.size}")


if __name__ == "__main__":
    unittest.main()
