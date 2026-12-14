"""Settings for pytest: the production settings with a throwaway secret key."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-insecure-key")

from config.settings import *  # noqa: E402,F401,F403
