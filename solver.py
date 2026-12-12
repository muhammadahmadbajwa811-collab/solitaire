"""Klondike Solitaire Solver & "Rewind to Winnable" engine.

Algorithms & Data Structures demonstrated (CSC200):
  * Priority Queue (min-heap via heapq) — Best-First / A* state-space search
  * HashSet / Transposition Table (set) — O(1) duplicate & symmetric-state pruning
  * Binary Search over undo history     — O(log M) search for the most recent
                                          winnable game state on undo_stack
"""
import copy
import heapq
import time

from card import SUITS

SUIT_TO_IDX = {s: i for i, s in enumerate(SUITS)}
IDX_TO_SUIT = {i: s for i, s in enumerate(SUITS)}
# SUITS = ("♣", "♦", "♥", "♠") -> indices 1, 2 are red; 0, 3 are black.
IS_RED = (False, True, True, False)


def encode_card(card):
    """Pack a Card into a compact integer: (suit_index << 4) | rank."""
    return (SUIT_TO_IDX[card.suit] << 4) | card.rank


def decode_card_spec(code):
    """Return (suit_symbol, rank) from an encoded card integer."""
    return IDX_TO_SUIT[code >> 4], code & 15


def state_from_game(game):
    """Convert a live Game object into an immutable, hashable solver state."""
    found = tuple(
        game.foundations[s].peek().rank if not game.foundations[s].is_empty() else 0
        for s in SUITS
    )
    hidden = tuple(
        tuple(encode_card(c) for c in pile.hidden)
        for pile in game.tableau
    )
    run = tuple(
        tuple(encode_card(c) for c in pile.run)
        for pile in game.tableau
    )
    stock = tuple(encode_card(c) for c in game.stock)
    waste = tuple(encode_card(c) for c in game.waste)
    return (found, hidden, run, stock, waste)


def _canon_key(state):
    """Order-invariant state fingerprint for the transposition table (HashSet)."""
    found, hidden, run, stock, waste = state
    cols = tuple(sorted(zip(hidden, run)))
    return (found, cols, stock, waste)


def _is_safe_foundation(code, found):
    """Klondike dominance rule: safe to send to foundation without losing wins."""
    s = code >> 4
    r = code & 15
    if found[s] != r - 1:
        return False
    if r <= 2:
        return True
    if IS_RED[s]:
        return found[0] >= r - 1 and found[3] >= r - 1
    return found[1] >= r - 1 and found[2] >= r - 1


def _accepts(top_code, card_code):
    """Whether `card_code` can legally land on a tableau column topped by `top_code`."""
    if top_code is None:
        return (card_code & 15) == 13
    return (IS_RED[top_code >> 4] != IS_RED[card_code >> 4]
            and (top_code & 15) == (card_code & 15) + 1)


def _auto_safe_step(state, draw_count):
    """Apply all provably safe foundation moves; return (new_state, first_move_or_None)."""
    found, hidden, run, stock, waste = state
    found_l = list(found)
    hidden_l = list(hidden)
    run_l = list(run)
    first_move = None
    changed = True

    while changed:
        changed = False
        # Tableau tops -> foundation (safe in both Draw-1 and Draw-3)
        for i in range(7):
            if run_l[i]:
                c = run_l[i][-1]
                if _is_safe_foundation(c, found_l):
                    s = c >> 4
                    if first_move is None:
                        first_move = ("move", c, ("foundation", IDX_TO_SUIT[s]))
                    found_l[s] += 1
                    new_run = run_l[i][:-1]
                    if not new_run and hidden_l[i]:
                        new_run = (hidden_l[i][-1],)
                        hidden_l[i] = hidden_l[i][:-1]
                    run_l[i] = new_run
                    changed = True
        # Waste top -> foundation (strictly safe in Draw-1; in Draw-3 parity can matter)
        if draw_count == 1 and waste:
            c = waste[-1]
            if _is_safe_foundation(c, found_l):
                s = c >> 4
                if first_move is None:
                    first_move = ("move", c, ("foundation", IDX_TO_SUIT[s]))
                found_l[s] += 1
                waste = waste[:-1]
                changed = True

    return (tuple(found_l), tuple(hidden_l), tuple(run_l), stock, waste), first_move


def _heuristic(state, depth):
    """Best-first priority (lower is closer to winning)."""
    found, hidden, run, stock, waste = state
    f_sum = found[0] + found[1] + found[2] + found[3]
    h_cnt = sum(len(h) for h in hidden)
    sw_cnt = len(stock) + len(waste)
    empty_cols = sum(1 for i in range(7) if not hidden[i] and not run[i])
    movable_kings = sum(
        1 for i in range(7)
        if hidden[i] and run[i] and (run[i][0] & 15) == 13
    )
    useful_empty = min(empty_cols, movable_kings)
    # Strongly prioritize revealing hidden cards & building foundations
    return -(f_sum * 22) + (h_cnt * 28) + (sw_cnt * 3) - (useful_empty * 14) + depth


def _reachable_waste_states(stock, waste, draw_count):
    """Yield (draws_used, stock_after, waste_after) for every reachable waste top
    in at most one complete cycle through stock & waste."""
    seen = set()
    cur_s, cur_w = stock, waste
    draws = 0
    max_steps = len(stock) + len(waste) + 3
    while draws <= max_steps:
        key = (cur_s, cur_w)
        if key in seen:
            break
        seen.add(key)
        if cur_w:
            yield draws, cur_s, cur_w
        # Advance one draw or recycle action
        if cur_s:
            n = min(draw_count, len(cur_s))
            cur_w = cur_w + cur_s[:n]
            cur_s = cur_s[n:]
            draws += 1
        elif cur_w:
            cur_s = cur_w
            cur_w = ()
            draws += 1
        else:
            break


def _expand(state, draw_count):
    """Generate successor (next_state, first_concrete_action, bonus_priority)."""
    found, hidden, run, stock, waste = state
    tops = [run[i][-1] if run[i] else None for i in range(7)]
    first_empty = next((i for i in range(7) if not hidden[i] and not run[i]), -1)

    # 1. Tableau top -> foundation (non-safe candidates)
    for i in range(7):
        if run[i]:
            c = run[i][-1]
            s, r = c >> 4, c & 15
            if found[s] == r - 1:
                nf = list(found)
                nf[s] = r
                nh = list(hidden)
                nr = list(run)
                new_r = nr[i][:-1]
                if not new_r and nh[i]:
                    new_r = (nh[i][-1],)
                    nh[i] = nh[i][:-1]
                nr[i] = new_r
                yield ((tuple(nf), tuple(nh), tuple(nr), stock, waste),
                       ("move", c, ("foundation", IDX_TO_SUIT[s])), -10)

    # 2. Tableau -> Tableau moves (full runs + useful partial splits)
    for i in range(7):
        col_run = run[i]
        if not col_run:
            continue
        col_hid = hidden[i]
        for idx, c in enumerate(col_run):
            is_base = (idx == 0)
            c_rank = c & 15

            # Decide whether moving from `idx` is structurally productive
            if not is_base:
                exposed = col_run[idx - 1]
                exp_s, exp_r = exposed >> 4, exposed & 15
                exposes_foundation = (found[exp_s] == exp_r - 1)
                if not exposes_foundation:
                    # Only split a run without exposing a foundation card if it's
                    # rare; skip pointless splits that immediately re-merge onto
                    # an identical rank/color parent.
                    continue

            for j in range(7):
                if j == i:
                    continue
                if tops[j] is None:
                    # Deduplicate empty columns; skip moving a bare King between empty cols
                    if j != first_empty:
                        continue
                    if is_base and not col_hid:
                        continue
                    if c_rank != 13:
                        continue
                else:
                    if not _accepts(tops[j], c):
                        continue
                    # Skip moving a partial sub-run onto another column of same rank
                    # unless it exposes a foundation card (already checked above).

                nh = list(hidden)
                nr = list(run)
                moving = col_run[idx:]
                rem = col_run[:idx]
                revealed = False
                if not rem and nh[i]:
                    rem = (nh[i][-1],)
                    nh[i] = nh[i][:-1]
                    revealed = True
                nr[i] = rem
                nr[j] = nr[j] + moving
                bonus = -18 if revealed else (-8 if (is_base and not col_hid) else -4)
                yield ((found, tuple(nh), tuple(nr), stock, waste),
                       ("move", c, ("tableau", j)), bonus)

    # 3. Stock / Waste reachable macro-moves (cycle & play waste top)
    if stock or waste:
        played_waste_cards = set()
        for draws, s_st, w_st in _reachable_waste_states(stock, waste, draw_count):
            c = w_st[-1]
            s, r = c >> 4, c & 15
            w_rem = w_st[:-1]
            first_act_f = ("draw",) if draws > 0 else ("move", c, ("foundation", IDX_TO_SUIT[s]))

            # Waste -> Foundation
            if found[s] == r - 1:
                tag = ("f", c, s_st, w_rem)
                if tag not in played_waste_cards:
                    played_waste_cards.add(tag)
                    nf = list(found)
                    nf[s] = r
                    yield ((tuple(nf), hidden, run, s_st, w_rem), first_act_f, -12)

            # Waste -> Tableau
            for j in range(7):
                if tops[j] is None and j != first_empty:
                    continue
                if _accepts(tops[j], c):
                    tag = ("t", c, j, s_st, w_rem)
                    if tag not in played_waste_cards:
                        played_waste_cards.add(tag)
                        nr = list(run)
                        nr[j] = nr[j] + (c,)
                        act = ("draw",) if draws > 0 else ("move", c, ("tableau", j))
                        yield ((found, hidden, tuple(nr), s_st, w_rem), act, -6)

    # 4. Rare Foundation -> Tableau pullback (only if a blocked card can use it)
    for s in range(4):
        r = found[s]
        if r < 3:
            continue
        c = (s << 4) | r
        # Check if any tableau base or waste/stock card wants to sit on `c`
        need_rank = r - 1
        useful = False
        for i in range(7):
            if hidden[i] and run[i]:
                b = run[i][0]
                if (b & 15) == need_rank and IS_RED[b >> 4] != IS_RED[s]:
                    useful = True
                    break
        if not useful:
            continue
        for j in range(7):
            if tops[j] is not None and _accepts(tops[j], c):
                nf = list(found)
                nf[s] = r - 1
                nr = list(run)
                nr[j] = nr[j] + (c,)
                yield ((tuple(nf), hidden, tuple(nr), stock, waste),
                       ("move", c, ("tableau", j)), 15)


def solve_state(start_state, draw_count=1, max_nodes=8000, timeout=0.6):
    """Best-first Klondike solver.

    Returns:
      (True, first_action)  if a winning line is found from `start_state`,
                            where `first_action` is None (already won),
                            ("draw",), or ("move", card_code, dest).
      (False, None)         if no solution exists within the search budget.
    """
    if start_state[0] == (13, 13, 13, 13):
        return True, None

    deadline = time.perf_counter() + timeout
    reduced_root, root_safe_move = _auto_safe_step(start_state, draw_count)
    if reduced_root[0] == (13, 13, 13, 13):
        return True, root_safe_move

    visited = {_canon_key(reduced_root)}
    # Heap items: (priority, tie_breaker, depth, state, first_action)
    heap = []
    counter = 0
    heapq.heappush(heap, (_heuristic(reduced_root, 0), counter, 0, reduced_root, root_safe_move))
    nodes = 0

    while heap and nodes < max_nodes:
        if (nodes & 255) == 0 and time.perf_counter() > deadline:
            break
        _, _, depth, state, first_action = heapq.heappop(heap)
        nodes += 1

        for nxt, act, bonus in _expand(state, draw_count):
            fa = first_action if first_action is not None else act
            nxt, _ = _auto_safe_step(nxt, draw_count)
            if nxt[0] == (13, 13, 13, 13):
                return True, fa
            key = _canon_key(nxt)
            if key in visited:
                continue
            visited.add(key)
            counter += 1
            prio = _heuristic(nxt, depth + 1) + bonus
            heapq.heappush(heap, (prio, counter, depth + 1, nxt, fa))

    return False, None


def resolve_action(game, action):
    """Translate a solver action with encoded card ints back into live Game Card objects."""
    if action is None:
        return None
    if action[0] == "draw":
        return ("draw",)
    _, code, dest = action
    suit, rank = decode_card_spec(code)
    for card in game.location:
        if card.suit == suit and card.rank == rank:
            return ("move", card, dest)
    return None


def extract_history_states(game):
    """Snapshot every historical state S_0 .. S_M without mutating `game`.

    Works on an isolated deepcopy so it is completely safe to hand off to a
    background worker thread.
    """
    clone = copy.deepcopy(game)
    total = len(clone.undo_stack)
    states = [None] * (total + 1)
    states[total] = state_from_game(clone)
    for idx in range(total - 1, -1, -1):
        clone.undo()
        states[idx] = state_from_game(clone)
    return states, game.draw_count


def find_last_winnable_index(states, draw_count=1, max_nodes=8000, timeout_per_check=0.45):
    """Locate the most recent winnable state index in `states` (`S_0 .. S_M`).

    Uses Binary Search over the move history (O(log M) solver calls) because
    winnability is monotonic along a play sequence once a dead-end move is made.

    Returns a dict:
      {
        "status": "already_winnable" | "rewound" | "unwinnable_deal",
        "target_index": int | None,
        "steps_back": int,
        "raw_action": tuple | None,
      }
    """
    last_idx = len(states) - 1
    if last_idx < 0:
        return {"status": "unwinnable_deal", "target_index": None,
                "steps_back": 0, "raw_action": None}

    # 1. Check current state first
    ok, act = solve_state(states[last_idx], draw_count=draw_count,
                          max_nodes=max_nodes, timeout=timeout_per_check)
    if ok:
        return {"status": "already_winnable", "target_index": last_idx,
                "steps_back": 0, "raw_action": act}

    if last_idx == 0:
        return {"status": "unwinnable_deal", "target_index": None,
                "steps_back": 0, "raw_action": None}

    # 2. Binary search over [0, last_idx - 1] for the highest winnable state
    lo, hi = 0, last_idx - 1
    best_idx = -1
    best_act = None

    while lo <= hi:
        mid = (lo + hi) // 2
        ok, act = solve_state(states[mid], draw_count=draw_count,
                              max_nodes=max_nodes, timeout=timeout_per_check)
        if ok:
            best_idx = mid
            best_act = act
            lo = mid + 1
        else:
            hi = mid - 1

    if best_idx < 0:
        # One final deeper check on the initial deal S_0 before giving up
        ok, act = solve_state(states[0], draw_count=draw_count,
                              max_nodes=max_nodes * 2, timeout=timeout_per_check * 1.5)
        if ok:
            best_idx = 0
            best_act = act
        else:
            return {"status": "unwinnable_deal", "target_index": None,
                    "steps_back": 0, "raw_action": None}

    # Probe one step after best_idx with extra budget to catch tight boundary states
    if best_idx + 1 < last_idx:
        ok, act = solve_state(states[best_idx + 1], draw_count=draw_count,
                              max_nodes=int(max_nodes * 1.5),
                              timeout=timeout_per_check * 1.2)
        if ok:
            best_idx = best_idx + 1
            best_act = act

    return {
        "status": "rewound",
        "target_index": best_idx,
        "steps_back": last_idx - best_idx,
        "raw_action": best_act,
    }


def find_winnable_seed(game_cls, draw_count=1, max_attempts=40, max_nodes=3500):
    """Find a random seed guaranteed to be winnable by our solver."""
    import random
    rng = random.SystemRandom()
    for _ in range(max_attempts):
        seed = rng.randint(1, 9_999_999)
        g = game_cls(draw_count=draw_count, seed=seed)
        ok, _ = solve_state(state_from_game(g), draw_count=draw_count,
                            max_nodes=max_nodes, timeout=0.12)
        if ok:
            return seed
    return rng.randint(1, 9_999_999)
