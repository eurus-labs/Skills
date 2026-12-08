"""The one place logging is configured."""

import logging

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def get_logger(name):
    logger = logging.getLogger(name)
    if not logging.getLogger().handlers:
        logging.basicConfig(format=_FORMAT, level=logging.INFO)
    return logger
