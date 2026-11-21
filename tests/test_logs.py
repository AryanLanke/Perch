"""red/logs.py: the rotating file handler and moving an oversized outside log aside. No real logs."""

import logging
from logging.handlers import RotatingFileHandler

from red.logs import configure, move_aside, rotating_handler


def test_a_handler_rotates_and_keeps_the_backups(tmp_path):
    path = tmp_path / "red.log"
    handler = rotating_handler(path, max_bytes=400, backups=2)
    logger = logging.getLogger("red.test.logs.rotate")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.propagate = False
    try:
        for i in range(20):
            logger.info("line %d: %s", i, "x" * 60)
    finally:
        logger.removeHandler(handler)
        handler.close()
    assert path.exists() and (tmp_path / "red.log.1").exists()
    assert not (tmp_path / "red.log.3").exists()          # two backups, as asked
    assert len(path.read_text(encoding="utf-8").splitlines()) < 20


def test_configure_puts_the_root_logger_on_a_rotating_file(tmp_path):
    path = tmp_path / "sub" / "red.log"
    handler = configure(path)
    root = logging.getLogger()
    try:
        assert handler in root.handlers
        assert isinstance(handler, RotatingFileHandler)
        logging.getLogger("red.test.logs.configure").info("hello from the test")
    finally:
        root.removeHandler(handler)
        handler.close()
    assert "hello from the test" in path.read_text(encoding="utf-8")


def test_a_big_outside_log_is_moved_aside(tmp_path):
    path = tmp_path / "ollama.log"
    path.write_text("x" * 500, encoding="utf-8")
    assert move_aside(path, max_bytes=100) is True
    assert not path.exists() and (tmp_path / "ollama.log.old").read_text() == "x" * 500
    # a second big one replaces the old copy instead of piling up
    path.write_text("y" * 500, encoding="utf-8")
    assert move_aside(path, max_bytes=100) is True
    assert (tmp_path / "ollama.log.old").read_text() == "y" * 500


def test_a_small_or_missing_log_is_left_alone(tmp_path):
    path = tmp_path / "ollama.log"
    assert move_aside(path, max_bytes=100) is False         # nothing there
    path.write_text("small", encoding="utf-8")
    assert move_aside(path, max_bytes=100) is False
    assert path.read_text() == "small"
