"""Printing messages with the program's spacing, so the output is easy to read:
one empty line between points and two empty lines between topics.

A point is one message, together with the indented lines that belong to it
(print those with plain print() right after it). The empty lines before the first
point and after the last one are printed by `cli.start()`.
"""

import sys

_started = False      # has a point been printed yet? The first one needs no empty line before it.
_new_topic = False    # does the next point start a new topic?


def topic() -> None:
    """Start a new topic: the next point gets two empty lines before it instead of one."""
    global _new_topic
    _new_topic = True


def point(text: str, err: bool = False) -> None:
    """Print a message after one empty line, or two if it starts a topic."""
    stream = sys.stderr if err else sys.stdout
    _write_space(stream)
    print(text, file=stream, flush=True)


def space() -> None:
    """Print only the empty lines a point would get: for a progress bar, which counts as a point.
    Progress bars are written to stderr, so the empty lines go there too."""
    _write_space(sys.stderr)
    sys.stderr.flush()


def _write_space(stream) -> None:
    global _started, _new_topic
    if _started:
        stream.write("\n\n" if _new_topic else "\n")
    _started = True
    _new_topic = False
