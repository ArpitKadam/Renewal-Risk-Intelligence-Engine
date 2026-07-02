import logging
import sys


def get_logger(name: str) -> logging.Logger:

    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    from config.settings import settings

    logger.setLevel(settings.log_level)
    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.propagate = False
    return logger
