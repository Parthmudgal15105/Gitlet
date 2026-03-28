"""
Git Object Model
=================

This module defines the four fundamental object types that Git uses
to represent repository data:

    GitObject  — Abstract base for all objects; handles hashing, serialization,
                 and deserialization via zlib compression.
    Blob       — Stores the raw content of a single file.
    Tree       — Represents a directory listing, mapping names → object hashes.
    Commit     — Records a snapshot (tree), parentage, authorship, and message.

Object storage format (matches real Git):
    <type> <size>\0<content>

The entire payload is zlib-compressed before being written to disk, and its
SHA-1 hash (computed *before* compression) determines the storage path:
    .git/objects/<first-2-hex>/<remaining-38-hex>
"""

from __future__ import annotations

import hashlib
import time
import zlib
from typing import List, Optional, Tuple


# ---------------------------------------------------------------------------
# Base Object
# ---------------------------------------------------------------------------

class GitObject:
    """
    Base class for all Git objects.

    Each object has a *type* tag (``"blob"``, ``"tree"``, ``"commit"``)
    and raw *content* bytes.  Hashing and (de)serialization are handled here
    so that subclasses only need to worry about their own semantics.
    """

    def __init__(self, obj_type: str, content: bytes) -> None:
        """
        Args:
            obj_type: One of "blob", "tree", or "commit".
            content:  Raw payload bytes (uncompressed, without header).
        """
        self.type = obj_type
        self.content = content

    # -- Hashing and serialization ------------------------------------------

    def hash(self) -> str:
        """
        Compute the SHA-1 hash of this object.

        The hash is calculated over the *full* object data, which includes a
        header in the format:  ``<type> <content-length>\0<content>``

        Returns:
            A 40-character lowercase hexadecimal SHA-1 digest string.
        """
        header = f"{self.type} {len(self.content)}\0".encode()
        return hashlib.sha1(header + self.content).hexdigest()

    def serialize(self) -> bytes:
        """
        Serialize and compress this object for on-disk storage.

        Returns:
            Zlib-compressed bytes containing the header + content.
        """
        header = f"{self.type} {len(self.content)}\0".encode()
        return zlib.compress(header + self.content)

    # -- Deserialization ----------------------------------------------------

    @classmethod
    def deserialize(cls, data: bytes) -> GitObject:
        """
        Reconstruct a ``GitObject`` from raw compressed bytes read from disk.

        Args:
            data: Zlib-compressed bytes as stored under ``.git/objects/``.

        Returns:
            A new ``GitObject`` instance with *type* and *content* populated.
        """
        decompressed = zlib.decompress(data)

        # Split at the null byte separating "type size" from content.
        null_idx = decompressed.find(b"\0")
        header = decompressed[:null_idx].decode()
        content = decompressed[null_idx + 1:]

        obj_type, _ = header.split(" ")
        return cls(obj_type, content)


# ---------------------------------------------------------------------------
# Blob
# ---------------------------------------------------------------------------

class Blob(GitObject):
    """
    A Blob stores the raw content of a single file.

    Blobs are the leaf nodes in Git's object graph — they do *not* store
    the filename; that information lives in the parent Tree object.
    """

    def __init__(self, content: bytes) -> None:
        """
        Args:
            content: The file's raw bytes.
        """
        super().__init__("blob", content)


# ---------------------------------------------------------------------------
# Tree
# ---------------------------------------------------------------------------

class Tree(GitObject):
    """
    A Tree maps filenames (and sub-directory names) to their object hashes,
    representing a single directory snapshot.

    Each entry is a tuple of ``(mode, name, obj_hash)`` where:
        - **mode**     — Unix file-mode string, e.g. ``"100644"`` for a
                         regular file or ``"40000"`` for a sub-directory.
        - **name**     — The filename or directory name.
        - **obj_hash** — The 40-char hex SHA-1 of the referenced Blob or Tree.

    Binary format per entry (matches real Git):
        ``<mode> <name>\0<20-byte-raw-hash>``
    """

    def __init__(self, entries: Optional[List[Tuple[str, str, str]]] = None) -> None:
        """
        Args:
            entries: Initial list of ``(mode, name, obj_hash)`` tuples.
                     Defaults to an empty list.
        """
        self.entries: List[Tuple[str, str, str]] = entries or []
        content = self._serialize_entries()
        super().__init__("tree", content)

    # -- Serialization helpers ----------------------------------------------

    def _serialize_entries(self) -> bytes:
        """
        Encode all entries into the binary tree format.

        Entries are sorted lexicographically (by mode, then name) before
        serialization so that the resulting hash is deterministic.

        Returns:
            Raw bytes representing the tree content (without the object header).
        """
        content = b""
        for mode, name, obj_hash in sorted(self.entries):
            # Each entry: "<mode> <name>\0<20-byte raw SHA-1>"
            content += f"{mode} {name}\0".encode()
            content += bytes.fromhex(obj_hash)
        return content

    def add_entry(self, mode: str, name: str, obj_hash: str) -> None:
        """
        Append an entry and recompute the serialized content.

        Args:
            mode:     File mode string (e.g. ``"100644"``).
            name:     Filename or directory name.
            obj_hash: 40-char hex SHA-1 of the target Blob or Tree.
        """
        self.entries.append((mode, name, obj_hash))
        self.content = self._serialize_entries()

    # -- Deserialization ----------------------------------------------------

    @classmethod
    def from_content(cls, content: bytes) -> Tree:
        """
        Parse raw tree content bytes into a ``Tree`` instance.

        Args:
            content: The uncompressed tree payload (already stripped of
                     the ``"tree <size>\0"`` header).

        Returns:
            A ``Tree`` populated with the parsed entries.
        """
        tree = cls()
        i = 0

        while i < len(content):
            # Find the null byte that terminates "<mode> <name>"
            null_idx = content.find(b"\0", i)
            if null_idx == -1:
                break

            mode_name = content[i:null_idx].decode()
            mode, name = mode_name.split(" ", 1)

            # The next 20 bytes are the raw SHA-1 hash
            obj_hash = content[null_idx + 1: null_idx + 21].hex()
            tree.entries.append((mode, name, obj_hash))

            i = null_idx + 21  # advance past the 20-byte hash

        return tree


# ---------------------------------------------------------------------------
# Commit
# ---------------------------------------------------------------------------

class Commit(GitObject):
    """
    A Commit ties together a tree snapshot, parent commit(s), authorship
    information, and a human-readable message.

    Text format (matches real Git)::

        tree <tree-hash>
        parent <parent-hash>       ← zero or more
        author <name> <timestamp> <tz>
        committer <name> <timestamp> <tz>

        <commit message>
    """

    def __init__(
        self,
        tree_hash: str,
        parent_hashes: List[str],
        author: str,
        committer: str,
        message: str,
        timestamp: Optional[int] = None,
    ) -> None:
        """
        Args:
            tree_hash:     SHA-1 hex of the root Tree for this snapshot.
            parent_hashes: List of parent commit hashes (empty for the
                           initial commit; usually one element).
            author:        Author identity string, e.g.
                           ``"Jane Doe <jane@example.com>"``.
            committer:     Committer identity (often the same as author).
            message:       The commit message.
            timestamp:     Unix epoch seconds. Defaults to ``time.time()``.
        """
        self.tree_hash = tree_hash
        self.parent_hashes = parent_hashes
        self.author = author
        self.committer = committer
        self.message = message
        self.timestamp = timestamp or int(time.time())

        content = self._serialize_commit()
        super().__init__("commit", content)

    # -- Serialization helpers ----------------------------------------------

    def _serialize_commit(self) -> bytes:
        """
        Encode the commit metadata and message into the text format that
        Git uses for commit objects.

        Returns:
            UTF-8 encoded bytes of the commit content.
        """
        lines = [f"tree {self.tree_hash}"]

        for parent in self.parent_hashes:
            lines.append(f"parent {parent}")

        lines.append(f"author {self.author} {self.timestamp} +0000")
        lines.append(f"committer {self.committer} {self.timestamp} +0000")
        lines.append("")            # blank line separates headers from message
        lines.append(self.message)

        return "\n".join(lines).encode()

    # -- Deserialization ----------------------------------------------------

    @classmethod
    def from_content(cls, content: bytes) -> Commit:
        """
        Parse raw commit content bytes into a ``Commit`` instance.

        Args:
            content: The uncompressed commit payload (already stripped of
                     the ``"commit <size>\0"`` header).

        Returns:
            A fully populated ``Commit`` object.
        """
        lines = content.decode().split("\n")

        tree_hash = None
        parent_hashes: List[str] = []
        author = None
        committer = None
        timestamp = None
        message_start = 0

        for i, line in enumerate(lines):
            if line.startswith("tree "):
                tree_hash = line[5:]
            elif line.startswith("parent "):
                parent_hashes.append(line[7:])
            elif line.startswith("author "):
                # Format: "author <identity> <timestamp> <tz>"
                author_parts = line[7:].rsplit(" ", 2)
                author = author_parts[0]
                timestamp = int(author_parts[1])
            elif line.startswith("committer "):
                committer_parts = line[10:].rsplit(" ", 2)
                committer = committer_parts[0]
            elif line == "":
                # The blank line marks the start of the commit message
                message_start = i + 1
                break

        message = "\n".join(lines[message_start:])
        return cls(tree_hash, parent_hashes, author, committer, message, timestamp)
