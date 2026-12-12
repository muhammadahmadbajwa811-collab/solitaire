"""Stack (LIFO) - used for the tableau's face-down cards, the foundation
piles, the waste pile, and the undo/redo history.

Only the top item is ever accessible, which is exactly how a Solitaire pile
behaves.
"""


class Stack:
    def __init__(self):
        self._items = []

    def push(self, item):
        self._items.append(item)

    def pop(self):
        if not self._items:
            raise IndexError("pop from empty stack")
        return self._items.pop()

    def peek(self):
        """Return the top item without removing it (None if empty)."""
        return self._items[-1] if self._items else None

    def is_empty(self):
        return not self._items

    def clear(self):
        self._items.clear()

    def to_list(self):
        """Items from bottom to top."""
        return list(self._items)

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)
