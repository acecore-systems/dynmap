"""Encrypt a verified Dynmap JAR for the deployment receiver."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import zipfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from dynmap_release import digest, read


PLATFORMS = {"legacy": ("spigot", ""), "mc26": ("spigot26", "-mc26")}
MC26_HELPER = "org/dynmap/bukkit/helper/v26_2/BukkitVersionHelperSpigot26_2.class"


def verified_jar(root, revision, kind):
    if not re.fullmatch(r"[0-9a-f]{40}", revision) or kind not in PLATFORMS:
        raise ValueError("invalid release revision or kind")
    platform, suffix = PLATFORMS[kind]
    report = json.loads(read(root / "build/reports/acecore/build.json", 1 << 20))
    if (not isinstance(report, dict) or report.get("dirty") is not False
            or report.get("revision") != revision or report.get("platform") != platform):
        raise ValueError("build report does not match a clean release checkout")
    version = report.get("version")
    match = re.fullmatch(r"([0-9][0-9A-Za-z.-]*)-acecore-" + revision[:12] + suffix,
                         version) if isinstance(version, str) else None
    if not match:
        raise ValueError("build report version mismatch")
    filename = f"Dynmap-{match[1]}-spigot{suffix}.jar"
    if report.get("jar") != filename:
        raise ValueError("build report JAR mismatch")
    data = read(root / "target" / filename)
    if digest(data) != report.get("sha256"):
        raise ValueError("build report checksum mismatch")

    with zipfile.ZipFile(io.BytesIO(data)) as jar:
        names = jar.namelist()
        expected_helpers = 1 if kind == "mc26" else 0
        if names.count(MC26_HELPER) != expected_helpers:
            raise ValueError("JAR helper does not match release kind")
        for entry in ("plugin.yml", "core.yml"):
            if names.count(entry) != 1 or jar.getinfo(entry).file_size > (64 << 10):
                raise ValueError(f"invalid JAR {entry}")
            versions = [line for line in jar.read(entry).decode().splitlines()
                        if line.startswith("version:")]
            if versions != [f'version: "{version}"']:
                raise ValueError(f"JAR {entry} version mismatch")
    return data


def seal_release(root, revision, kind, public_pem):
    data = verified_jar(root, revision, kind)
    public_key = serialization.load_pem_public_key(public_pem)
    if not isinstance(public_key, rsa.RSAPublicKey) or public_key.key_size != 3072:
        raise ValueError("release public key must be RSA 3072")
    key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    wrapped_key = public_key.encrypt(key, padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    ciphertext = AESGCM(key).encrypt(nonce, data, f"{revision}:{kind}".encode("ascii"))
    return b"DM01" + wrapped_key + nonce + ciphertext


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--kind", choices=PLATFORMS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    public_pem = os.environ.get("DYNMAP_RELEASE_PUBLIC_KEY")
    if not public_pem:
        parser.error("DYNMAP_RELEASE_PUBLIC_KEY is missing")
    try:
        envelope = seal_release(Path.cwd(), args.revision, args.kind, public_pem.encode())
        with args.output.open("xb") as output:
            output.write(envelope)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
