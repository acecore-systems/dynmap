import io
import json
import os
import unittest
from unittest.mock import patch
import zipfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import rsa

import pull_release as p
import test_dynmap_release as fixture


class PullTest(unittest.TestCase):
    def setUp(self):
        f = fixture.ReleaseTest()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.rev = f.revision
        self.jars = {k: (f.base / self.rev / (k + ".jar")).read_bytes() for k in p.KINDS}
        (f.base / self.rev).rename(f.base / "fixture")
        self.current = f.base / "current.json"
        old = json.loads(self.current.read_bytes())
        old["revision"] = "b" * 40
        self.previous = json.dumps(old).encode()
        self.current.write_bytes(self.previous)

    def publish(self):
        p.publish(self.f.base, self.f.base, self.rev, self.jars, self.previous)

    def test_stages_pair_without_touching_live(self):
        with patch.object(p, "head", return_value=self.rev):
            self.publish()
        self.assertEqual(json.loads(self.current.read_bytes())["revision"], self.rev)
        self.assertEqual(self.f.live.read_bytes(), b"old")
        self.assertEqual(p.release.install(self.f.base, self.f.root), "legacy ready")
        self.f.paper("26.2")
        self.assertEqual(p.release.install(self.f.base, self.f.root), "mc26 ready")
        with patch.object(p, "head", return_value=self.rev), patch.object(p, "artifacts") as calls:
            p.sync(self.f.base, self.f.base)
            calls.assert_not_called()

    def test_wrong_second_jar_preserves_manifest(self):
        self.jars["mc26"] = self.jars["legacy"]
        with self.assertRaisesRegex(ValueError, "helper"):
            self.publish()
        self.assertEqual(self.current.read_bytes(), self.previous)

    def test_newer_head_preserves_manifest(self):
        with patch.object(p, "head", return_value="c" * 40), self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.current.read_bytes(), self.previous)

    def test_unknown_jar_preserves_manifest(self):
        self.f.live.write_bytes(b"operator")
        with self.assertRaisesRegex(ValueError, "unmanaged"):
            self.publish()
        self.assertEqual(self.current.read_bytes(), self.previous)

    def test_rejects_nonproduction_run(self):
        run = dict(status="completed", workflow_id=p.WORKFLOW, path=".github/workflows/build.yml",
                   head_repository={"id": p.REPO_ID}, head_branch=p.BRANCH,
                   head_sha=self.rev, event="push", conclusion="success")
        for field, value in [("event", "pull_request"), ("head_branch", "feature"),
                             ("conclusion", "failure"), ("head_sha", "d" * 40),
                             ("head_repository", {"id": 1})]:
            with self.subTest(field=field), patch.object(p, "api", return_value={
                    "workflow_runs": [dict(run, **{field: value})]}), self.assertRaises(ValueError):
                p.artifacts(self.rev)

    def test_authenticated_envelope(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        aes, nonce = os.urandom(32), os.urandom(12)
        wrapped = key.public_key().encrypt(aes, p.padding.OAEP(
            mgf=p.padding.MGF1(p.hashes.SHA256()), algorithm=p.hashes.SHA256(), label=None))
        data = p.AESGCM(aes).encrypt(nonce, self.jars["legacy"], (self.rev + ":legacy").encode())
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("release.enc", b"DM01" + wrapped + nonce + data)
        item = {"id": 123, "digest": "sha256:" + p.release.digest(buf.getvalue())}
        with patch.object(p, "fetch", return_value=buf.getvalue()):
            self.assertEqual(p.decrypt(key, self.rev, "legacy", item), self.jars["legacy"])
            with self.assertRaises(InvalidTag):
                p.decrypt(key, self.rev, "mc26", item)
        with patch.object(p, "fetch", return_value=b"tampered"), self.assertRaisesRegex(ValueError, "digest"):
            p.decrypt(key, self.rev, "legacy", item)


if __name__ == "__main__":
    unittest.main()
