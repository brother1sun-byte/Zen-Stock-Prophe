"""Run unchanged Python regression assertions without external provider IO."""
import os
from pathlib import Path
import socket
import sys
import unittest
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from unittest.mock import patch

import requests
from curl_cffi import requests as curl_requests

ROOT = Path(__file__).resolve().parents[2]
LOOPBACK = {"127.0.0.1", "::1", "localhost"}

def is_local(value):
    return value in LOOPBACK or (isinstance(value, bytes) and value.decode() in LOOPBACK)

def guard_trace(event, args):
    if event == "socket.connect":
        address = args[1]
        if isinstance(address, tuple) and not is_local(address[0]):
            raise OSError("external socket disabled during regression")
    elif event == "socket.getaddrinfo" and args[0] is not None and not is_local(args[0]):
        raise OSError("external DNS disabled during regression")

if __name__ == "__main__":
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    sys.addaudithook(guard_trace)
    http = requests.adapters.HTTPAdapter.send
    curl = curl_requests.Session.request
    opener = urllib.request.OpenerDirector.open
    def send(self, request, *args, **kwargs):
        if not is_local(urlsplit(request.url).hostname):
            raise requests.ConnectionError("external provider disabled during regression")
        return http(self, request, *args, **kwargs)

    def curl_send(self, method, url, *args, **kwargs):
        if not is_local(urlsplit(url).hostname):
            raise curl_requests.RequestsError("external provider disabled during regression")
        return curl(self, method, url, *args, **kwargs)

    def url_open(self, request, *args, **kwargs):
        url = request if isinstance(request, str) else request.full_url
        target = urlsplit(url)
        if target.scheme in ("http", "https", "ftp") and not is_local(target.hostname):
            raise urllib.error.URLError("external provider disabled during regression")
        return opener(self, request, *args, **kwargs)

    with (patch.object(requests.adapters.HTTPAdapter, "send", send),
          patch.object(curl_requests.Session, "request", curl_send),
          patch.object(urllib.request.OpenerDirector, "open", url_open)):
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"REGRESSION run={result.testsRun} failures={len(result.failures)} errors={len(result.errors)} skipped={len(result.skipped)}", flush=True)
    raise SystemExit(not result.wasSuccessful())
