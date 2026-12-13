import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from dynmap_release import digest
from seal_release import seal_release


class SealReleaseTest(unittest.TestCase):
    revision = "a" * 40

    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        cls.public_pem = cls.private_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.report = self.root / "build/reports/acecore/build.json"
        self.report.parent.mkdir(parents=True)
        (self.root / "target").mkdir()

    def fixture(self, kind, *, core_version=None, metadata=None):
        suffix = "-mc26" if kind == "mc26" else ""
        platform = "spigot26" if kind == "mc26" else "spigot"
        version = f"3.9-SNAPSHOT-acecore-{self.revision[:12]}{suffix}"
        filename = f"Dynmap-3.9-SNAPSHOT-spigot{suffix}.jar"
        jar = self.root / "target" / filename
        with zipfile.ZipFile(jar, "w") as archive:
            archive.writestr("plugin.yml", f'version: "{version}"\n')
            archive.writestr("core.yml", f'version: "{core_version or version}"\n')
            if kind == "mc26":
                archive.writestr("org/dynmap/bukkit/helper/v26_2/BukkitVersionHelperSpigot26_2.class", b"")
        original = jar.read_bytes()
        report = {"revision": self.revision, "dirty": False, "version": version,
                  "platform": platform, "jar": filename, "sha256": digest(original)}
        report.update(metadata or {})
        self.report.write_text(json.dumps(report), encoding="utf-8")
        return original

    def unpack(self, envelope):
        self.assertEqual(envelope[:4], b"DM01")
        key = self.private_key.decrypt(envelope[4:388], padding.OAEP(
            mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
        self.assertEqual(len(key), 32)
        return AESGCM(key), envelope[388:400], envelope[400:]

    def test_round_trip_for_each_platform(self):
        for kind in ("legacy", "mc26"):
            with self.subTest(kind=kind):
                original = self.fixture(kind)
                envelope = seal_release(self.root, self.revision, kind, self.public_pem)
                self.assertEqual(len(envelope), len(original) + 416)
                cipher, nonce, ciphertext = self.unpack(envelope)
                self.assertEqual(cipher.decrypt(nonce, ciphertext, f"{self.revision}:{kind}".encode()), original)

    def test_binds_revision_and_platform_to_the_ciphertext(self):
        self.fixture("legacy")
        envelope = seal_release(self.root, self.revision, "legacy", self.public_pem)
        cipher, nonce, ciphertext = self.unpack(envelope)
        for invalid in (f"{self.revision}:mc26", f"{'b' * 40}:legacy"):
            with self.subTest(invalid=invalid), self.assertRaises(InvalidTag):
                cipher.decrypt(nonce, ciphertext, invalid.encode())
        corrupted = ciphertext[:-1] + bytes([ciphertext[-1] ^ 1])
        with self.assertRaises(InvalidTag):
            cipher.decrypt(nonce, corrupted, f"{self.revision}:legacy".encode())

    def test_rejects_inconsistent_audit_metadata(self):
        for field, value in (("dirty", True), ("dirty", 0), ("revision", "b" * 40),
                             ("platform", "spigot26"), ("version", "invalid"),
                             ("jar", "../other.jar"), ("sha256", "0" * 64)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.fixture("legacy", metadata={field: value})
                seal_release(self.root, self.revision, "legacy", self.public_pem)

    def test_rejects_embedded_version_mismatch_with_matching_checksum(self):
        self.fixture("legacy", core_version="unexpected")
        with self.assertRaisesRegex(ValueError, "core.yml version mismatch"):
            seal_release(self.root, self.revision, "legacy", self.public_pem)

    def test_rejects_unsupported_key_size(self):
        self.fixture("legacy")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
        pem = key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        with self.assertRaisesRegex(ValueError, "RSA 3072"):
            seal_release(self.root, self.revision, "legacy", pem)


if __name__ == "__main__":
    unittest.main()
