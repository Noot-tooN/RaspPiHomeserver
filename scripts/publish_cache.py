"""Publish signed ARM64 application outputs as a flat GitHub release cache.

The upstream caches keep providing the large runtime packages. Upload archives
before their narinfo indexes; existing content-addressed assets are immutable.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

TAG = "nix-cache"
REPOSITORY = "Noot-tooN/RaspPiHomeserver"
CACHE = f"https://github.com/{REPOSITORY}/releases/download/{TAG}"


def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def flatten_narinfo(text):
    lines = text.splitlines()
    urls = [line[5:] for line in lines if line.startswith("URL: ")]
    if len(urls) != 1 or not urls[0].startswith("nar/") or ".." in urls[0]:
        raise ValueError("Unexpected archive URL")
    name = Path(urlsplit(urls[0]).path).name
    if not name.endswith((".nar.xz", ".nar.zst", ".nar")):
        raise ValueError("Unexpected archive name")
    # Nix signs the store path, NAR hash/size and references, not the transport URL.
    return "\n".join("URL: " + name if line.startswith("URL: ") else line for line in lines) + "\n", name


def publication_paths(panel, spotify=None):
    # The panel needs a few small data files. Spotify links against shared
    # libraries, so check those upstream and publish only the receiver itself.
    paths = set(run("nix-store", "--query", "--requisites", panel).splitlines())
    if spotify:
        paths.add(spotify)
        dependencies = set(run("nix-store", "--query", "--requisites", spotify).splitlines()) - paths
        if dependencies:
            run("nix", "path-info", "--store", "https://cache.nixos.org", *sorted(dependencies))
    sizes = json.loads(run("nix", "path-info", "--json", *sorted(paths)))
    entries = sizes.values() if isinstance(sizes, dict) else sizes
    if len(paths) > 8 or sum(item["narSize"] for item in entries) > 32 * 1024 * 1024:
        raise RuntimeError("Application outputs exceed the small-cache budget")
    return paths


def verify_outputs(root, outputs, public_key):
    # GitHub can briefly return a cached 404 after a successful upload.
    # Retry with fresh Nix metadata, always requiring a valid signature.
    delays = (0, 5, 15, 30, 60)
    for attempt, delay in enumerate(delays):
        if delay:
            time.sleep(delay)
        try:
            run("nix", "store", "verify", "--store", CACHE, "--sigs-needed", "1",
                "--option", "trusted-public-keys", public_key,
                "--option", "narinfo-cache-negative-ttl", "0", *outputs,
                env=dict(os.environ, XDG_CACHE_HOME=str(root / f"verify-cache-{attempt}")))
            return
        except subprocess.CalledProcessError:
            if attempt == len(delays) - 1:
                raise


def main():
    key = os.environ.pop("NIX_CACHE_SIGNING_KEY")
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise RuntimeError("Unexpected repository")
    output = run("nix", "build", ".#control-panel", "--no-link", "--print-out-paths")
    outputs = [output]
    if json.loads(run("nix", "eval", "--json", ".#lib.cacheSpotify")):
        outputs.append(run("nix", "build", ".#go-librespot", "--no-link", "--print-out-paths"))
    paths = publication_paths(*outputs)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        secret = root / "signing-key"
        secret.touch(mode=0o600)
        secret.write_text(key)
        del key
        cache = root / "cache"
        run("nix", "copy", "--to", f"file://{cache}?secret-key={secret}", *outputs)
        secret.unlink()
        (cache / "nix-cache-info").write_text("StoreDir: /nix/store\nWantMassQuery: 1\nPriority: 60\n")
        # nix copy exports full closures. Only upload the budgeted paths.
        metadata = [cache / (Path(p).name.split("-", 1)[0] + ".narinfo") for p in sorted(paths)]
        archives = []
        for path in metadata:
            info, archive_name = flatten_narinfo(path.read_text())
            path.write_text(info)
            archive = cache / archive_name
            (cache / "nar" / archive_name).rename(archive)
            archives.append(archive)
        release = json.loads(run("gh", "release", "view", TAG, "--repo", REPOSITORY, "--json", "assets"))
        existing = {asset['name'] for asset in release['assets']}
        for path in [cache / "nix-cache-info", *archives, *metadata]:
            if path.name not in existing:
                run("gh", "release", "upload", TAG, str(path), "--repo", REPOSITORY)
        # Validate both the downloaded archive and its signature from the public
        # endpoint, not just that GitHub accepted the upload.
        verify_outputs(root, outputs, Path("keys/cache.pub").read_text().strip())
        print("Verified signed application cache:", *outputs)


if __name__ == "__main__":
    main()
