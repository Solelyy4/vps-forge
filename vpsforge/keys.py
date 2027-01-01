"""SSH keygen tanpa bergantung pada ssh-keygen.

Keluaran:
- private key dalam format OpenSSH (ed25519, `-----BEGIN OPENSSH PRIVATE KEY-----`)
- public key format OpenSSH (`ssh-ed25519 <base64> <comment>`)
- fingerprint SHA256 seperti `ssh-keygen -lf`
"""

from __future__ import annotations

import base64
import hashlib
import os
import stat
import struct
from typing import NamedTuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

AUTH_MAGIC = b"openssh-key-v1\x00"


class KeyPair(NamedTuple):
    private_openssh: str
    public_openssh: str
    fingerprint: str


def _ssh_string(b: bytes) -> bytes:
    return struct.pack(">I", len(b)) + b


def _generate_openssh_ed25519(comment: str) -> KeyPair:
    key = ed25519.Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    seed = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    check = int.from_bytes(os.urandom(4), "big")

    pub_blob = _ssh_string(b"ssh-ed25519") + _ssh_string(pub)
    priv_blob = (
        _ssh_string(b"ssh-ed25519")
        + _ssh_string(pub)
        + _ssh_string(seed + pub)
        + _ssh_string(comment.encode())
    )
    # padding supaya panjang multiple of 8
    pad = 1
    while len(priv_blob) % 8 != 0:
        priv_blob += bytes([pad])
        pad += 1

    payload = (
        AUTH_MAGIC
        + _ssh_string(b"none")
        + _ssh_string(b"none")
        + _ssh_string(b"")
        + struct.pack(">I", 1)
        + _ssh_string(pub_blob)
        + _ssh_string(
            struct.pack(">II", check, check) + priv_blob
        )
    )
    b64 = base64.b64encode(payload).decode()
    lines = [b64[i : i + 70] for i in range(0, len(b64), 70)]
    private_openssh = (
        "-----BEGIN OPENSSH PRIVATE KEY-----\n"
        + "\n".join(lines)
        + "\n-----END OPENSSH PRIVATE KEY-----\n"
    )
    public_openssh = f"ssh-ed25519 {base64.b64encode(pub_blob).decode()} {comment}".strip()
    fingerprint = "SHA256:" + base64.b64encode(
        hashlib.sha256(pub_blob).digest()
    ).decode().rstrip("=")
    return KeyPair(private_openssh, public_openssh, fingerprint)


def generate_keypair(comment: str = "vpsforge") -> KeyPair:
    return _generate_openssh_ed25519(comment)


def write_keypair(directory: str, name: str = "id_ed25519", comment: str | None = None,
                   overwrite: bool = False) -> dict:
    """Tulis private key (600) dan public key (644) ke direktori."""
    os.makedirs(directory, exist_ok=True)
    priv_path = os.path.join(directory, name)
    pub_path = priv_path + ".pub"
    if not overwrite and (os.path.exists(priv_path) or os.path.exists(pub_path)):
        raise FileExistsError(
            f"kunci sudah wujud: {priv_path} (guna overwrite=True untuk ganti)"
        )
    kp = generate_keypair(comment or name)
    # Di Windows, fail 0400 menjadi read-only / ACL terhad. Cuba buka semula; jika
    # masih gagal (ACL ntfs), ganti fail lama dengan fail baru.
    for existing in (priv_path, pub_path):
        if os.path.exists(existing):
            try:
                os.chmod(existing, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass
            try:
                with open(existing, "a", encoding="utf-8"):
                    pass
            except OSError:
                try:
                    os.remove(existing)
                except OSError:
                    import subprocess

                    subprocess.run(
                        ["icacls", existing, "/inheritance:r", "/grant:r",
                         f"{os.environ.get('USERNAME', 'user')}:(F)"],
                        check=False, capture_output=True,
                    )
                    os.remove(existing)
    with open(priv_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(kp.private_openssh)
    try:
        os.chmod(priv_path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    with open(pub_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(kp.public_openssh + "\n")
    return {
        "private_key": priv_path,
        "public_key": pub_path,
        "public_openssh": kp.public_openssh,
        "fingerprint": kp.fingerprint,
    }
