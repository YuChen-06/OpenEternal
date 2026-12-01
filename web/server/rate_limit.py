"""Shared rate limiter instance for the web server."""

import os

from slowapi import Limiter
from slowapi.util import get_remote_address

# Read default from env var, fallback to "60/minute"
_default_limit = os.getenv("OPENETERNAL_RATE_LIMIT_DEFAULT", "60/minute")
limiter = Limiter(key_func=get_remote_address, default_limits=[_default_limit])
