"""The privacy check in scripts/check.py: what it searches, and what it must not skip.

Each test builds a throwaway git repo and points the check at it, with a
private pattern file of made-up tokens. No real identifier appears here, so
this file cannot trip the check it tests.
"""

import importlib.util
import pathlib
import subprocess

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "check.py"
TOKEN = "zq-made-up-league"


@pytest.fixture
def check(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("check_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    patterns = tmp_path / "private-patterns.txt"
    patterns.write_text(f"# a comment, then a blank line\n\n{TOKEN}\n")
    monkeypatch.setattr(mod, "ROOT", repo)
    monkeypatch.setattr(mod, "PRIVATE_FILE", patterns)
    return mod


def put(repo, name, data, track=True):
    path = repo / name
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    if track:
        subprocess.run(["git", "-C", str(repo), "add", name], check=True)


def test_a_private_token_in_a_tracked_file_fails(check, capsys):
    put(check.ROOT, "notes.md", f"first line\nour league is {TOKEN}\n")
    assert check.check_privacy() is False
    assert "notes.md:2" in capsys.readouterr().out


def test_a_binary_file_is_searched_not_skipped(check, capsys):
    # The regression: a committed .coverage database (SQLite, so not UTF-8)
    # full of home paths passed, because undecodable files were skipped.
    put(check.ROOT, ".coverage",
        b"SQLite format 3\0" + b"\0" * 32 + TOKEN.encode() + b"\0\x01")
    assert check.check_privacy() is False
    assert ".coverage:(binary)" in capsys.readouterr().out


def test_untracked_files_are_searched_but_ignored_ones_are_not(check):
    put(check.ROOT, ".gitignore", "local.txt\n")
    put(check.ROOT, "local.txt", TOKEN, track=False)
    assert check.check_privacy() is True        # ignored: it never leaves
    put(check.ROOT, "draft.txt", TOKEN, track=False)
    assert check.check_privacy() is False       # one `git add` from a push


def test_without_a_private_file_it_warns_and_still_searches_generic(
        check, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(check, "PRIVATE_FILE", tmp_path / "missing.txt")
    put(check.ROOT, "notes.md", TOKEN)
    assert check.check_privacy() is True
    out = capsys.readouterr().out
    assert "warn" in out and "only the generic ones" in out
    put(check.ROOT, "paths.md", "/ho" + "me/someone/project/")
    assert check.check_privacy() is False


def test_a_line_that_is_not_a_regex_fails(check, capsys):
    check.PRIVATE_FILE.write_text("(unclosed\n")
    assert check.check_privacy() is False
    assert "not regexes" in capsys.readouterr().out
