"""URL validation (SSRF protection) and secret storage."""
import asyncio
import ctypes
import ipaddress
import os
import socket
from urllib.parse import urlsplit

import httpcore
import httpx

from . import config, db


class UnsafeURL(ValueError):
    pass


# NAT64, 6to4, Teredo and IPv4-compatible ranges can smuggle a private IPv4 address
TRANSITION = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32", "::/96")]


def _check_ip(ip: str):
    addr = ipaddress.ip_address(ip.split("%")[0])
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    if not addr.is_global or addr.is_multicast or addr.is_reserved or getattr(addr, "is_site_local", False) \
            or addr.version == 6 and any(addr in n for n in TRANSITION):
        raise UnsafeURL(f"Blocked non-public address {addr}")


async def check_url(url: str) -> str:
    """Raise UnsafeURL unless url is a public http(s) address."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as e:
        raise UnsafeURL(f"Invalid URL: {url}") from e
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeURL(f"Only http/https URLs are allowed: {url}")
    if parts.username or parts.password:
        raise UnsafeURL("URLs containing credentials are not allowed")
    if not config.allow_private():
        await resolve_public(parts.hostname, port or 443)
    return url


async def resolve_public(host: str, port: int) -> list[str]:
    """Resolve host and raise unless every address is public."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise UnsafeURL(f"Cannot resolve host: {host}") from e
    for info in infos:
        _check_ip(info[4][0])
    return [info[4][0] for info in infos]


class _PinnedBackend(httpcore.AsyncNetworkBackend):
    """Checks the address at connect time and connects to exactly that address (no DNS rebinding).
    TLS still verifies the certificate against the original host name."""

    def __init__(self):
        self.inner = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if config.allow_private():
            return await self.inner.connect_tcp(host, port, timeout, local_address, socket_options)
        error = None
        for ip in await resolve_public(host, port):
            try:
                return await self.inner.connect_tcp(ip, port, timeout, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:
                error = e
        raise error

    async def connect_unix_socket(self, *args, **kwargs):
        raise UnsafeURL("Unix sockets are not allowed")

    async def sleep(self, seconds):
        await self.inner.sleep(seconds)


class GuardedTransport(httpx.AsyncHTTPTransport):
    """Use for every request whose URL came from outside. Ignores proxy environment variables."""

    def __init__(self):
        super().__init__()
        self._pool = httpcore.AsyncConnectionPool(ssl_context=httpx.create_ssl_context(), network_backend=_PinnedBackend())


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    """Windows DPAPI: ciphertext is bound to the current Windows user."""
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


def _fernet():
    from cryptography.fernet import Fernet

    path = config.DATA / "secret.key"
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, Fernet.generate_key())
        os.close(fd)
    return Fernet(path.read_bytes())


def set_secret(name: str, value: str):
    if not value:
        db.run("DELETE FROM secrets WHERE key=?", name)
        return
    raw = value.encode()
    enc = _dpapi(raw, True) if os.name == "nt" else _fernet().encrypt(raw)
    db.insert("secrets", key=name, value=enc)


def is_stored(name: str) -> bool:
    return bool(db.one("SELECT 1 FROM secrets WHERE key=?", name))


def get_secret(name: str) -> str:
    row = db.one("SELECT value FROM secrets WHERE key=?", name)
    if not row:
        return os.getenv(f"{name.upper()}_API_KEY", "")
    try:
        return (_dpapi(row["value"], False) if os.name == "nt" else _fernet().decrypt(row["value"])).decode()
    except Exception:
        return ""  # key file changed or different Windows user: ask again
