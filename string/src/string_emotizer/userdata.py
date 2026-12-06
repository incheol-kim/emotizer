"""Where what the owner makes with the program is kept: the libraries that were measured, the
material and the results of a style of one's own.

It is a folder beside the program (string/user/, not in git), or the folder the environment
variable STRING_EMOTIZER_HOME names. Nothing in it is fetched or sent anywhere.
"""

import os
from pathlib import Path


def home() -> Path:
    given = os.environ.get("STRING_EMOTIZER_HOME")
    return Path(given) if given else Path(__file__).resolve().parents[2] / "user"
