#!/usr/bin/env python3
"""
PyGit — Entry Point
====================

This script is the single entry point for the PyGit CLI.
All logic lives inside the ``pygit`` package; this file simply
invokes the command-line dispatcher.

Usage::

    python main.py init
    python main.py add <file>
    python main.py commit -m "message"
    python main.py checkout [-b] <branch>
    python main.py branch [name] [-d]
    python main.py log [-n N]
    python main.py status
"""

from pygit.cli import run

if __name__ == "__main__":
    run()
