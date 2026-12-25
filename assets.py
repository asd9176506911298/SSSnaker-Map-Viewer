"""Download and read the game's remote assets (Cocos Creator 2.4 bundles)."""
import base64
import io
import json
import os
import re
import zipfile
from pathlib import Path

import lz4.frame
import requests
from Crypto.Cipher import AES
from requests.adapters import HTTPAdapter

BASE_URL = "https://res.snakesvc.com"
CACHE = Path("cache")
# (key, iv) used by the game client; if they stop working they are read from its script
DEFAULT_KEYS = ("mdy8155zs2619lfm", "s9mnbdk1giu2e3wn")
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

session = requests.Session()
session.mount("https://", HTTPAdapter(max_retries=3))


def decode_uuid(short):
    """Expand a 22-character Cocos uuid to its full form."""
    short = short.split("@")[0]
    if len(short) != 22:
        return short
    h = short[:2]
    for i in range(2, 22, 2):
        a, b = B64.index(short[i]), B64.index(short[i + 1])
        h += f"{a >> 2:x}{((a & 3) << 2) | (b >> 4):x}{b & 15:x}"
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def aes_decode(text, key, iv):
    """Decode an encrypted config (AES-CBC, then LZ4)."""
    data = AES.new(key.encode(), AES.MODE_CBC, iv.encode()).decrypt(base64.b64decode(text))
    try:
        return lz4.frame.LZ4FrameDecompressor().decompress(data).decode("utf-8")
    except RuntimeError:
        return data.rstrip(b"\0").decode("utf-8")


def load_manifest():
    r = session.get(f"{BASE_URL}/assets/res.json", timeout=30)
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        return json.loads(zf.read("res.json"))


def walk_named(node, accept):
    """Yield (name, value) pairs found anywhere in Cocos serialized data."""
    if isinstance(node, list):
        for prev, item in zip([None] + node, node):
            if isinstance(prev, str) and accept(prev, item):
                yield prev, item
            else:
                yield from walk_named(item, accept)
    elif isinstance(node, dict):
        for item in node.values():
            yield from walk_named(item, accept)


class Assets:
    def __init__(self, files):
        self.files = files
        self.configs = {}
        for key in files:
            if re.fullmatch(r"(.*/)?config(\.\w+)?\.json", key):
                cfg = self.json(key)
                if isinstance(cfg, dict) and "paths" in cfg:
                    self.configs[key] = cfg

        # (bundle prefix, file stem) -> keys
        self.by_stem = {}
        for key in files:
            if "/import/" in key or "/native/" in key:
                prefix = re.split(r"(?:import|native)/", key)[0]
                stem = key.rsplit("/", 1)[-1].split(".")[0]
                self.by_stem.setdefault((prefix, stem), []).append(key)

        # full uuid -> [(bundle prefix, index, config)]
        self.where = {}
        for cfg_key, cfg in self.configs.items():
            prefix = cfg_key[: cfg_key.rfind("/") + 1]
            for i, short in enumerate(cfg["uuids"]):
                self.where.setdefault(decode_uuid(short), []).append((prefix, i, cfg))

    def path(self, key):
        """Local path of an asset, downloading it if it is not cached."""
        if key.startswith("/") or ".." in key.split("/"):
            raise ValueError(f"unsafe asset key: {key}")
        path = CACHE / key
        meta = self.files[key]
        if not (path.exists() and path.stat().st_size == meta.get("size")):
            stem, ext = key.rsplit(".", 1)
            r = session.get(f"{BASE_URL}/assets/{stem}.{meta['md5']}.{ext}", timeout=60)
            r.raise_for_status()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.content)
        return path

    def text(self, key):
        raw = self.path(key).read_bytes()
        if raw[:2] == b"PK":  # many files on the server are zipped
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                raw = zf.read(zf.namelist()[0])
        return raw.decode("utf-8-sig")

    def json(self, key):
        return json.loads(self.text(key))

    def script_keys(self):
        """(key, iv) read from the game's own script, or None."""
        for name in self.files:
            if not re.fullmatch(r"(.*/)?main/index(\.\w+)?\.js", name):
                continue
            source = self.text(name)
            found = [re.search(rf"""_aesKey{n}\s*=\s*["']([^"']+)["']""", source) for n in (1, 2)]
            if all(found):
                return tuple(m.group(1) for m in found)
        return None

    def decrypt_json(self, text):
        """Try the built-in keys first, then the ones in the game's script."""
        for source in (lambda: DEFAULT_KEYS, self.script_keys):
            keys = source()
            if keys is None:
                continue
            try:
                return json.loads(aes_decode(text, *keys))
            except ValueError:  # wrong key: the output is not valid text / JSON
                print("AES keys did not work, trying the next source", flush=True)
        raise SystemExit("Cannot decrypt the config: update DEFAULT_KEYS in assets.py.")

    def named(self, name):
        """All uuids of the assets called `name`."""
        return {
            decode_uuid(cfg["uuids"][int(idx)])
            for cfg in self.configs.values()
            for idx, info in cfg["paths"].items()
            if info[0].rsplit("/", 1)[-1] == name
        }

    def section(self, uuid):
        """(shared uuid list, data section) of an import asset, single file or pack."""
        for prefix, i, cfg in self.where.get(uuid, []):
            for key in self.by_stem.get((prefix, uuid), []):
                if "/import/" in key:
                    data = self.json(key)
                    if isinstance(data, list):
                        return data[1], data[5:11]
            for pack_id, members in cfg.get("packs", {}).items():
                if i not in members:
                    continue
                for key in self.by_stem.get((prefix, pack_id), []):
                    data = self.json(key)
                    if isinstance(data, list):
                        return data[1], data[5][members.index(i)]
        return None

    def named_value(self, name, accept):
        for uuid in self.named(name):
            for prefix, i, cfg in self.where.get(uuid, []):
                stems = [uuid] + [p for p, m in cfg.get("packs", {}).items() if i in m]
                for stem in stems:
                    for key in self.by_stem.get((prefix, stem), []):
                        if "/import/" not in key:
                            continue
                        for found, value in walk_named(self.json(key), accept):
                            if found == name:
                                return value
        return None

    def config(self, name):
        """Rows of an encrypted config TextAsset, or None if it does not exist."""
        text = self.named_value(name, lambda n, v: n == name and isinstance(v, str) and len(v) >= 16)
        if text is None:
            return None
        rows = self.decrypt_json(text)
        return list(rows.values()) if isinstance(rows, dict) else rows

    def arena_chapters(self):
        """Rows of the arenaChapter config (season, chapter, theme, ...)."""
        rows = self.config("arenaChapter")
        if rows is None:
            raise SystemExit("arenaChapter config not found")
        return rows

    def maps(self, names):
        """{map name: map data} for the requested map names."""
        found = {}
        for name in sorted(names):
            data = self.named_value(name, lambda n, v: isinstance(v, dict) and "challengeMap" in v)
            if data:
                found[name] = data
        return found

    def map_names(self, pattern):
        return {
            info[0].rsplit("/", 1)[-1]
            for cfg in self.configs.values()
            for info in cfg["paths"].values()
            if re.fullmatch(pattern, info[0].rsplit("/", 1)[-1])
        }
