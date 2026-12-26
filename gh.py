"""Client HTTP minimal pour l'API GitHub : retry/backoff sur 429/5xx, logging."""

import logging
import time

import requests

log = logging.getLogger("bounty-broker")
RETRY_STATUS = {429, 500, 502, 503, 504}
_METHODS = {"GET": "get", "POST": "post", "PATCH": "patch", "PUT": "put", "DELETE": "delete"}


def request(method, url, headers, retries=3, backoff=1.5, **kwargs):
    """Requête avec retry exponentiel sur 429/5xx et erreurs réseau."""
    fn = getattr(requests, _METHODS[method])
    last = None
    for attempt in range(retries + 1):
        try:
            resp = fn(url, headers=headers, timeout=30, **kwargs)
        except requests.RequestException as exc:  # réseau
            last = exc
        else:
            status = getattr(resp, "status_code", 200)
            if status not in RETRY_STATUS:
                raiser = getattr(resp, "raise_for_status", None)
                if raiser:
                    raiser()
                return resp
            last = requests.HTTPError(f"{status} {url}", response=resp)
        if attempt < retries:
            wait = backoff * (2**attempt)
            log.warning("%s %s → %s (retry dans %.1fs)", method, url, last, wait)
            time.sleep(wait)
    raise last


def get_json(url, headers, params=None, retries=3):
    return request("GET", url, headers, retries=retries, params=params).json()


def post_json(url, headers, payload, retries=2):
    return request("POST", url, headers, retries=retries, json=payload)


def patch_json(url, headers, payload, retries=2):
    return request("PATCH", url, headers, retries=retries, json=payload)


def put_json(url, headers, payload, retries=2):
    return request("PUT", url, headers, retries=retries, json=payload)
