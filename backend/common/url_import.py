"""Safely download an image from a pasted link (only public http/https addresses)."""
import ipaddress
import socket
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from fastapi import HTTPException

from ..config import MAX_UPLOAD_BYTES, URL_TIMEOUT_S


def check_public_url(url: str) -> None:
    """Block localhost / LAN / cloud-metadata addresses so links can't reach the server's network."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HTTPException(400, "Use a full http:// or https:// image link")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except (socket.gaierror, UnicodeError):
        raise HTTPException(400, "Could not find that website")
    if any(not ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise HTTPException(400, "That address is not allowed")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public_url(newurl)  # every redirect hop must also be public
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str) -> tuple[bytes, str]:
    """Returns (bytes, filename from the URL)."""
    check_public_url(url)
    opener = urllib.request.build_opener(_SafeRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (AI Image Studio)"})
    try:
        with opener.open(req, timeout=URL_TIMEOUT_S) as r:
            data = r.read(MAX_UPLOAD_BYTES + 1)
    except HTTPException:
        raise
    except urllib.error.HTTPError as e:
        raise HTTPException(400, f"That link answered with error {e.code}; open it in the browser to check it is a direct image link")
    except Exception:
        raise HTTPException(400, "Could not download the image from that link")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (max 60 MB)")
    return data, Path(urlparse(url).path).name or "image"
