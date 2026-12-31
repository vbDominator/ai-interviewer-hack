"""Small shared helpers: file reading, text normalising, git access. Standard library only."""
import re
import subprocess


def read_text(path):
    """Read a file the way the harness does: UTF-8, invalid bytes replaced."""
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def norm(text):
    """Collapse whitespace. The harness ignores whitespace differences when it checks quotes."""
    return " ".join(text.split())


def has_text(value):
    return re.search(r"\S", value) is not None


def split_lines(text):
    """Lines as the harness counts them: split at \\n only, trailing empty piece dropped."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


class Git(object):
    """Read-only git access to one repository (branch main)."""

    def __init__(self, path):
        self.path = path

    def run(self, *args, **kw):
        done = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", self.path] + list(args),
            input=kw.get("input"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if done.returncode != 0:
            raise RuntimeError("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()))
        return done.stdout

    def text(self, *args, **kw):
        return self.run(*args, **kw).decode("utf-8", "replace")