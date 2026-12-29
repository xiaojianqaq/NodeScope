"""Audit and package an explicit source allowlist. Never walk a user's runtime directory."""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]

# Every new source, asset or CI file needs an intentional entry here.
TOP_LEVEL = """
.gitattributes .gitignore .github/workflows/ci.yml
README.md LICENSE CONTRIBUTING.md SECURITY.md THIRD_PARTY.md docs/architecture.md pyproject.toml
scripts/build_windows.py scripts/smoke_windows.py scripts/source_archive.py
scripts/build_posix.py scripts/check_posix.py scripts/runtime-lock.json docs/posix.md
scripts/security/prepare.py scripts/security/guest.py scripts/security/smoke.py docs/security-vm.md
""".split()

PACKAGES = {
    "": "__init__ __main__ cli paths reporting wiring",
    "assets": "__init__",
    "components": "__init__ bundle diagnostics registry sanitize security_hosts security_vm unlocktests",
    "core": "__init__ catalog controller models options ports scheduler",
    "desktop": "__init__ app bridge web",
    "network": "__init__ gateway mihomo probe security",
    "platforms": "__init__ portable process windows unix linux macos",
    "providers": "__init__ clash_verge",
}
RESOURCES = "assets/region.css assets/region.html assets/region.js components/manifest.json".split()
TESTS = "app auto controller data gateway provider registry reporting scheduler security unlocktests posix".split()

# Only reject unambiguous patterns. This is a guardrail, not a replacement for review.
PRIVATE = re.compile(
    r"(?i)(?:[a-z]:[\\/]+users[\\/]+[^\\/\s]+|/(?:home|Users)/[^/\s]+/"
    r"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    r"|(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{24,}"
    r"|(?:ss|ssr|trojan|vmess|vless|hysteria2?|hy2|tuic|wireguard|anytls)://\S{10,}"
    r"|https?://[^\s'\x22<>]+[?&](?:token|key|secret|auth|password|apikey|access_token)="
    r"[^\s&'\x22<>]{8,}"
    r"|https?://[^\s'\x22<>]+/(?:api/v\d+/client/subscribe|(?:subscribe|sub)/[\w-]{12,})"
    r"|\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b)"
)


def allowed() -> set[str]:
    entries = set(TOP_LEVEL)
    for package, names in PACKAGES.items():
        for name in names.split():
            entries.add((Path("src/nodescope") / package / (name + ".py")).as_posix())
    entries.update("src/nodescope/" + name for name in RESOURCES)
    entries.update(f"tests/test_{name}.py" for name in TESTS)
    return entries


def audited(root: Path, *, tracked: bool = False) -> dict[str, bytes]:
    approved = allowed()
    if tracked:
        output = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
        actual = {name.decode("utf-8") for name in output.split(b"\0") if name}
        if actual != approved:
            raise ValueError("Tracked files differ from the source allowlist. Review git ls-files.")
    contents = {}
    for name in sorted(approved):
        src = root / name
        if not src.is_file() or src.resolve() != src.absolute() or src.is_symlink():
            raise ValueError(f"Missing file or redirected source: {name}")
        data = src.read_bytes()
        if b"\0" in data or data.startswith(b"MZ") or PRIVATE.search(data.decode("utf-8")):
            raise ValueError(f"Review possible binary or sensitive content in {name}")
        contents[name] = data.replace(b"\r\n", b"\n")
    return contents


def package(contents: dict[str, bytes], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(dest, "x", compression=ZIP_DEFLATED) as archive:
        for name, data in sorted(contents.items()):
            entry = ZipInfo("NodeScope/" + name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tracked", action="store_true", help="also require an exact Git index match"
    )
    parser.add_argument("--check", action="store_true", help="audit without writing")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "NodeScope-source.zip")
    args = parser.parse_args()
    files = audited(ROOT, tracked=args.tracked)
    if not args.check:
        package(files, args.out)
        print(args.out)
    print(f"Checked {len(files)} approved source files.")


if __name__ == "__main__":
    main()
