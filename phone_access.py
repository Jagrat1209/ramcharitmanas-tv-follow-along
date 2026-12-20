"""Opt-in local-network operator sessions and offline phone pairing."""

import ipaddress
import json
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from http.cookies import CookieError, SimpleCookie

from vendor.qrcodegen import QrCode


PHONE_PORT = 8766
COOKIE_NAME = "paath_phone"
ATTEMPT_WINDOW = 60
LOCAL_NETWORKS = tuple(map(ipaddress.IPv4Network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
)))
WINDOWS_ADDRESSES = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$rows = foreach ($adapter in Get-NetAdapter | Where-Object Status -eq 'Up') {
    foreach ($ip in Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue) {
        [pscustomobject]@{
            address = $ip.IPAddress
            name = $adapter.Name
            wifi = ($adapter.ifType -eq 71 -or $adapter.Name -match 'Wi.?Fi|WLAN|Wireless')
        }
    }
}
ConvertTo-Json -InputObject @($rows | Where-Object { $_ }) -Compress
"""


class PhoneError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def discover_networks():
    rows = []
    if sys.platform == "win32":
        try:
            command = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_ADDRESSES],
                capture_output=True, check=True, timeout=9, encoding="utf-8",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            rows = json.loads(command.stdout) or []
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    # This also works in environments without the Windows adapter cmdlets.
    if not rows:
        try:
            hosts = socket.gethostbyname_ex(socket.gethostname())[2]
            rows = [{"address": address, "name": "Local network", "wifi": False} for address in hosts]
        except OSError:
            pass

    networks = {}
    for row in sorted(rows, key=lambda row: (not row["wifi"], row["name"].casefold(), row["address"])):
        address = ipaddress.IPv4Address(row["address"])
        if any(address in network for network in LOCAL_NETWORKS):
            networks.setdefault(str(address), {"address": str(address), "name": row["name"]})
    return list(networks.values())


def make_qr_svg(url):
    qr = QrCode.encode_text(url, QrCode.Ecc.MEDIUM)
    size = qr.get_size()
    path = "".join(
        f"M{x + 4},{y + 4}h1v1h-1z"
        for y in range(size) for x in range(size) if qr.get_module(x, y)
    )
    # Four white modules at each edge are the QR quiet zone.
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size + 8} {size + 8}"'
        f' shape-rendering="crispEdges"><rect width="100%" height="100%" fill="white"/>'
        f'<path d="{path}"/></svg>'
    ).encode("ascii")


class PhonePairing:
    def __init__(self, address, port):
        self.url = f"http://{address}:{port}/phone"
        self.pin = f"{secrets.randbelow(1_000_000):06d}"
        self.token = secrets.token_urlsafe(32)
        self.form_key = secrets.token_urlsafe(24)
        self.control_key = secrets.token_urlsafe(24)
        self.failed = deque()
        self.lock = threading.Lock()
        self.closed = False

    def accepts(self, header):
        cookie = SimpleCookie()
        try:
            cookie.load(header)
        except CookieError:
            return False
        saved = cookie.get(COOKIE_NAME)
        with self.lock:
            return (not self.closed and saved is not None
                    and secrets.compare_digest(saved.value.encode("utf-8"), self.token.encode("ascii")))

    def unlock(self, pin, address):
        with self.lock:
            if self.closed:
                raise PhoneError("Phone access is off. Ask the laptop operator to enable it.", 403)
            now = time.monotonic()
            while self.failed and now - self.failed[0][0] >= ATTEMPT_WINDOW:
                self.failed.popleft()
            if len(self.failed) >= 25 or sum(host == address for _, host in self.failed) >= 5:
                raise PhoneError("Too many attempts. Wait a minute, then try the PIN from the laptop.", 429)
            if (not isinstance(pin, str) or not pin.isascii() or len(pin) != 6
                    or not secrets.compare_digest(pin, self.pin)):
                self.failed.append((now, address))
                raise PhoneError("That PIN did not match. Check the six digits on the laptop.", 401)
            return f"{COOKIE_NAME}={self.token}; Path=/; HttpOnly; SameSite=Lax"

    def check_key(self, received, expected):
        with self.lock:
            return (not self.closed and isinstance(received, str) and received.isascii()
                    and secrets.compare_digest(received, expected))

    def close(self):
        with self.lock:
            self.closed = True


class PhoneAccess:
    def __init__(self, desktop, port):
        self.desktop = desktop
        self.port = port
        self.listener = None
        self.lock = threading.Lock()

    def status(self):
        with self.lock:
            if self.listener:
                pairing = self.listener.pairing
                return {"enabled": True, "url": pairing.url, "pin": pairing.pin}
        return {"enabled": False, "networks": discover_networks()}

    def start(self, address):
        if not isinstance(address, str) or address not in {network["address"] for network in discover_networks()}:
            raise PhoneError("Choose a connected local network on the laptop.")
        with self.lock:
            if self.listener:
                raise PhoneError("Phone access is already on. Turn it off to change networks.", 409)
            try:
                listener = type(self.desktop)((address, self.port), self.desktop.RequestHandlerClass)
            except OSError as error:
                raise PhoneError("Could not start phone access on that network. Refresh networks or try the Wi-Fi address.", 409) from error
            listener.recital = self.desktop.recital
            listener.ink = self.desktop.ink
            listener.pairing = PhonePairing(address, listener.server_port)
            worker = threading.Thread(target=listener.serve_forever, kwargs={"poll_interval": 0.15},
                                      name="paath-phone", daemon=True)
            worker.start()
            self.listener = listener

    def stop(self):
        with self.lock:
            if self.listener:
                self.listener.pairing.close()
                self.listener.shutdown()
                self.listener.server_close()
                self.listener = None
