"""Install a private, verified release at service startup. No network access."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path, limit=64 << 20):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("not a regular file")
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                           | getattr(os, "O_BINARY", 0)), "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("file too large")
    return data


def platform(root):
    script = read(root / "start.sh", 1 << 20).decode()
    assignments = re.findall(r"(?m)^[ \t]*(?:export[ \t]+)?JARFILE=(.*)$", script)
    if len(assignments) != 1:
        raise ValueError("ambiguous Paper selection")
    match = re.fullmatch(r"""(['"]?)(paper-([0-9.]+)-[0-9]+\.jar)\1""", assignments[0].strip())
    if not match or not (root / match[2]).is_file():
        raise ValueError("missing or unknown Paper jar")
    if match[3] in {"26.2", "26.3"}:
        return "mc26"
    if match[3] in {"1.20.1", "1.21.4", "1.21.8", "1.21.11"}:
        return "legacy"
    raise ValueError("unverified Paper version")


def candidate(base, manifest, kind):
    revision = manifest["revision"]
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("invalid revision")
    data = read(base / revision / (kind + ".jar"))
    if digest(data) != manifest["sha256"][kind]:
        raise ValueError("release checksum mismatch")
    suffix = "-mc26" if kind == "mc26" else ""
    with zipfile.ZipFile(io.BytesIO(data)) as jar:
        helper = "org/dynmap/bukkit/helper/v26_2/BukkitVersionHelperSpigot26_2.class"
        if (helper in jar.namelist()) != (kind == "mc26"):
            raise ValueError("wrong helper")
        if kind == "mc26" and "org/dynmap/bukkit/helper/v26x/BukkitVersionHelperSpigot26x.class" not in jar.namelist():
            raise ValueError("missing 26.3 helper")
        meta = jar.read("plugin.yml").decode()
        if not re.search(r'(?m)^version: "[\w.-]+-acecore-' + revision[:12] + suffix + r'"\s*$', meta):
            raise ValueError("release version mismatch")
    return data


def install(base, root, apply=False):
    manifest = json.loads(read(base / "current.json", 1 << 20))
    allowed = manifest["instances"][root.name]
    plugins = root / "plugins"
    target = plugins / "Dynmap.jar"
    if root.resolve() != root or plugins.is_symlink() or (plugins / "dynmap").is_symlink():
        raise ValueError("unexpected directory link")
    if any((plugins / "update").glob("*[Dd]ynmap*.jar")):
        raise ValueError("pending plugin update")
    kind = platform(root)
    data = candidate(base, manifest, kind)
    old = read(target)
    prior = digest(old)
    if old == data:
        return kind + " current"
    if prior not in allowed and prior not in manifest["sha256"].values():
        raise ValueError("unrecognized installed jar")
    if not apply:
        return kind + " ready"
    backup = base / "backups" / root.name
    backup.mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(backup).free < 2 << 30:
        raise ValueError("insufficient backup space")
    dest = Path(tempfile.mkdtemp(prefix=prior[:12] + "-", dir=backup))
    (dest / target.name).write_bytes(old)
    with tarfile.open(dest / "data.tar", "w", dereference=False) as archive:
        archive.add(plugins / "dynmap", arcname="dynmap")
    with tarfile.open(dest / "data.tar") as archive:
        if not archive.getmember("dynmap/configuration.txt").isfile() or read(dest / target.name) != old:
            raise ValueError("backup check failed")
    details = target.lstat()
    with tempfile.NamedTemporaryFile(dir=plugins, prefix=".dynmap-", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            if hasattr(os, "fchown"):
                os.fchown(f.fileno(), details.st_uid, details.st_gid)
                os.fchmod(f.fileno(), details.st_mode & 0o777)
            os.fsync(f.fileno())
            f.close()
            if read(tmp) != data or read(target) != old or platform(root) != kind:
                raise ValueError("deployment changed during update")
            os.replace(tmp, target)
        finally:
            f.close()
            tmp.unlink(missing_ok=True)
    return kind + " installed " + manifest["revision"][:12]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("instance")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.instance):
        parser.error("invalid instance")
    if args.apply:
        state = subprocess.check_output([
            "systemctl", "show", "minecraft_" + args.instance + ".service",
            "--property=SubState", "--value"], text=True, timeout=5).strip()
        if state != "start-pre":
            parser.error("apply requires ExecStartPre")
    print(args.instance, install(Path(__file__).resolve().parent,
                                 Path("/opt") / args.instance, args.apply))
