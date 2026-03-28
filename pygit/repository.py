"""
Repository Management
======================

This module contains the ``Repository`` class, which is the central
coordinator for all Git operations.  It manages the ``.git`` directory
layout and exposes high-level methods that mirror familiar Git commands:

    init, add, commit, checkout, branch, log, status

Directory layout created by ``init()``::

    .git/
    ├── objects/    # Content-addressed object store
    ├── refs/
    │   └── heads/ # Branch tip pointers (one file per branch)
    ├── HEAD       # Symbolic ref to current branch
    └── index      # JSON staging area (simplified vs. real Git)
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional, Set

from pygit.objects import Blob, Commit, GitObject, Tree


class Repository:
    """
    Represents a PyGit repository rooted at *path*.

    All state is stored under ``<path>/.git/``.  The class methods
    correspond to the porcelain commands exposed by the CLI.
    """

    # ------------------------------------------------------------------ #
    #  Construction & directory layout                                     #
    # ------------------------------------------------------------------ #

    def __init__(self, path: str = ".") -> None:
        """
        Bind to an existing (or future) repository at *path*.

        This does **not** create any files; call :meth:`init` for that.

        Args:
            path: Working directory root.  Defaults to the current directory.
        """
        self.path = Path(path).resolve()
        self.git_dir = self.path / ".git"

        # Sub-directories inside .git
        self.objects_dir = self.git_dir / "objects"
        self.ref_dir = self.git_dir / "refs"
        self.heads_dir = self.ref_dir / "heads"

        # Special files
        self.head_file = self.git_dir / "HEAD"
        self.index_file = self.git_dir / "index"

    # ------------------------------------------------------------------ #
    #  Repository initialization                                           #
    # ------------------------------------------------------------------ #

    def init(self) -> bool:
        """
        Create a fresh ``.git`` directory structure and initialize HEAD.

        Returns:
            ``True`` if a new repository was created, ``False`` if one
            already exists at this path.
        """
        if self.git_dir.exists():
            return False

        # Create the essential directory skeleton
        self.git_dir.mkdir()
        self.objects_dir.mkdir()
        self.ref_dir.mkdir()
        self.heads_dir.mkdir()

        # Point HEAD at the default "master" branch (symbolic ref)
        self.head_file.write_text("ref: refs/heads/master\n")

        # Start with an empty staging area
        self.save_index({})

        print(f"Initialized empty Git repository in {self.git_dir}")
        return True

    # ------------------------------------------------------------------ #
    #  Object store helpers                                                #
    # ------------------------------------------------------------------ #

    def store_object(self, obj: GitObject) -> str:
        """
        Persist a ``GitObject`` into the object database.

        Objects are stored content-addressed: the first two hex characters
        of the SHA-1 hash form a sub-directory, and the remaining 38
        characters form the filename.  If the object already exists on
        disk it is not rewritten.

        Args:
            obj: The ``GitObject`` to store.

        Returns:
            The 40-character hex SHA-1 of the stored object.
        """
        obj_hash = obj.hash()
        obj_dir = self.objects_dir / obj_hash[:2]
        obj_file = obj_dir / obj_hash[2:]

        if not obj_file.exists():
            obj_dir.mkdir(exist_ok=True)
            obj_file.write_bytes(obj.serialize())

        return obj_hash

    def load_object(self, obj_hash: str) -> GitObject:
        """
        Read and deserialize an object from the object database.

        Args:
            obj_hash: The 40-character hex SHA-1 hash of the object.

        Returns:
            The deserialized ``GitObject``.

        Raises:
            FileNotFoundError: If no object with this hash exists.
        """
        obj_dir = self.objects_dir / obj_hash[:2]
        obj_file = obj_dir / obj_hash[2:]

        if not obj_file.exists():
            raise FileNotFoundError(f"Object {obj_hash} not found")

        return GitObject.deserialize(obj_file.read_bytes())

    # ------------------------------------------------------------------ #
    #  Index (staging area) management                                     #
    # ------------------------------------------------------------------ #

    def load_index(self) -> Dict[str, str]:
        """
        Read the staging area from disk.

        The index is stored as a JSON mapping of
        ``{ relative_path: blob_hash }``.

        Returns:
            A dictionary of staged file paths to their blob SHA-1 hashes.
        """
        if not self.index_file.exists():
            return {}

        try:
            return json.loads(self.index_file.read_text())
        except (json.JSONDecodeError, ValueError):
            return {}

    def save_index(self, index: Dict[str, str]) -> None:
        """
        Write the staging area to disk.

        Args:
            index: Dictionary mapping relative file paths to blob hashes.
        """
        self.index_file.write_text(json.dumps(index, indent=2))

    # ------------------------------------------------------------------ #
    #  git add                                                             #
    # ------------------------------------------------------------------ #

    def add_path(self, path: str) -> None:
        """
        Stage a file or directory for the next commit.

        Dispatches to :meth:`_add_file` or :meth:`_add_directory` based on
        whether *path* points to a file or directory.

        Args:
            path: Relative path (from the repo root) to stage.

        Raises:
            FileNotFoundError: If *path* does not exist.
            ValueError: If *path* is neither a regular file nor a directory.
        """
        full_path = self.path / path

        if not full_path.exists():
            raise FileNotFoundError(f"Path {path} not found")

        if full_path.is_file():
            self._add_file(path)
        elif full_path.is_dir():
            self._add_directory(path)
        else:
            raise ValueError(f"{path} is neither a file nor a directory")

    def _add_file(self, path: str) -> None:
        """
        Stage a single file.

        1. Read the file content.
        2. Create a Blob object from the content.
        3. Store the Blob in the object database.
        4. Record the blob hash in the index.

        Args:
            path: Relative path to the file.
        """
        full_path = self.path / path

        if not full_path.exists():
            raise FileNotFoundError(f"Path {path} not found")

        content = full_path.read_bytes()
        blob = Blob(content)
        blob_hash = self.store_object(blob)

        # Update the staging area
        index = self.load_index()
        index[path] = blob_hash
        self.save_index(index)

        print(f"Added {path}")

    def _add_directory(self, path: str) -> None:
        """
        Recursively stage all files within a directory.

        Files inside ``.git/`` are automatically excluded.

        Args:
            path: Relative path to the directory.
        """
        full_path = self.path / path

        if not full_path.exists():
            raise FileNotFoundError(f"Directory {path} not found")
        if not full_path.is_dir():
            raise ValueError(f"{path} is not a directory")

        index = self.load_index()
        added_count = 0

        for file_path in full_path.rglob("*"):
            if file_path.is_file():
                # Never stage anything inside the .git directory
                if ".git" in file_path.parts:
                    continue

                content = file_path.read_bytes()
                blob = Blob(content)
                blob_hash = self.store_object(blob)

                rel_path = str(file_path.relative_to(self.path))
                index[rel_path] = blob_hash
                added_count += 1

        self.save_index(index)

        if added_count > 0:
            print(f"Added {added_count} files from directory {path}")
        else:
            print(f"Directory {path} already up to date")

    # ------------------------------------------------------------------ #
    #  Tree construction (index → tree objects)                            #
    # ------------------------------------------------------------------ #

    def create_tree_from_index(self) -> str:
        """
        Convert the current staging area into a hierarchy of Tree objects.

        The flat index (``"dir/subdir/file" → hash``) is first grouped into
        a nested dictionary representing the directory structure, then
        recursively serialized into Tree objects bottom-up.

        Returns:
            The SHA-1 hex hash of the root Tree object.
        """
        index = self.load_index()

        if not index:
            # Empty staging area → store an empty tree and return its hash
            tree = Tree()
            return self.store_object(tree)

        # ── Step 1: Build a nested dict from the flat index ──
        #
        #   { "src": { "utils": { "helper.py": "<hash>" } },
        #     "README.md": "<hash>" }
        #
        dirs: Dict[str, dict] = {}
        files: Dict[str, str] = {}

        for file_path, blob_hash in index.items():
            parts = file_path.split("/")

            if len(parts) == 1:
                # File lives at the repository root
                files[parts[0]] = blob_hash
            else:
                # Walk into nested dicts, creating them as needed
                dir_name = parts[0]
                if dir_name not in dirs:
                    dirs[dir_name] = {}

                current = dirs[dir_name]
                for part in parts[1:-1]:
                    if part not in current:
                        current[part] = {}
                    current = current[part]

                current[parts[-1]] = blob_hash

        # ── Step 2: Recursively create Tree objects ──

        def _create_tree_recursive(entries_dict: Dict) -> str:
            """Create a Tree from a nested dict and return its stored hash."""
            tree = Tree()

            for name, value in entries_dict.items():
                if isinstance(value, str):
                    # Leaf node — a blob (regular file)
                    tree.add_entry("100644", name, value)
                elif isinstance(value, dict):
                    # Internal node — a sub-tree (directory)
                    subtree_hash = _create_tree_recursive(value)
                    tree.add_entry("40000", name, subtree_hash)

            return self.store_object(tree)

        # Merge root-level files and directories into a single dict
        root_entries = {**files, **{d: c for d, c in dirs.items()}}
        return _create_tree_recursive(root_entries)

    # ------------------------------------------------------------------ #
    #  Branch helpers                                                       #
    # ------------------------------------------------------------------ #

    def get_current_branch(self) -> str:
        """
        Determine the currently checked-out branch name.

        Reads the symbolic reference from ``.git/HEAD``.

        Returns:
            The branch name (e.g. ``"master"``), or ``"HEAD"`` when in
            detached-HEAD state.
        """
        if not self.head_file.exists():
            return "master"

        head_content = self.head_file.read_text().strip()
        if head_content.startswith("ref: refs/heads/"):
            return head_content[16:]

        return "HEAD"  # detached HEAD state

    def get_branch_commit(self, branch: str) -> Optional[str]:
        """
        Get the commit hash that a branch currently points to.

        Args:
            branch: Branch name.

        Returns:
            The 40-char hex commit hash, or ``None`` if the branch has
            no commits yet.
        """
        branch_file = self.heads_dir / branch

        if branch_file.exists():
            return branch_file.read_text().strip()

        return None

    def set_branch_commit(self, branch: str, commit_hash: str) -> None:
        """
        Update a branch to point to a new commit.

        Args:
            branch:      Branch name.
            commit_hash: The 40-char hex SHA-1 of the target commit.
        """
        branch_file = self.heads_dir / branch
        branch_file.write_text(commit_hash + "\n")

    # ------------------------------------------------------------------ #
    #  git commit                                                          #
    # ------------------------------------------------------------------ #

    def commit(
        self,
        message: str,
        author: str = "PyGit User <user@pygit.com>",
    ) -> Optional[str]:
        """
        Create a new commit from the current staging area.

        Steps:
            1. Build a tree from the index.
            2. Check for an empty index or an unchanged tree (no-op).
            3. Create a Commit object linking to the tree and parent.
            4. Update the branch pointer and clear the staging area.

        Args:
            message: The commit message.
            author:  Author identity string.

        Returns:
            The SHA-1 hex hash of the new commit, or ``None`` if there
            was nothing to commit.
        """
        tree_hash = self.create_tree_from_index()

        current_branch = self.get_current_branch()
        parent_commit = self.get_branch_commit(current_branch)
        parent_hashes = [parent_commit] if parent_commit else []

        # Guard: nothing staged
        index = self.load_index()
        if not index:
            print("nothing to commit, working tree clean")
            return None

        # Guard: tree unchanged from the last commit
        if parent_commit:
            parent_obj = self.load_object(parent_commit)
            parent_data = Commit.from_content(parent_obj.content)
            if tree_hash == parent_data.tree_hash:
                print("nothing to commit, working tree clean")
                return None

        new_commit = Commit(
            tree_hash=tree_hash,
            parent_hashes=parent_hashes,
            author=author,
            committer=author,
            message=message,
        )
        commit_hash = self.store_object(new_commit)

        # Advance the branch pointer and clear the staging area
        self.set_branch_commit(current_branch, commit_hash)
        self.save_index({})

        print(f"Created commit {commit_hash} on branch {current_branch}")
        return commit_hash

    # ------------------------------------------------------------------ #
    #  git checkout                                                        #
    # ------------------------------------------------------------------ #

    def checkout(self, branch: str, create_branch: bool = False) -> None:
        """
        Switch the working directory to *branch*, optionally creating it.

        High-level flow:
            1. Determine which files belong to the *current* branch so
               they can be removed from the working directory.
            2. If *create_branch* is ``True`` and the branch does not exist,
               create it pointing at the current commit.
            3. Update HEAD to the target branch.
            4. Restore the working directory to the target branch's tree.

        Args:
            branch:        Name of the target branch.
            create_branch: If ``True``, create the branch before switching.
        """
        # -- 1. Identify files tracked by the current branch ---------------
        previous_branch = self.get_current_branch()
        files_to_clear: Set[str] = set()

        try:
            previous_commit_hash = self.get_branch_commit(previous_branch)
            if previous_commit_hash:
                prev_commit_obj = self.load_object(previous_commit_hash)
                prev_commit = Commit.from_content(prev_commit_obj.content)
                if prev_commit.tree_hash:
                    files_to_clear = self._get_files_from_tree(prev_commit.tree_hash)
        except Exception:
            files_to_clear = set()

        # -- 2. Create or validate the target branch -----------------------
        branch_file = self.heads_dir / branch
        if not branch_file.exists():
            if create_branch:
                if previous_commit_hash:
                    self.set_branch_commit(branch, previous_commit_hash)
                    print(f"Created new branch {branch}")
                else:
                    print("No commits yet, cannot create a branch")
                    return
            else:
                print(f"Branch '{branch}' not found.")
                print(
                    f"Use 'python main.py checkout -b {branch}' to create "
                    "and switch to a new branch."
                )
                return

        # -- 3. Update HEAD ------------------------------------------------
        self.head_file.write_text(f"ref: refs/heads/{branch}\n")

        # -- 4. Restore the working directory ------------------------------
        self._restore_working_directory(branch, files_to_clear)
        print(f"Switched to branch {branch}")

    # ------------------------------------------------------------------ #
    #  git branch                                                          #
    # ------------------------------------------------------------------ #

    def branch(self, branch_name: Optional[str] = None, delete: bool = False) -> None:
        """
        List, create, or delete branches.

        - No *branch_name* → list all branches (current one marked with ``*``).
        - *branch_name* given → create a new branch from the current commit.
        - *delete* + *branch_name* → delete the named branch.

        Args:
            branch_name: Name of the branch to create or delete.
            delete:      If ``True``, delete the branch instead of creating.
        """
        # -- Delete --------------------------------------------------------
        if delete and branch_name:
            branch_file = self.heads_dir / branch_name
            if branch_file.exists():
                branch_file.unlink()
                print(f"Deleted branch {branch_name}")
            else:
                print(f"Branch {branch_name} not found")
            return

        current_branch = self.get_current_branch()

        # -- Create --------------------------------------------------------
        if branch_name:
            current_commit = self.get_branch_commit(current_branch)
            if current_commit:
                self.set_branch_commit(branch_name, current_commit)
                print(f"Created branch {branch_name}")
            else:
                print("No commits yet, cannot create a new branch")
            return

        # -- List ----------------------------------------------------------
        branches = sorted(
            f.name
            for f in self.heads_dir.iterdir()
            if f.is_file() and not f.name.startswith(".")
        )

        for name in branches:
            marker = "* " if name == current_branch else "  "
            print(f"{marker}{name}")

    # ------------------------------------------------------------------ #
    #  git log                                                             #
    # ------------------------------------------------------------------ #

    def log(self, max_count: int = 10) -> None:
        """
        Print the commit history of the current branch.

        Walks the parent chain starting from the branch tip and prints
        each commit's hash, author, date, and message.

        Args:
            max_count: Maximum number of commits to display.
        """
        current_branch = self.get_current_branch()
        commit_hash = self.get_branch_commit(current_branch)

        if not commit_hash:
            print("No commits yet!")
            return

        count = 0
        while commit_hash and count < max_count:
            commit_obj = self.load_object(commit_hash)
            commit_data = Commit.from_content(commit_obj.content)

            print(f"commit {commit_hash}")
            print(f"Author: {commit_data.author}")
            print(f"Date: {time.ctime(commit_data.timestamp)}")
            print(f"\n    {commit_data.message}\n")

            # Follow the first parent (linear history)
            commit_hash = (
                commit_data.parent_hashes[0] if commit_data.parent_hashes else None
            )
            count += 1

    # ------------------------------------------------------------------ #
    #  git status                                                          #
    # ------------------------------------------------------------------ #

    def status(self) -> None:
        """
        Display the current repository status.

        Reports four categories of files:
            1. **Staged** — in the index and different from the last commit.
            2. **Unstaged** — in the index but modified in the working dir.
            3. **Untracked** — present in the working dir but not in the
               index or last commit.
            4. **Deleted** — in the index but missing from the working dir.
        """
        current_branch = self.get_current_branch()
        print(f"On branch {current_branch}")

        index = self.load_index()
        current_commit_hash = self.get_branch_commit(current_branch)

        # Build an index representing the last committed state
        last_committed: Dict[str, str] = {}
        if current_commit_hash:
            try:
                commit_obj = self.load_object(current_commit_hash)
                commit_data = Commit.from_content(commit_obj.content)
                if commit_data.tree_hash:
                    last_committed = self._build_index_from_tree(
                        commit_data.tree_hash
                    )
            except (FileNotFoundError, ValueError):
                last_committed = {}

        # Hash every file in the working directory (excluding .git/)
        working_files: Dict[str, str] = {}
        for item in self._get_all_working_files():
            rel_path = str(item.relative_to(self.path))
            try:
                content = item.read_bytes()
                working_files[rel_path] = Blob(content).hash()
            except (OSError, PermissionError):
                continue

        # ── Categorize files ──

        staged = []
        unstaged = []
        untracked = []
        deleted = []

        # 1. Staged changes (index vs. last commit)
        for file_path in set(index.keys()) | set(last_committed.keys()):
            idx_hash = index.get(file_path)
            committed_hash = last_committed.get(file_path)

            if idx_hash and not committed_hash:
                staged.append(("new file", file_path))
            elif idx_hash and committed_hash and idx_hash != committed_hash:
                staged.append(("modified", file_path))

        # 2. Unstaged modifications (working dir vs. index)
        for file_path, working_hash in working_files.items():
            if file_path in index and working_hash != index[file_path]:
                unstaged.append(file_path)

        # 3. Untracked files
        for file_path in working_files:
            if file_path not in index and file_path not in last_committed:
                untracked.append(file_path)

        # 4. Deleted files (in index but missing from working dir)
        for file_path in index:
            if file_path not in working_files:
                deleted.append(file_path)

        # ── Print results ──

        if staged:
            print("\nChanges to be committed:")
            for status_label, fp in sorted(staged):
                print(f"   {status_label}: {fp}")

        if unstaged:
            print("\nChanges not staged for commit:")
            for fp in sorted(unstaged):
                print(f"   modified: {fp}")

        if untracked:
            print("\nUntracked files:")
            for fp in sorted(untracked):
                print(f"   {fp}")

        if deleted:
            print("\nDeleted files:")
            for fp in sorted(deleted):
                print(f"   deleted: {fp}")

        if not staged and not unstaged and not deleted and not untracked:
            print("\nnothing to commit, working tree clean")

    # ------------------------------------------------------------------ #
    #  Internal helpers                                                    #
    # ------------------------------------------------------------------ #

    def _get_files_from_tree(
        self, tree_hash: str, prefix: str = ""
    ) -> Set[str]:
        """
        Recursively collect all file paths referenced by a tree.

        Args:
            tree_hash: SHA-1 hex of the tree to walk.
            prefix:    Path prefix accumulated during recursion.

        Returns:
            A set of relative file paths (e.g. ``{"src/main.py", "README.md"}``).
        """
        files: Set[str] = set()
        try:
            tree_obj = self.load_object(tree_hash)
            tree = Tree.from_content(tree_obj.content)

            for mode, name, obj_hash in tree.entries:
                full_name = f"{prefix}{name}"
                if mode.startswith("100"):
                    # Regular file (blob)
                    files.add(full_name)
                elif mode.startswith("400"):
                    # Sub-directory (tree) — recurse
                    files.update(
                        self._get_files_from_tree(obj_hash, f"{full_name}/")
                    )
        except Exception as e:
            print(f"Warning: Could not read tree {tree_hash}: {e}")

        return files

    def _build_index_from_tree(
        self, tree_hash: str, prefix: str = ""
    ) -> Dict[str, str]:
        """
        Reconstruct a flat index mapping from a tree hierarchy.

        This is the inverse of :meth:`create_tree_from_index`: it walks
        the tree recursively and produces ``{ "path/to/file": blob_hash }``.

        Args:
            tree_hash: SHA-1 hex of the root tree.
            prefix:    Path prefix accumulated during recursion.

        Returns:
            A dict mapping relative file paths to their blob hashes.
        """
        index: Dict[str, str] = {}
        try:
            tree_obj = self.load_object(tree_hash)
            tree = Tree.from_content(tree_obj.content)

            for mode, name, obj_hash in tree.entries:
                full_name = f"{prefix}{name}"
                if mode.startswith("100"):
                    index[full_name] = obj_hash
                elif mode.startswith("400"):
                    sub_index = self._build_index_from_tree(
                        obj_hash, f"{full_name}/"
                    )
                    index.update(sub_index)
        except Exception as e:
            print(f"Warning: Could not read tree {tree_hash}: {e}")

        return index

    def _get_all_working_files(self) -> List[Path]:
        """
        List every regular file in the working directory, excluding ``.git/``.

        Returns:
            A list of absolute ``Path`` objects.
        """
        return [
            item
            for item in self.path.rglob("*")
            if item.is_file() and ".git" not in item.parts
        ]

    def _restore_tree(self, tree_hash: str, target_path: Path) -> None:
        """
        Recursively write the contents of a tree to the filesystem.

        Args:
            tree_hash:   SHA-1 hex of the tree to restore.
            target_path: Directory on disk to write into.
        """
        tree_obj = self.load_object(tree_hash)
        tree = Tree.from_content(tree_obj.content)

        for mode, name, obj_hash in tree.entries:
            file_path = target_path / name

            if mode.startswith("100"):
                # Regular file — write blob content
                blob_obj = self.load_object(obj_hash)
                file_path.write_bytes(blob_obj.content)
            elif mode.startswith("400"):
                # Sub-directory — create and recurse
                file_path.mkdir(exist_ok=True)
                self._restore_tree(obj_hash, file_path)

    def _restore_working_directory(
        self, branch: str, files_to_clear: Set[str]
    ) -> None:
        """
        Replace the working directory contents with those of *branch*.

        1. Remove files that were tracked by the previous branch.
        2. Write out the tree snapshot from the target branch's latest commit.
        3. Clear the staging area.

        Args:
            branch:         Name of the target branch.
            files_to_clear: Set of relative file paths to remove first.
        """
        target_commit_hash = self.get_branch_commit(branch)
        if not target_commit_hash:
            return

        # Remove files from the previous branch
        for rel_path in sorted(files_to_clear):
            file_path = self.path / rel_path
            try:
                if file_path.is_file():
                    file_path.unlink()
            except Exception:
                pass

        # Write out the target branch's files
        target_commit_obj = self.load_object(target_commit_hash)
        target_commit = Commit.from_content(target_commit_obj.content)

        if target_commit.tree_hash:
            self._restore_tree(target_commit.tree_hash, self.path)

        self.save_index({})
