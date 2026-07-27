"""Minimal ANSI color helpers for terminal output.

Windows 10+ supports ANSI escape sequences natively.  No dependencies needed.
"""


def _c(code: str, text: str) -> str:
    return f"{code}{text}\033[0m"


def bold(text: str) -> str:
    return _c("\033[1m", text)


def dim(text: str) -> str:
    return _c("\033[2m", text)


def green(text: str) -> str:
    return _c("\033[32m", text)


def yellow(text: str) -> str:
    return _c("\033[33m", text)


def red(text: str) -> str:
    return _c("\033[31m", text)


def cyan(text: str) -> str:
    return _c("\033[36m", text)


def magenta(text: str) -> str:
    return _c("\033[35m", text)


def header(text: str) -> str:
    """Section separator header — bold cyan."""
    return bold(cyan(f"\n{'=' * 60}\n{text}\n{'=' * 60}"))


def ok(text: str) -> str:
    """Success / positive action — bold green."""
    return bold(green(text))


def warn(text: str) -> str:
    """Warning — bold yellow."""
    return bold(yellow(text))


def fail(text: str) -> str:
    """Error — bold red."""
    return bold(red(text))
