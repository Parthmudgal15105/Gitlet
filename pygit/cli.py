"""
Command-Line Interface
=======================

This module defines the ``argparse``-based CLI for PyGit.

Supported commands::

    pygit init                          Initialize a new repository
    pygit add <paths...>                Stage files/directories
    pygit commit -m "msg" [--author ..]  Create a commit
    pygit checkout [-b] <branch>        Switch (or create) branches
    pygit branch [name] [-d]            List / create / delete branches
    pygit log [-n N]                    Show commit history
    pygit status                        Show working-tree status
"""

from __future__ import annotations

import sys
from typing import List, Optional

from pygit.repository import Repository


# ---------------------------------------------------------------------------
#  Argument parser construction
# ---------------------------------------------------------------------------

def _build_parser():
    """
    Construct and return the top-level ``argparse.ArgumentParser``,
    complete with sub-commands for every supported Git operation.
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="PyGit — A simple Git implementation in Python"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # -- init --------------------------------------------------------------
    subparsers.add_parser("init", help="Initialize a new repository")

    # -- add ---------------------------------------------------------------
    add_parser = subparsers.add_parser(
        "add", help="Add files and directories to the staging area"
    )
    add_parser.add_argument(
        "paths", nargs="+", help="Files and directories to add"
    )

    # -- commit ------------------------------------------------------------
    commit_parser = subparsers.add_parser("commit", help="Create a new commit")
    commit_parser.add_argument(
        "-m", "--message", required=True, help="Commit message"
    )
    commit_parser.add_argument(
        "--author", help="Author name and email (default: PyGit user)"
    )

    # -- checkout ----------------------------------------------------------
    checkout_parser = subparsers.add_parser(
        "checkout", help="Switch to (or create) a branch"
    )
    checkout_parser.add_argument("branch", help="Branch to switch to")
    checkout_parser.add_argument(
        "-b",
        "--create-branch",
        action="store_true",
        help="Create the branch before switching",
    )

    # -- branch ------------------------------------------------------------
    branch_parser = subparsers.add_parser(
        "branch", help="List, create, or delete branches"
    )
    branch_parser.add_argument("name", nargs="?", help="Branch name")
    branch_parser.add_argument(
        "-d", "--delete", action="store_true", help="Delete the branch"
    )

    # -- log ---------------------------------------------------------------
    log_parser = subparsers.add_parser("log", help="Show commit history")
    log_parser.add_argument(
        "-n",
        "--max-count",
        type=int,
        default=10,
        help="Maximum number of commits to show (default: 10)",
    )

    # -- status ------------------------------------------------------------
    subparsers.add_parser("status", help="Show repository status")

    return parser


# ---------------------------------------------------------------------------
#  Command dispatch
# ---------------------------------------------------------------------------

def _require_repo(repo: Repository) -> bool:
    """
    Check that a ``.git`` directory exists.

    Prints an error and returns ``False`` if the repository is not initialized.
    """
    if not repo.git_dir.exists():
        print("fatal: not a git repository (or any of the parent directories): .git")
        return False
    return True


def run(argv: Optional[List[str]] = None) -> None:
    """
    Parse command-line arguments and execute the corresponding Git operation.

    Args:
        argv: Argument list (defaults to ``sys.argv[1:]``).
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return

    repo = Repository()

    try:
        if args.command == "init":
            if not repo.init():
                print("Repository already exists")

        elif args.command == "add":
            if not _require_repo(repo):
                return
            for path in args.paths:
                repo.add_path(path)

        elif args.command == "commit":
            if not _require_repo(repo):
                return
            author = args.author or "PyGit user <user@pygit.com>"
            repo.commit(args.message, author)

        elif args.command == "checkout":
            if not _require_repo(repo):
                return
            repo.checkout(args.branch, args.create_branch)

        elif args.command == "branch":
            if not _require_repo(repo):
                return
            repo.branch(args.name, args.delete)

        elif args.command == "log":
            if not _require_repo(repo):
                return
            repo.log(args.max_count)

        elif args.command == "status":
            if not _require_repo(repo):
                return
            repo.status()

    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)
