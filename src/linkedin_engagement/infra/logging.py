"""Centralized logging configuration for LinkedIn Engagement.

Stack: standard logging + ANSI ColorFormatter.
Colors are enabled for TTY (Windows console + Linux/VPS terminal).
Default level is DEBUG, override via env LOG_LEVEL.
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timezone
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

LOG_NAME = "linkedin_engagement"

# ANSI Colors
_ANSI = {
    "RESET": "\033[0m",
    "GREY": "\033[90m",
    "BLUE": "\033[34m",
    "CYAN": "\033[36m",
    "GREEN": "\033[32m",
    "YELLOW": "\033[33m",
    "RED": "\033[31m",
    "BOLD": "\033[1m",
}

# Level labels -> Color
_LEVEL_COLOR = {
    logging.DEBUG: "\033[90m",  # dim grey
    logging.INFO: "\033[36m",  # cyan
    logging.WARNING: "\033[33m",  # yellow
    logging.ERROR: "\033[31m",  # red
    logging.CRITICAL: "\033[31m\033[1m",  # bold red
}

# Soft colors for message text (256-color ANSI)
_MSG_COLOR = {
    logging.DEBUG: "\033[38;5;245m",  # soft grey
    logging.INFO: "\033[38;5;114m",  # soft green
    logging.WARNING: "\033[38;5;179m",  # soft amber
    logging.ERROR: "\033[38;5;174m",  # soft red
    logging.CRITICAL: "\033[38;5;174m",  # soft red
}

_LEVEL_LABEL = {
    logging.DEBUG: "DEBUG",
    logging.INFO: "INFO",
    logging.WARNING: "WARN",
    logging.ERROR: "ERROR",
    logging.CRITICAL: "CRIT",
}


def _enable_windows_vt() -> None:
    """Enable VT processing in Windows console."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
    except Exception:  # noqa: BLE001
        pass


def _ensure_utf8_stdout() -> None:
    """Ensure stdout/stderr support UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


class ColorFormatter(logging.Formatter):
    """Format: timestamp  LEVEL  message"""

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")
        level_color = _LEVEL_COLOR.get(record.levelno, "")
        msg_color = _MSG_COLOR.get(record.levelno, "")
        label = _LEVEL_LABEL.get(record.levelno, record.levelname)
        reset = _ANSI["RESET"]
        msg = record.getMessage()
        return f"{_ANSI['GREY']}{ts}{reset} {level_color}{label:<5}{reset} {msg_color}{msg}{reset}"


def setup_logging(level: int | None = None) -> logging.Logger:
    """Initializes the centralized logger.

    LOG_LEVEL environment variable can be used to set the level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
    Defaults to DEBUG if not set.
    """
    _enable_windows_vt()
    _ensure_utf8_stdout()

    logger = logging.getLogger(LOG_NAME)
    if level is None:
        from linkedin_engagement.config import get_settings
        settings = get_settings()
        if hasattr(settings, 'log_level'):
            level = getattr(logging, settings.log_level.upper(), logging.INFO)
        else:
            env_level = os.environ.get("LOG_LEVEL", "").upper()
            level = getattr(logging, env_level, logging.INFO) if env_level else logging.INFO

    logger.setLevel(level)
    logger.propagate = False

    for h in list(logger.handlers):
        logger.removeHandler(h)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(ColorFormatter())
    logger.addHandler(handler)

    # File handler with daily rotation
    Path("logs").mkdir(parents=True, exist_ok=True)
    file_handler = TimedRotatingFileHandler(
        "logs/linkedin_engagement.log",
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s  %(levelname)-5s %(message)s", datefmt="%H:%M:%S"),
    )
    logger.addHandler(file_handler)

    return logger


def get_logger() -> logging.Logger:
    """Returns the centralized logger instance."""
    return logging.getLogger(LOG_NAME)


def setup_run_logging(settings) -> Path:
    """Set up logging to a timestamped file in logs/ for this run.
    Returns the path to the run-specific log file.
    """
    # Ensure main logger is set up
    setup_logging()

    log_dir = Path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = log_dir / f"sample_output_{timestamp}.txt"

    # Create a file handler for this specific run
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    file_handler.setFormatter(file_formatter)

    # Add to root logger so all loggers capture it
    root_logger = logging.getLogger()
    root_logger.addHandler(file_handler)
    root_logger.setLevel(logging.DEBUG)

    # Log the run start using the main logger
    logger = get_logger()
    logger.info("=" * 60)
    logger.info("LINKEDIN ENGAGEMENT WORKFLOW STARTED")
    logger.info(f"Account: {settings.linkedin_email}")
    logger.info(f"Headless: {settings.headless}")
    logger.info(f"Session mode: {settings.session_mode}")
    logger.info(f"Like count: {settings.like_count}")
    logger.info(f"Comment mode: {settings.comment_generation_mode} (count: {settings.comment_count})")
    logger.info("=" * 60)

    return log_file
