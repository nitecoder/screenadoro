"""Shared configuration checks and interactive setup for the staged install."""

import getpass
import hashlib
import ipaddress
import json
import secrets
import sys
from pathlib import Path

CONFIG = Path("/etc/screenpeek/control.json")


def digest(password, salt):
    return hashlib.scrypt(
        password, salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024 * 1024, dklen=32
    )


def make_password():
    first = getpass.getpass("Screenpeek password (minimum 16 characters): ")
    second = getpass.getpass("Confirm: ")
    if first != second or len(first) < 16 or len(first.encode()) > 256:
        raise SystemExit(
            "Passwords must match, be at least 16 characters and at most 256 UTF-8 bytes."
        )
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "hash": digest(first.encode(), salt).hex()}


def validate_address(bind, port):
    ip = ipaddress.IPv4Address(bind)
    if ip.is_unspecified or ip.is_multicast or not (ip.is_private or ip.is_loopback):
        raise SystemExit("Use a private IPv4 address or loopback.")
    if not 1024 <= port <= 65535:
        raise SystemExit("Use an unprivileged port (1024–65535).")


def load_config(path):
    data = json.loads(path.read_text())
    validate_address(data["bind"], data["port"])
    record = data["password"]
    if len(bytes.fromhex(record["salt"])) != 16 or len(bytes.fromhex(record["hash"])) != 32:
        raise SystemExit("Invalid password verifier")
    return data


def prepare(source, destination):
    if source.exists():
        config = load_config(source)
        # Older deployments may have pinned a desktop account.
        config.pop("capture_user", None)
        config.pop("transport", None)
    else:
        print("Laptop LAN IPv4 address: ", file=sys.stderr, end="", flush=True)
        bind = input().strip()
        print("HTTPS port [18443]: ", file=sys.stderr, end="", flush=True)
        port = int(input() or 18443)
        validate_address(bind, port)
        config = {"bind": bind, "port": port, "password": make_password()}

    with destination.open("x") as output:
        json.dump(config, output, indent=2)
        output.write("\n")
    print(config["bind"], config["port"])


if __name__ == "__main__":
    prepare(CONFIG, Path(__file__).with_name("control.json"))
