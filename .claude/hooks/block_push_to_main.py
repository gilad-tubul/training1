#!/usr/bin/env python3
"""Claude Code PreToolUse hook: block `git push` to protected branches.

Reads the hook's JSON input on stdin. If the Bash command would push to a
protected branch, prints the reason to stderr and exits with code 2, which makes
Claude Code cancel the command and show the reason to Claude. Otherwise exits 0.
"""

import json
import shlex
import subprocess
import sys

PROTECTED = {"main", "master"}
SEPARATORS = {";", "&&", "||", "|", "&", "\n", "(", ")"}
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
PUSH_OPTIONS_WITH_VALUE = {"--repo", "-o", "--push-option", "--receive-pack", "--exec"}
PUSH_ALL_FLAGS = {"--all", "--mirror", "--branches"}


def main():
    data = json.load(sys.stdin)
    command = data.get("tool_input", {}).get("command", "")
    reason = check(command, data.get("cwd") or ".")
    if reason:
        print(
            f"Blocked: {reason}. This project never pushes to {'/'.join(sorted(PROTECTED))} "
            "(see CLAUDE.md). Commit on a branch, push that branch, and open a pull request.",
            file=sys.stderr,
        )
        return 2
    return 0


def check(command, cwd):
    """Return why `command` pushes to a protected branch, or None."""
    for segment in _segments(command):
        reason = _check_git_push(segment, cwd)
        if reason:
            return reason
    return None


def _segments(command):
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    segment = []
    try:
        for token in lexer:
            if token in SEPARATORS or set(token) <= set(";&|()"):
                if segment:
                    yield segment
                segment = []
            else:
                segment.append(token)
    except ValueError:  # unbalanced quotes: fall back to plain splitting
        segment = command.split()
    if segment:
        yield segment


def _check_git_push(tokens, cwd):
    # Find `git`, possibly after `cd dir`-free prefixes like `env X=1` or `sudo`.
    while tokens and tokens[0] != "git" and not tokens[0].endswith("/git"):
        tokens = tokens[1:]
    if not tokens:
        return None
    args, repo_dir = tokens[1:], cwd
    while args and args[0].startswith("-"):  # git's own options, e.g. -C path
        option = args.pop(0)
        if option in GIT_OPTIONS_WITH_VALUE and args:
            value = args.pop(0)
            if option == "-C":
                repo_dir = value
    if not args or args[0] != "push":
        return None

    positional, push_all = [], False
    args = args[1:]
    while args:
        arg = args.pop(0)
        if arg in PUSH_ALL_FLAGS:
            push_all = True
        elif arg in PUSH_OPTIONS_WITH_VALUE:
            if args:
                args.pop(0)
        elif not arg.startswith("-") or arg == "-":
            positional.append(arg)
    if push_all:
        return "`git push --all/--mirror` would include protected branches"

    refspecs = positional[1:]  # the first positional is the remote
    if not refspecs:
        branch = _current_branch(repo_dir)
        if branch in PROTECTED:
            return f"`git push` without a branch name pushes the current branch, {branch!r}"
        return None
    for refspec in refspecs:
        source, _, destination = refspec.lstrip("+").partition(":")
        target = destination if destination else source
        if target in ("HEAD", "@") or (not target and source in ("HEAD", "@")):
            target = _current_branch(repo_dir)
        target = target.removeprefix("refs/heads/")
        if target in PROTECTED:
            return f"`{refspec}` pushes to the protected branch {target!r}"
    return None


def _current_branch(repo_dir):
    try:
        result = subprocess.run(
            ["git", "-C", repo_dir, "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


if __name__ == "__main__":
    sys.exit(main())
