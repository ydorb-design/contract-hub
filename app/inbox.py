"""Read-only GitHub inbox: lists JSON files in a repo folder and downloads them.

Threads (or you) push starter-content JSON files into the folder. The hub polls it,
imports each file once (by path and content hash) and never writes back.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

REPO = os.environ.get("INBOX_REPO", "").strip()
TOKEN = (os.environ.get("GITHUB_INBOX_TOKEN") or os.environ.get("INBOX_TOKEN") or "").strip()
PATH = os.environ.get("INBOX_PATH", "inbox").strip().strip("/")
BRANCH = os.environ.get("INBOX_BRANCH", "main").strip()
POLL_SECONDS = int(os.environ.get("INBOX_POLL_MINUTES", "15")) * 60
MAX_BYTES = 2 * 1024 * 1024
AUDIO_PATH = os.environ.get("INBOX_AUDIO_PATH", "audio").strip().strip("/")
AUDIO_MAX_BYTES = 80 * 1024 * 1024
AUDIO_EXTS = (".mp3", ".m4a")
API = "https://api.github.com"


class NotFound(RuntimeError):
    pass


def enabled():
    return bool(REPO)


def _get(url, raw=False, limit=MAX_BYTES):
    headers = {"Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
               "User-Agent": "contract-hub", "X-GitHub-Api-Version": "2022-11-28"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError("GitHub refused the token. Check GITHUB_INBOX_TOKEN has read access to the repo.")
        if e.code == 404:
            raise NotFound(f"Not found: {REPO}/{PATH} on {BRANCH}. Check INBOX_REPO and that the token can see it.")
        raise RuntimeError(f"GitHub error {e.code}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Couldn't reach GitHub ({e.reason})")
    if len(data) > limit:
        raise RuntimeError(f"File is over {limit // (1024 * 1024)} MB")
    return data


def list_files():
    """[{path, name, sha, size}] for .json files in the inbox folder (not subfolders)."""
    url = f"{API}/repos/{REPO}/contents/{urllib.parse.quote(PATH)}?ref={urllib.parse.quote(BRANCH)}"
    items = json.loads(_get(url))
    if not isinstance(items, list):
        raise RuntimeError(f"{PATH} is a file, not a folder")
    return [{"path": i["path"], "name": i["name"], "sha": i["sha"], "size": i.get("size", 0)}
            for i in items if i.get("type") == "file" and i["name"].lower().endswith(".json")]


def download(path):
    url = f"{API}/repos/{REPO}/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(BRANCH)}"
    return json.loads(_get(url, raw=True).decode("utf-8-sig"))


def list_audio():
    """[{path, name, sha, size}] for audio files in the audio folder. Empty if the folder doesn't exist."""
    url = f"{API}/repos/{REPO}/contents/{urllib.parse.quote(AUDIO_PATH)}?ref={urllib.parse.quote(BRANCH)}"
    try:
        items = json.loads(_get(url))
    except NotFound:
        return []
    if not isinstance(items, list):
        return []
    return [{"path": i["path"], "name": i["name"], "sha": i["sha"], "size": i.get("size", 0)}
            for i in items if i.get("type") == "file" and i["name"].lower().endswith(AUDIO_EXTS)]


def download_bytes(path, limit=AUDIO_MAX_BYTES):
    url = f"{API}/repos/{REPO}/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(BRANCH)}"
    return _get(url, raw=True, limit=limit)
