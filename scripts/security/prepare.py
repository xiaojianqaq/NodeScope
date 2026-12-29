"""Build the private x86-64 no-NIC runner from verified local inputs."""

import argparse
import gzip
import hashlib
import json
import runpy
import shutil
import tarfile
from pathlib import Path

import certifi

ROOT = Path(__file__).resolve().parents[2]
COMPONENTS = ROOT / "src/nodescope/components"
HOSTS = runpy.run_path(str(COMPONENTS / "security_hosts.py"))["HOSTS"]
SC = json.loads((COMPONENTS / "manifest.json").read_text("utf8"))["targets"]["linux-amd64"][
    "securityCheck"
]["sha256"]
INPUTS = {
    "vmlinuz-x86_64": "8ce908a8cb28d55adcacacf8a16609fa400e07a8826f0084ae5b13b8cb91b9ab",
    "securityCheck-linux-amd64": SC,
    "amd64-busybox-static.tar": "c522c10da0764cbc19ce9afea386478080129ab495080db46a745d22e921d635",
    "amd64-libc6.tar": "f49558b72a783ca211f3e245ecfe153e67ad34cc561a4dbc446916fa97bdd19a",
    "amd64-zlib1g.tar": "1a2b298f1a528d0e389d0ad1b8d5aaaa823286ba3ac45590648e0ec91c8074b6",
    "amd64-libgcc-s1.tar": "51785d1eef9c151137d90a54d6b824c0d837b7200db4ca11893d5cb02cad8e11",
    "cpython-3.12.16+20261211-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz": "cd332a11067f6b347839bc5f88a350b0bc00437a1e1db7629d66e03a7d4fba56",
}
INIT = b"""#!/bin/sh
export HOME=/tmp PATH=/bin TMPDIR=/tmp LANG=C.UTF-8
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
ip link set lo up
ip -6 addr add fd31::101/128 dev lo
ip -6 route add local fd31::/64 dev lo
cd /tmp
/python/bin/python3.12 -I -S -B /guest.py
poweroff -f
"""


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def build(inputs, dest):
    for filename, expected in INPUTS.items():
        if sha(inputs / filename) != expected:
            raise ValueError("Unexpected input hash for " + filename)
    files = {}

    def add(name, data=b"", mode=0o100644):
        name = name.removeprefix("./").strip("/")
        if not name or name in files:
            return
        if "/" in name:
            add(name.rsplit("/", 1)[0], mode=0o040755)
        files[name] = (mode, data)

    for name in ["dev", "sys", "proc", "tmp", "etc", "usr/bin", "bin"]:
        add(name, mode=0o040755)
    for filename in INPUTS:
        if not filename.endswith((".tar", ".tar.gz")):
            continue
        with tarfile.open(inputs / filename) as tar:
            for item in tar:
                name = item.name.removeprefix("./")
                if name.startswith("python/"):
                    if not (
                        name == "python/bin/python3.12"
                        or name.startswith("python/lib/python3.12/")
                        and ("lib-dynload/" in name or name.endswith(".py"))
                        and "/site-packages/" not in name
                        and "/test/" not in name
                    ):
                        continue
                elif not (name.startswith(("lib/", "lib64/", "usr/lib/")) or name == "bin/busybox"):
                    continue
                if item.issym():
                    add(name, item.linkname.encode(), 0o120777)
                elif item.isfile():
                    add(name, tar.extractfile(item).read(), 0o100755)
    for tool in ("sh", "mount", "ip", "poweroff"):
        add("bin/" + tool, b"busybox", 0o120777)
    names = ["127.0.0.1 localhost", "::1 localhost"]
    for i, domain in enumerate(HOSTS, 2):
        names.extend([f"127.0.2.{i} {domain}", f"fd31::{i:x} {domain}"])
    add("etc/hosts", ("\n".join(names) + "\n").encode())
    add("etc/nsswitch.conf", b"hosts: files\n")
    add("etc/resolv.conf", b"nameserver 127.0.0.1\noptions attempts:1 timeout:1\n")
    add("etc/ssl/certs/ca-certificates.crt", Path(certifi.where()).read_bytes())
    add("check", (inputs / "securityCheck-linux-amd64").read_bytes(), 0o100755)
    add("guest.py", Path(__file__).with_name("guest.py").read_bytes())
    add("init", INIT, 0o100755)
    files["TRAILER!!!"] = (0, b"")
    dest.mkdir(exist_ok=True, parents=True)
    if dest.resolve() != inputs.resolve():
        shutil.copyfile(inputs / "vmlinuz-x86_64", dest / "vmlinuz-x86_64")
    with (
        (dest / "runner.cpio.gz").open("wb") as stream,
        gzip.GzipFile(filename="", mode="wb", fileobj=stream, compresslevel=2, mtime=0) as target,
    ):
        for counter, (name, (mode, blob)) in enumerate(files.items(), 1):
            nb = name.encode() + b"\0"
            fields = [counter, mode, 0, 0, 1, 1700000000, len(blob), 0, 0, 0, 0, len(nb), 0]
            head = b"070701" + b"".join(b"%08x" % v for v in fields) + nb
            target.write(head + b"\0" * (-len(head) % 4))
            target.write(blob + b"\0" * (-len(blob) % 4))
        target.write(b"\0" * 512)
    print("Runner SHA-256", sha(dest / "runner.cpio.gz"))
    print("Kernel SHA-256", sha(dest / "vmlinuz-x86_64"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("inputs", type=Path)
    cli.add_argument("dest", type=Path)
    args = cli.parse_args()
    build(args.inputs, args.dest)
