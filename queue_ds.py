"""Queue (FIFO) - used for the stockpile (draw pile).

Cards are enqueued at the back and dequeued from the front, so they come out
in exactly the order they went in. (The file is not called queue.py so it does
not shadow Python's standard library module.)
"""
from collections import deque


class Queue:
    def __init__(self):
        self._items = deque()

    def enqueue(self, item):
        self._items.append(item)

    def dequeue(self):
        if not self._items:
            raise IndexError("dequeue from empty queue")
        return self._items.popleft()

    def enqueue_front(self, item):
        """Put an item back at the FRONT. Only used by undo, to return a
        drawn card to the exact place it was taken from."""
        self._items.appendleft(item)

    def peek(self):
        return self._items[0] if self._items else None

    def is_empty(self):
        return not self._items

    def clear(self):
        self._items.clear()

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)
