"""Pull only the current successful v3.0 build. Never restart a server."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(BASE))
import dynmap_release as release

REPO = "acecore-systems/dynmap"
REPO_ID = 1361272859
WORKFLOW = 353152508
BRANCH = "v3.0"
KINDS = ("legacy", "mc26")
LIMIT = 64 << 20


def fetch(url, limit):
    with urlopen(url, timeout=45) as response:
        if response.status != 200 or not response.url.startswith("https://"):
            raise ValueError("unexpected download response")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("response too large")
        return data


def api(path):
    return json.loads(fetch(f"https://api.github.com/repos/{REPO}/{path}", 2 << 20))


def head():
    ref = api(f"git/ref/heads/{BRANCH}")["object"]
    if ref["type"] != "commit" or not re.fullmatch("[a-f0-9]{40}", ref["sha"]):
        raise ValueError("unexpected Git ref")
    return ref["sha"]


def artifacts(revision):
    runs = api(f"actions/workflows/{WORKFLOW}/runs?branch={BRANCH}&event=push"
               f"&head_sha={revision}&per_page=1")["workflow_runs"]
    if not runs or runs[0]["status"] != "completed":
        return None
    run = runs[0]
    if (run["workflow_id"] != WORKFLOW or run["path"] != ".github/workflows/build.yml"
            or run["head_repository"]["id"] != REPO_ID or run["head_branch"] != BRANCH
            or run["head_sha"] != revision or run["event"] != "push"
            or run["conclusion"] != "success"):
        raise ValueError("no successful trusted push build for this revision")
    items = api(f"actions/runs/{int(run['id'])}/artifacts")["artifacts"]
    result = {}
    for kind in KINDS:
        matches = [a for a in items if a["name"] == f"deploy-{kind}-{revision}"]
        if len(matches) != 1:
            raise ValueError(f"missing or duplicate {kind} artifact")
        item = matches[0]
        source = item["workflow_run"]
        if (item["expired"] or source["id"] != run["id"]
                or source["head_sha"] != revision or source["head_branch"] != BRANCH
                or source["repository_id"] != REPO_ID or source["head_repository_id"] != REPO_ID
                or not re.fullmatch("sha256:[a-f0-9]{64}", item["digest"])):
            raise ValueError("invalid artifact provenance")
        result[kind] = item
    return result


def decrypt(key, revision, kind, item):
    # Treat the public relay as untrusted. Verify the entire ZIP before parsing.
    raw = fetch(f"https://nightly.link/{REPO}/actions/artifacts/{int(item['id'])}.zip", LIMIT)
    if "sha256:" + hashlib.sha256(raw).hexdigest() != item["digest"]:
        raise ValueError("GitHub artifact digest mismatch")
    with ZipFile(io.BytesIO(raw)) as z:
        if z.namelist() != ["release.enc"] or z.getinfo("release.enc").file_size > LIMIT:
            raise ValueError("unexpected artifact layout")
        blob = z.read("release.enc")
    if blob[:4] != b"DM01" or key.key_size != 3072:
        raise ValueError("unsupported format")
    aes = key.decrypt(blob[4:388], padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    return AESGCM(aes).decrypt(blob[388:400], blob[400:], f"{revision}:{kind}".encode("ascii"))


def publish(base, roots, revision, jars, previous):
    current = base / "current.json"
    old = json.loads(previous)
    new = {"revision": revision, "sha256": {}, "instances": {}}
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        stage = Path(tmp)
        folder = stage / revision
        folder.mkdir()
        for kind in KINDS:
            (folder / (kind + ".jar")).write_bytes(jars[kind])
            new["sha256"][kind] = release.digest(jars[kind])
            release.candidate(stage, new, kind)

        # Preserve the verified installed jar even if this server skipped a release.
        for name, allowed in old["instances"].items():
            if not re.fullmatch("[A-Za-z0-9_-]+", name):
                raise ValueError("invalid instance")
            installed = release.digest(release.read(roots / name / "plugins/Dynmap.jar"))
            if installed not in allowed and installed not in old["sha256"].values():
                raise ValueError(f"unmanaged jar on {name}")
            new["instances"][name] = [installed]
        if not new["instances"]:
            raise ValueError("no managed instances")
        manifest = stage / "current.json"
        manifest.write_text(json.dumps(new))
        for name in new["instances"]:
            release.install(stage, roots / name)
        if current.read_bytes() != previous or head() != revision:
            raise ValueError("release changed during validation")
        # A crash between renames can leave an already validated directory.
        if (base / revision).exists():
            for kind in KINDS:
                release.candidate(base, new, kind)
        else:
            folder.rename(base / revision)
        (base / f"before-{revision}.json").write_bytes(previous)
        os.replace(manifest, current)
    print(f"Staged {revision} for {len(new['instances'])} instances")


def sync(base, roots):
    previous = release.read(base / "current.json", 1 << 20)
    old = json.loads(previous)["revision"]
    revision = head()
    if revision == old:
        print("Already staged", revision)
        return
    items = artifacts(revision)
    if items is None:
        print("Waiting for push CI", revision)
        return
    if not re.fullmatch("[0-9a-f]{40}", old):
        raise ValueError("invalid prior revision")
    comparison = api(f"compare/{old}...{revision}?per_page=1")
    if comparison["status"] != "ahead" or comparison["merge_base_commit"]["sha"] != old:
        raise ValueError("non-fast-forward deployment")
    key = serialization.load_pem_private_key(release.read(base / "recipient.pem", 16384), None)
    jars = {kind: decrypt(key, revision, kind, items[kind]) for kind in KINDS}
    publish(base, roots, revision, jars, previous)


if __name__ == "__main__":
    import fcntl
    os.umask(0o077)
    with (BASE / "publish403.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sync(BASE, Path("/opt"))
