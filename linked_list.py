"""Singly linked list - used for the face-up part of each tableau pile.

Why a linked list? Moving a run of cards (e.g. 7-6-5 onto an 8) means cutting
the chain at one node and re-attaching it somewhere else, which is what a
linked list is good at: split_at() detaches a tail chain, extend() joins one
on in O(1) thanks to the tail pointer.
"""


class Node:
    __slots__ = ("value", "next")

    def __init__(self, value):
        self.value = value
        self.next = None


class LinkedList:
    def __init__(self):
        self.head = None
        self.tail = None
        self._size = 0

    def append(self, value):
        node = Node(value)
        if self.tail is None:
            self.head = self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self._size += 1

    def extend(self, other):
        """Attach another list to the end in O(1); `other` is emptied."""
        if other.head is None:
            return
        if self.tail is None:
            self.head = other.head
        else:
            self.tail.next = other.head
        self.tail = other.tail
        self._size += other._size
        other.head = other.tail = None
        other._size = 0

    def peek_last(self):
        return self.tail.value if self.tail else None

    def pop_last(self):
        if self.head is None:
            raise IndexError("pop from empty linked list")
        if self.head is self.tail:
            value = self.head.value
            self.head = self.tail = None
            self._size = 0
            return value
        node = self.head
        while node.next is not self.tail:
            node = node.next
        value = self.tail.value
        node.next = None
        self.tail = node
        self._size -= 1
        return value

    def index_of(self, value):
        """Position of `value` (compared by identity) or -1."""
        node, i = self.head, 0
        while node:
            if node.value is value:
                return i
            node, i = node.next, i + 1
        return -1

    def split_at(self, index):
        """Cut the chain before `index`; return the detached tail as a new list."""
        part = LinkedList()
        if index <= 0:
            part.head, part.tail, part._size = self.head, self.tail, self._size
            self.head = self.tail = None
            self._size = 0
            return part
        if index >= self._size:
            return part
        prev = self.head
        for _ in range(index - 1):
            prev = prev.next
        part.head = prev.next
        part.tail = self.tail
        part._size = self._size - index
        prev.next = None
        self.tail = prev
        self._size = index
        return part

    def is_empty(self):
        return self.head is None

    def to_list(self):
        return list(self)

    def __len__(self):
        return self._size

    def __iter__(self):
        node = self.head
        while node:
            yield node.value
            node = node.next
