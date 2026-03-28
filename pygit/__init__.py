"""
PyGit — A simplified Git implementation in pure Python.

This package implements the core data structures and operations of Git,
including object storage (blobs, trees, commits), repository management,
branching, and a command-line interface.

Modules:
    objects    — Git object model (GitObject, Blob, Tree, Commit)
    repository — Repository operations (init, add, commit, checkout, etc.)
    cli        — Command-line interface and argument parsing
"""

from pygit.objects import GitObject, Blob, Tree, Commit
from pygit.repository import Repository

__version__ = "1.0.0"
__all__ = ["GitObject", "Blob", "Tree", "Commit", "Repository"]
