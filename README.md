<p align="center">
  <h1 align="center">🔀 PyGit</h1>
  <p align="center">
    <strong>A from-scratch Git implementation in pure Python — zero external dependencies.</strong>
  </p>
  <p align="center">
    <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.7%2B-blue?logo=python&logoColor=white" alt="Python 3.7+"></a>
    <a href="#license"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License"></a>
    <a href="https://youtu.be/g2cfjDENSyw"><img src="https://img.shields.io/badge/YouTube-tutorial-red?logo=youtube&logoColor=white" alt="YouTube Tutorial"></a>
  </p>
</p>

---

## 📖 What is PyGit?

PyGit is a **hands-on, educational re-implementation** of Git's core internals.
It faithfully reproduces the object model, staging area, branching, and commit
history that power every real Git repository — all in **~600 lines of
well-documented Python** with **no external dependencies**.

> **🎬 Watch the full build tutorial → [youtube.com/watch?v=g2cfjDENSyw](https://youtu.be/g2cfjDENSyw)**

---

## ✨ Features

| Feature | Command | Description |
|---|---|---|
| **Init** | `pygit init` | Create a new `.git` directory with objects, refs, HEAD, and index |
| **Add** | `pygit add <paths…>` | Stage files and directories (recursive) into the index |
| **Commit** | `pygit commit -m "msg"` | Snapshot the staging area into a tree + commit object |
| **Checkout** | `pygit checkout [-b] <branch>` | Switch branches (and optionally create a new one) |
| **Branch** | `pygit branch [name] [-d]` | List, create, or delete branches |
| **Log** | `pygit log [-n N]` | Walk the commit chain and print history |
| **Status** | `pygit status` | Show staged, unstaged, untracked, and deleted files |

---

## 🏗️ Architecture

```
pygit/                          ← Python package
├── __init__.py                 ← Public API re-exports
├── objects.py                  ← GitObject, Blob, Tree, Commit
├── repository.py               ← Repository class (all operations)
└── cli.py                      ← argparse CLI & command dispatch
main.py                         ← Thin entry-point script
README.md                       ← You are here
```

### Object Model

```
┌────────────┐       ┌────────────┐       ┌────────────┐
│   Commit   │──────▶│    Tree    │──────▶│    Blob    │
│            │       │ (directory)│       │   (file)   │
│ tree_hash  │       │ entries[]  │       │  content   │
│ parents[]  │       │  ├─ mode   │       └────────────┘
│ author     │       │  ├─ name   │
│ message    │       │  └─ hash ──┤──▶ Blob or sub-Tree
└────────────┘       └────────────┘
```

Every object is stored as **zlib-compressed** data keyed by its **SHA-1 hash**.
The first two hex characters of the hash form a sub-directory, and the remaining
38 form the filename — identical to how real Git stores loose objects.

### `.git` Directory Layout

```
.git/
├── objects/          ← Content-addressed object store (blobs, trees, commits)
│   ├── ab/
│   │   └── cdef...  ← Compressed object with hash starting "ab"
│   └── ...
├── refs/
│   └── heads/        ← One file per branch, containing its tip commit hash
│       └── master
├── HEAD              ← Symbolic ref: "ref: refs/heads/master"
└── index             ← JSON staging area: { "path": "blob_hash", … }
```

---

## 🚀 Quick Start

### Prerequisites

- **Python 3.7+** — no `pip install` needed; PyGit uses only the standard library.

### Clone & Run

```bash
# 1. Clone this repository
git clone https://github.com/RivaanRanawat/git-clone-python.git
cd git-clone-python

# 2. Initialize a PyGit repo (creates .git/)
python main.py init

# 3. Stage a file
python main.py add README.md

# 4. Commit
python main.py commit -m "Initial commit"

# 5. Check status
python main.py status
```

---

## 💻 Usage Examples

### Initialize a Repository

```bash
$ python main.py init
Initialized empty Git repository in /path/to/.git
```

### Stage Files & Directories

```bash
# Single file
$ python main.py add main.py

# Entire directory (recursive)
$ python main.py add src/

# Multiple paths at once
$ python main.py add file1.py file2.py tests/
```

### Create a Commit

```bash
$ python main.py commit -m "Add feature X"
Created commit a1b2c3d4...  on branch master

# With a custom author
$ python main.py commit -m "Fix bug" --author "Jane Doe <jane@example.com>"
```

### Branch Management

```bash
# List all branches (* marks the current one)
$ python main.py branch
* master
  feature-login

# Create a new branch and switch to it
$ python main.py checkout -b feature-login

# Switch to an existing branch
$ python main.py checkout master

# Delete a branch
$ python main.py branch feature-login -d
```

### View Commit History

```bash
$ python main.py log -n 5
commit a1b2c3d4e5f6...
Author: PyGit user <user@pygit.com>
Date: Mon Jan  1 00:00:00 2026

    Add feature X

commit 9f8e7d6c5b4a...
Author: PyGit user <user@pygit.com>
Date: Sun Dec 31 23:00:00 2025

    Initial commit
```

### Check Repository Status

```bash
$ python main.py status
On branch master

Changes to be committed:
   new file: src/utils.py

Changes not staged for commit:
   modified: main.py

Untracked files:
   notes.txt
```

---

## 🔍 How It Works

### 1. Object Storage

Files are stored as **Blob** objects — the raw content is prepended with a header
(`blob <size>\0`), SHA-1 hashed, and then zlib-compressed to disk.
The hash determines the storage path: `.git/objects/ab/cdef0123…`.
Because the hash is content-based, identical files are automatically deduplicated.

### 2. Staging (Index)

`git add` reads a file, creates a Blob, stores it, and records the mapping
`"relative/path" → "blob_hash"` in `.git/index` (a JSON file in this
implementation; real Git uses a binary format).

### 3. Committing

`git commit` converts the flat index into a hierarchy of **Tree** objects
(one per directory), creates a **Commit** object that references the root tree
and the previous commit, stores everything, and advances the branch pointer.

### 4. Branching & Checkout

A branch is simply a file under `.git/refs/heads/` containing a commit hash.
`checkout` updates `HEAD`, removes the previous branch's files, and restores
the target branch's tree to the working directory.

---

## 🧩 Module Reference

| Module | Responsibility |
|---|---|
| [`pygit/objects.py`](pygit/objects.py) | `GitObject` base class + `Blob`, `Tree`, `Commit` — hashing, serialization, parsing |
| [`pygit/repository.py`](pygit/repository.py) | `Repository` — init, add, commit, checkout, branch, log, status |
| [`pygit/cli.py`](pygit/cli.py) | `argparse` parser construction + command dispatch |
| [`main.py`](main.py) | Thin entry point — calls `pygit.cli.run()` |

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b my-feature`
3. Commit your changes: `git commit -m "Add my feature"`
4. Push and open a Pull Request

---

## 📄 License

This project is open-source and available under the [MIT License](LICENSE).

---

<p align="center">
  Built for learning 🧠 — Star ⭐ the repo if you found it useful!
</p>
