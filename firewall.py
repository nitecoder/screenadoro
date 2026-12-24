"""Plan an optional LAN rule and undo only changes made by this installation."""

import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "ScreenaDoro LAN"
PREVIOUS_LABEL = "Screenpeek LAN"
PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
INTERFACE = r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}"


def ufw(*args):
    return subprocess.check_output(["ufw", *args], text=True, env=dict(os.environ, LC_ALL="C"))


def networks(bind):
    data = subprocess.check_output(["ip", "-j", "-4", "addr", "show", "up"], text=True)
    for link in json.loads(data):
        name = link["ifname"]
        if not re.fullmatch(INTERFACE, name) or not Path("/sys/class/net", name, "device").exists():
            continue  # Exclude loopback, VPNs and bridges.
        for addr in link["addr_info"]:
            if addr["scope"] != "global" or bind not in ("0.0.0.0", addr["local"]):
                continue
            net = ipaddress.IPv4Network((addr["local"], addr["prefixlen"]), strict=False)
            if any(net.subnet_of(block) for block in PRIVATE):
                yield name, net


def propose(bind, port):
    choices = sorted(set(networks(bind)))
    if not choices:
        print("No eligible physical LAN interface. Leaving UFW unchanged.")
        return None
    for index, (name, net) in enumerate(choices, 1):
        print(f"{index}. {name}  {net}")
    if len(choices) > 1:
        choice = input("LAN interface number (blank skips UFW): ").strip()
        if not choice:
            return None
        if choice not in map(str, range(1, len(choices) + 1)):
            raise SystemExit("Invalid interface selection.")
        name, net = choices[int(choice) - 1]
    else:
        name, net = choices[0]
    source = net
    dest = "any" if bind == "0.0.0.0" else bind
    print("LAN access is independent of Tailscale. Skip for Tailscale-only access.")
    while True:
        cidr = str(source.network_address) if source.prefixlen == 32 else str(source)
        rule = f"allow in on {name} from {cidr} to {dest} port {port} proto tcp"
        print(f"ufw {rule} comment '{LABEL}'")
        answer = input("Apply this rule? [y/N] or enter a source IP/CIDR: ").strip()
        if answer.lower() == "y" and source.prefixlen >= 16:
            return rule
        if answer.lower() in ("", "n"):
            return None
        try:
            candidate = ipaddress.IPv4Network(answer)
            if candidate.subnet_of(net) and candidate.prefixlen >= 16:
                source = candidate
                continue
        except ValueError:
            pass
        print(f"Enter a host or subnet within {net} with prefix /16 or longer.")


def managed(rule, label=LABEL):
    return f"ufw {rule} comment '{label}'"


def plan(bind, port):
    if ipaddress.IPv4Address(bind).is_loopback:
        print("Loopback listener. Leaving UFW unchanged.")
        return None
    if not shutil.which("ufw") or "Status: active" not in ufw("status").splitlines():
        print("UFW unavailable or inactive. Check your firewall before allowing LAN access.")
        return None
    if not shutil.which("ip"):
        print("Missing iproute2. Leaving UFW unchanged.")
        return None
    new = propose(bind, port)
    if not new:
        print("Existing firewall rules remain in effect.")
        return None
    old = None
    old_label = LABEL
    for line in ufw("show", "added").splitlines():
        if line.split(" comment ", 1)[0] == "ufw " + new:
            print("Matching rule already exists. Leaving UFW unchanged.")
            return None
        match = re.fullmatch(
            rf"ufw (allow in on {INTERFACE} from [0-9./]+ to (?:any|[0-9.]+) "
            rf"port [0-9]+ proto tcp) comment '({LABEL}|Screenadoro LAN|{PREVIOUS_LABEL})'",
            line,
        )
        if match:
            if old:
                raise SystemExit("Multiple managed LAN rules. Review sudo ufw show added.")
            old, old_label = match.groups()
    if old:
        print("Previous managed rule:", old)
        if input("Replace this rule? [y/N] ").strip().lower() != "y":
            return None
    return {"new": new, "old": old, "old_label": old_label}


def change(rule, add, label=LABEL):
    args = rule.split()
    if add:
        ufw(*args, "comment", label)
    else:
        ufw("delete", *args)
    if (managed(rule, label) in ufw("show", "added").splitlines()) != add:
        raise SystemExit("UFW rule verification failed. Check sudo ufw status numbered.")


def update(path, rollback=False):
    if not path.exists():
        return
    data = json.loads(path.read_text())
    new, old, old_label = data["new"], data["old"], data["old_label"]
    lines = ufw("show", "added").splitlines()
    marker = path.with_suffix(".started")
    if rollback:
        if not marker.exists():
            return
        if managed(new) in lines:
            change(new, False)
        if old and managed(old, old_label) not in lines:
            change(old, True, old_label)
        return
    if any(line.split(" comment ", 1)[0] == "ufw " + new for line in lines) or (
        old and managed(old, old_label) not in lines
    ):
        raise SystemExit("Firewall changed during setup. Review the rules and retry.")
    marker.touch()
    change(new, True)
    if old:
        change(old, False, old_label)
    print("Verified UFW rule:", new)


if __name__ == "__main__":
    action = sys.argv[1]
    path = Path(__file__).with_name("firewall.json")
    if action == "plan":
        proposal = plan(*sys.argv[2:])
        if proposal:
            path.write_text(json.dumps(proposal))
    elif action in ("apply", "rollback"):
        update(path, action == "rollback")
    else:
        raise SystemExit("Unknown firewall operation.")
