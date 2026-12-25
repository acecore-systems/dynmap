import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from dynmap_release import digest, install


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.root = self.base / "test"
        self.plugins = self.root / "plugins"
        (self.plugins / "dynmap").mkdir(parents=True)
        (self.plugins / "dynmap/configuration.txt").write_bytes(b"preserve")
        self.live = self.plugins / "Dynmap.jar"
        self.live.write_bytes(b"old")
        self.revision = "a" * 40
        release = self.base / self.revision
        release.mkdir()
        versions = {}
        for kind in ("legacy", "mc26"):
            jar = release / (kind + ".jar")
            with zipfile.ZipFile(jar, "w") as z:
                suffix = "-mc26" if kind == "mc26" else ""
                z.writestr("plugin.yml", f'version: "3.9-acecore-{self.revision[:12]}{suffix}"')
                if suffix:
                    z.writestr("org/dynmap/bukkit/helper/v26_2/BukkitVersionHelperSpigot26_2.class", b"")
                    z.writestr("org/dynmap/bukkit/helper/v26x/BukkitVersionHelperSpigot26x.class", b"")
            versions[kind] = digest(jar.read_bytes())
        (self.base / "current.json").write_text(json.dumps({
            "revision": self.revision, "instances": {"test": [digest(b"old")]}, "sha256": versions}))
        self.paper("1.21.8")

    def paper(self, version):
        name = f"paper-{version}-100.jar"
        (self.root / name).touch()
        (self.root / "start.sh").write_text(f"JARFILE='{name}'\n")

    def test_upgrade_and_switch(self):
        self.assertEqual(install(self.base, self.root), "legacy ready")
        self.assertEqual(self.live.read_bytes(), b"old")
        self.assertIn("installed", install(self.base, self.root, True))
        self.assertEqual(install(self.base, self.root, True), "legacy current")
        self.assertEqual(next(self.base.glob("backups/test/*/Dynmap.jar")).read_bytes(), b"old")
        self.paper("26.2")
        self.assertIn("mc26 installed", install(self.base, self.root, True))
        self.assertEqual((self.plugins / "dynmap/configuration.txt").read_bytes(), b"preserve")

    def test_26_3(self):
        self.paper("26.3")
        self.assertIn("mc26 installed", install(self.base, self.root, True))
        self.assertEqual(install(self.base, self.root), "mc26 current")

    def test_missing_modern_helper(self):
        self.paper("26.3")
        path = self.base / self.revision / "mc26.jar"
        with zipfile.ZipFile(path) as z:
            entries = [(k, z.read(k)) for k in z.namelist() if "/v26x/" not in k]
        with zipfile.ZipFile(path, "w") as z:
            for name, data in entries:
                z.writestr(name, data)
        manifest = self.base / "current.json"
        data = json.loads(manifest.read_text())
        data["sha256"]["mc26"] = digest(path.read_bytes())
        manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "missing 26.3 helper"):
            install(self.base, self.root, True)
        self.assertEqual(self.live.read_bytes(), b"old")

    def test_unknown_version(self):
        self.paper("26.4")
        with self.assertRaises(ValueError):
            install(self.base, self.root, True)
        self.assertEqual(self.live.read_bytes(), b"old")

    def test_modified_jar(self):
        self.live.write_bytes(b"operator version")
        with self.assertRaises(ValueError):
            install(self.base, self.root, True)
        self.assertEqual(self.live.read_bytes(), b"operator version")

    def test_corruption(self):
        (self.base / self.revision / "legacy.jar").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            install(self.base, self.root, True)
        self.assertEqual(self.live.read_bytes(), b"old")

    def test_conflict(self):
        (self.plugins / "update").mkdir()
        (self.plugins / "update/Dynmap.jar").touch()
        with self.assertRaises(ValueError):
            install(self.base, self.root, True)
        self.assertEqual(self.live.read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
