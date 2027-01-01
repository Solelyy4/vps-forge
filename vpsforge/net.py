"""Pengiraan WireGuard (dan IP plan) menggunakan X25519 dari cryptography."""

from __future__ import annotations

import base64
import ipaddress
from typing import NamedTuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)


class WGKey(NamedTuple):
    private: str
    public: str


def gen_wg_key() -> WGKey:
    k = X25519PrivateKey.generate()
    priv = k.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    pub = k.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return WGKey(base64.b64encode(priv).decode(), base64.b64encode(pub).decode())


def pub_from_priv(private_b64: str) -> str:
    raw = base64.b64decode(private_b64)
    k = X25519PrivateKey.from_private_bytes(raw)
    pub = k.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return base64.b64encode(pub).decode()


def derive_shared(priv_b64: str, peer_pub_b64: str) -> bytes:
    """Kongsikan rahsia untuk ujian PSK (bukan PSK WireGuard sebenar)."""
    priv = X25519PrivateKey.from_private_bytes(base64.b64decode(priv_b64))
    return priv.exchange(X25519PublicKey.from_public_bytes(base64.b64decode(peer_pub_b64)))


class IPPlan:
    """Rancang alamat IP WireGuard untuk server + N peer."""

    def __init__(self, subnet: str = "10.66.66.0/24", server_ip: str = "10.66.66.1"):
        self.network = ipaddress.ip_network(subnet, strict=False)
        self.server_ip = ipaddress.ip_address(server_ip)
        if self.server_ip not in self.network:
            raise ValueError(f"server_ip {server_ip} bukan dalam {subnet}")
        self._hosts = self.network.hosts()
        self._next = None

    def next_peer_ip(self) -> str:
        host = next(self._hosts)
        while host == self.server_ip:
            host = next(self._hosts)
        return str(host)

    def clients(self, count: int) -> list[str]:
        out = []
        for _ in range(count):
            out.append(self.next_peer_ip())
        return out


def wireguard_psk() -> str:
    import os

    return base64.b64encode(os.urandom(32)).decode()
