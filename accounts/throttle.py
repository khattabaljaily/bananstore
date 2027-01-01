"""Counts tries per key inside a time window, in a file cache that every worker process shares. An IPv6 visitor counts per /64
network. When the folder cannot be written the try is allowed: a broken counter must not close the shop."""
import ipaddress
import logging
import time

from django.core.cache import caches

from .geoip import get_client_ip

logger = logging.getLogger(__name__)


def address(request):
    ip = get_client_ip(request) or 'none'
    try:
        parsed = ipaddress.ip_address(ip)
    except ValueError:
        return 'invalid'
    return str(ipaddress.ip_network(f'{parsed}/64', strict=False)) if parsed.version == 6 else str(parsed)


def over(kind, who, limit, window=3600):
    """Count one try of `kind` by `who`; True when it is over the limit."""
    key, now = f'throttle:{kind}:{str(who).lower()}', time.time()
    try:
        count, ends = caches['counters'].get(key) or (0, now + window)
        if ends <= now:
            count, ends = 0, now + window
        caches['counters'].set(key, (count + 1, ends), timeout=int(ends - now) + 1)
    except OSError:
        logger.exception('Could not count "%s"', kind)
        return False
    return count + 1 > limit
