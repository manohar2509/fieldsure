"""Shared stock freshness policy for Core rules and the Worker mirror."""
from datetime import timedelta

STOCK_MIRROR_FRESH_FOR = timedelta(seconds=60)
