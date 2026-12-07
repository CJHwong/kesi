#!/usr/bin/env python3
"""Inspect and reconcile Syncthing folders. Standard library only, single file.

Self-contained on purpose: the same file runs on a peer over a pipe, with no
install step and no credential on the command line.

    python3 syncthing_check.py report --files > local.json
    ssh peer python3 - report --files < syncthing_check.py > peer.json
    python3 syncthing_check.py compare local.json peer.json

Subcommands:
    report      this host's folders, ignores, conflicts, tracked inventory
    compare     two reports -> what actually differs, with a verdict per folder
    conflicts   classify .sync-conflict copies against their live counterpart
    rescan      trigger a rescan and poll until the folder is idle
"""
import argparse
import datetime
import difflib
import hashlib
import json
import os
import socket
import ssl
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

CONFIG_CANDIDATES = [
    "~/Library/Application Support/Syncthing/config.xml",   # macOS
    "~/.local/state/syncthing/config.xml",                  # Linux, newer
    "~/.config/syncthing/config.xml",                       # Linux, older
    "~/snap/syncthing/common/syncthing/config.xml",         # snap
]
CONFLICT_MARK = ".sync-conflict-"


# --------------------------------------------------------------------------
# Syncthing REST client
# --------------------------------------------------------------------------

class SyncthingError(RuntimeError):
    pass


def find_config():
    override = os.environ.get("SYNCTHING_CONFIG")
    if override:
        path = os.path.expanduser(override)
        if not os.path.exists(path):
            raise SyncthingError(f"SYNCTHING_CONFIG points at a missing file: {path}")
        return path
    for candidate in CONFIG_CANDIDATES:
        path = os.path.expanduser(candidate)
        if os.path.exists(path):
            return path
    raise SyncthingError("no Syncthing config.xml found; set SYNCTHING_CONFIG")


class Client:
    def __init__(self):
        self.config_path = find_config()
        self.root = ET.parse(self.config_path).getroot()
        gui = self.root.find("gui")
        if gui is None:
            raise SyncthingError(f"no <gui> section in {self.config_path}")
        self.address = gui.findtext("address") or "127.0.0.1:8384"
        self.apikey = gui.findtext("apikey") or ""
        self.scheme = "https" if gui.get("tls") == "true" else "http"

    def _open(self, path, method, timeout):
        req = urllib.request.Request(
            f"{self.scheme}://{self.address}{path}",
            headers={"X-API-Key": self.apikey},
            method=method,
        )
        ctx = ssl._create_unverified_context() if self.scheme == "https" else None
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)

    def get(self, path, timeout=180, retries=3):
        """A large rescan makes the API stall for a while, so retry rather than die."""
        last = None
        for attempt in range(retries):
            try:
                body = self._open(path, "GET", timeout).read()
                text = body.decode("utf-8", "replace").strip()
                return json.loads(text) if text[:1] in "{[" else text
            except Exception as exc:               # noqa: BLE001
                last = exc
                time.sleep(3 * (attempt + 1))
        raise SyncthingError(f"GET {path} failed after {retries} tries: {last}")

    def post(self, path, timeout=180):
        return self._open(path, "POST", timeout).status

    def folders(self):
        out = []
        for f in self.root.findall("folder"):
            fid = f.get("id")
            if not fid:
                continue
            out.append({
                "id": fid,
                "label": f.get("label") or fid,
                "path": os.path.expanduser(f.get("path") or ""),
            })
        return out


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------

def read_ignore(folder_path):
    """The .stignore is per device and Syncthing never syncs it, so drift between
    hosts is invisible until you diff it yourself. Capture it in every report."""
    path = os.path.join(folder_path, ".stignore")
    if not os.path.exists(path):
        return {"present": False, "sha256": None, "lines": []}
    raw = open(path, "rb").read()
    lines = raw.decode("utf-8", "replace").splitlines()
    return {
        "present": True,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "lines": lines,
    }


def find_conflicts(folder_path):
    out = []
    for dirpath, dirnames, filenames in os.walk(folder_path):
        if ".stversions" in dirnames:
            dirnames.remove(".stversions")
        for name in filenames:
            if CONFLICT_MARK in name:
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                out.append({
                    "path": os.path.relpath(full, folder_path),
                    "abs_path": full,
                    "size": st.st_size,
                    "mtime": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                })
    return sorted(out, key=lambda e: e["path"])


def tracked_inventory(client, folder_id):
    """The set of files Syncthing actually tracks, straight from its index.

    This is the number that matters. Walking the disk instead means
    reimplementing .stignore matching, which is easy to get subtly wrong.
    It also sidesteps a trap in localBytes: some hosts count a directory entry
    as 128 bytes and others as 0, so two converged folders report different
    localBytes. Summing file sizes from the index is host-independent.
    """
    tree = client.get(f"/rest/db/browse?folder={folder_id}&levels=-1", timeout=600)
    files = {}
    def walk(nodes, prefix=""):
        for entry in nodes:
            name = entry.get("name", "")
            path = prefix + name
            children = entry.get("children")
            if children is not None:
                walk(children, path + "/")
            elif entry.get("type") == "FILE_INFO_TYPE_FILE":
                files[path] = entry.get("size", 0)
    if isinstance(tree, list):
        walk(tree)
    return files


def cmd_report(args):
    client = Client()
    wanted = set(args.folder or [])
    report = {
        "host": socket.gethostname(),
        "device_id": client.get("/rest/system/status").get("myID", ""),
        "version": (client.get("/rest/system/version") or {}).get("version", ""),
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "connections": [],
        "folders": {},
    }
    conns = client.get("/rest/system/connections").get("connections", {})
    for dev, info in conns.items():
        report["connections"].append({
            "device_id": dev,
            "connected": info.get("connected"),
            "version": info.get("clientVersion", ""),
        })
    for folder in client.folders():
        label = folder["label"]
        if wanted and label not in wanted and folder["id"] not in wanted:
            continue
        status = client.get(f"/rest/db/status?folder={folder['id']}")
        ignore = read_ignore(folder["path"])
        parsed = client.get(f"/rest/db/ignores?folder={folder['id']}")
        entry = {
            "id": folder["id"],
            "path": folder["path"],
            "state": status.get("state"),
            "localFiles": status.get("localFiles"),
            "localDirectories": status.get("localDirectories"),
            "globalFiles": status.get("globalFiles"),
            "localBytes": status.get("localBytes"),
            "needTotalItems": status.get("needTotalItems"),
            "needBytes": status.get("needBytes"),
            "errors": status.get("errors"),
            "pullErrors": status.get("pullErrors"),
            "ignore": ignore,
            "ignore_parse_error": (parsed or {}).get("error"),
            "folder_errors": (client.get(f"/rest/folder/errors?folder={folder['id']}") or {}).get("errors", []),
            "conflicts": find_conflicts(folder["path"]) if os.path.isdir(folder["path"]) else [],
        }
        if args.files:
            files = tracked_inventory(client, folder["id"])
            entry["files"] = files
            entry["file_count"] = len(files)
            entry["file_bytes"] = sum(files.values())
        report["folders"][label] = entry
    json.dump(report, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


# --------------------------------------------------------------------------
# compare
# --------------------------------------------------------------------------

IGNORED_FILES_ERROR = "contains ignored files"


def deletable_hint(folder_errors, ignore_lines):
    """Explain a 'contains ignored files' pull error, when the folder has one.

    Syncthing refuses to delete a directory the peer removed while it still
    holds locally-ignored files, and the folder then sits on a permanent pull
    error. The (?d) prefix is what releases those files.

    This is deliberately driven by an observed error rather than by linting
    every pattern. Most ignore entries never need (?d): a bare filename, or a
    directory no peer ever deletes, is fine without it. Warning on all of them
    buries the one pattern that actually matters.
    """
    stuck = [e for e in folder_errors if IGNORED_FILES_ERROR in (e.get("error") or "")]
    if not stuck:
        return []
    candidates = []
    for line in ignore_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "#", "!", "(?d)")):
            continue
        if any(stripped.split("/")[0].rstrip("*") in e.get("path", "") for e in stuck):
            candidates.append(stripped)
    msg = [f"{len(stuck)} paths are stuck on '{IGNORED_FILES_ERROR}'; "
           f"add (?d) to the ignore pattern covering them so Syncthing may remove them"]
    if candidates:
        msg.append(f"    likely patterns: {', '.join(candidates[:6])}")
    return msg


def compare_folder(name, a, b, a_host, b_host):
    findings = []
    verdict = "CONVERGED"

    for host, side in ((a_host, a), (b_host, b)):
        if side.get("errors"):
            verdict = "ERRORS"
            findings.append(f"{host}: {side['errors']} folder errors")
            for err in side.get("folder_errors", [])[:10]:
                findings.append(f"    {err.get('path')}: {err.get('error')}")
            for line in deletable_hint(side.get("folder_errors", []),
                                       side.get("ignore", {}).get("lines", [])):
                findings.append(f"{host}: {line}")
        if side.get("needTotalItems"):
            verdict = "SYNCING"
            findings.append(f"{host}: {side['needTotalItems']} items still needed")
        if side.get("ignore_parse_error"):
            verdict = "ERRORS"
            findings.append(f"{host}: .stignore parse error: {side['ignore_parse_error']}")
        for conflict in side.get("conflicts", []):
            findings.append(f"{host}: conflict copy {conflict['path']} ({conflict['size']} bytes)")
            if verdict == "CONVERGED":
                verdict = "CONFLICTS"

    ia, ib = a.get("ignore", {}), b.get("ignore", {})
    if ia.get("sha256") != ib.get("sha256"):
        verdict = "IGNORE-DRIFT" if verdict == "CONVERGED" else verdict
        findings.append(f".stignore differs ({a_host} vs {b_host}):")
        diff = difflib.unified_diff(
            ia.get("lines", []), ib.get("lines", []),
            fromfile=f"{a_host}/.stignore", tofile=f"{b_host}/.stignore", lineterm="",
        )
        findings.extend("    " + line for line in list(diff)[:60])

    fa, fb = a.get("files"), b.get("files")
    if fa is not None and fb is not None:
        only_a = sorted(set(fa) - set(fb))
        only_b = sorted(set(fb) - set(fa))
        mismatch = sorted(p for p in set(fa) & set(fb) if fa[p] != fb[p])
        if only_a or only_b or mismatch:
            verdict = "DIVERGED" if verdict in ("CONVERGED", "IGNORE-DRIFT") else verdict
        for path in only_a[:20]:
            findings.append(f"only on {a_host}: {path}")
        for path in only_b[:20]:
            findings.append(f"only on {b_host}: {path}")
        for path in mismatch[:20]:
            findings.append(f"size differs {fa[path]} vs {fb[path]}: {path}")
        if len(only_a) > 20 or len(only_b) > 20 or len(mismatch) > 20:
            findings.append(
                f"... {len(only_a)} only-{a_host}, {len(only_b)} only-{b_host}, "
                f"{len(mismatch)} size mismatches in total"
            )
    else:
        findings.append("no --files inventory in one or both reports; "
                        "counts compared only, run report --files for a real check")

    return verdict, findings


def cmd_compare(args):
    a = json.load(open(args.report_a))
    b = json.load(open(args.report_b))
    a_host = a.get("host", "A")
    b_host = b.get("host", "B")
    print(f"# Syncthing comparison: {a_host} vs {b_host}")
    print(f"{a_host}: device {a.get('device_id','')[:7]}  syncthing {a.get('version','')}  {a.get('generated_at','')}")
    print(f"{b_host}: device {b.get('device_id','')[:7]}  syncthing {b.get('version','')}  {b.get('generated_at','')}")
    print()

    names = sorted(set(a["folders"]) | set(b["folders"]))
    print(f"{'FOLDER':<24}{'VERDICT':<14}{'FILES A':>10}{'FILES B':>10}{'NEED A':>8}{'NEED B':>8}{'ERR':>5}")
    detail = []
    worst = "CONVERGED"
    # Ordered by how much it should worry a reader. A folder configured on only
    # one machine is usually deliberate, and a folder mid-transfer resolves
    # itself; a real content divergence or a pull error does not.
    rank = {"CONVERGED": 0, "ONE-SIDED": 1, "SYNCING": 2, "CONFLICTS": 3,
            "IGNORE-DRIFT": 4, "DIVERGED": 5, "ERRORS": 6}
    for name in names:
        fa, fb = a["folders"].get(name), b["folders"].get(name)
        if not fa or not fb:
            only = a_host if fa else b_host
            print(f"{name:<24}{'ONE-SIDED':<14}{'-':>10}{'-':>10}{'-':>8}{'-':>8}{'-':>5}")
            detail.append((name, "ONE-SIDED", [f"folder configured only on {only}"]))
            worst = max(worst, "ONE-SIDED", key=lambda v: rank[v])
            continue
        verdict, findings = compare_folder(name, fa, fb, a_host, b_host)
        worst = max(worst, verdict, key=lambda v: rank[v])
        ca = fa.get("file_count", fa.get("localFiles"))
        cb = fb.get("file_count", fb.get("localFiles"))
        errs = (fa.get("errors") or 0) + (fb.get("errors") or 0)
        print(f"{name:<24}{verdict:<14}{ca:>10}{cb:>10}"
              f"{fa.get('needTotalItems',0):>8}{fb.get('needTotalItems',0):>8}{errs:>5}")
        if findings:
            detail.append((name, verdict, findings))

    for name, verdict, findings in detail:
        print(f"\n## {name} [{verdict}]")
        for line in findings:
            print(f"  {line}")

    print(f"\nOverall: {worst}")
    return 0 if worst == "CONVERGED" else 1


# --------------------------------------------------------------------------
# conflicts
# --------------------------------------------------------------------------

def live_counterpart(conflict_path):
    """Strip '.sync-conflict-YYYYMMDD-HHMMSS-DEVICE' from the name."""
    directory, name = os.path.split(conflict_path)
    idx = name.find(CONFLICT_MARK)
    if idx < 0:
        return None
    tail = name[idx + len(CONFLICT_MARK):]
    # tail looks like 20260828-152514-LP5VHZU.jsonl (suffix optional)
    dot = tail.find(".")
    suffix = tail[dot:] if dot >= 0 else ""
    return os.path.join(directory, name[:idx] + suffix)


def common_prefix_bytes(a, b):
    """Longest shared prefix, by binary search.

    Worth doing properly: comparing only the first min(len) bytes with a naive
    byte-count check reports a false 'diverged' whenever the shorter file ends
    on a newline the longer one continues past. Append-only logs and JSONL
    transcripts are almost always a clean prefix, and calling one 'diverged'
    turns a safe delete into a scary manual merge.
    """
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a[:mid] == b[:mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


def classify_conflict(conflict_path):
    live = live_counterpart(conflict_path)
    result = {"conflict": conflict_path, "live": live}
    if not live or not os.path.exists(live):
        result["verdict"] = "NO_LIVE_FILE"
        result["note"] = "the non-conflict counterpart is gone; nothing to compare against"
        return result
    a = open(live, "rb").read()
    b = open(conflict_path, "rb").read()
    shared = common_prefix_bytes(a, b)
    lines_live = a.count(b"\n")
    lines_conflict = b.count(b"\n")
    lines_shared = a[:shared].count(b"\n")
    result.update({
        "live_bytes": len(a), "conflict_bytes": len(b),
        "live_lines": lines_live, "conflict_lines": lines_conflict,
        "shared_lines": lines_shared,
        "unique_to_live": lines_live - lines_shared,
        "unique_to_conflict": lines_conflict - lines_shared,
    })
    if a == b:
        result["verdict"] = "IDENTICAL"
    elif result["unique_to_conflict"] == 0:
        result["verdict"] = "SAFE_TO_DELETE"
        result["note"] = "conflict copy is a strict prefix of the live file: it holds no unique line"
    elif result["unique_to_live"] == 0:
        result["verdict"] = "CONFLICT_IS_SUPERSET"
        result["note"] = "the live file is the prefix; the conflict copy has the newer content"
    else:
        result["verdict"] = "DIVERGED"
        result["note"] = "both sides hold unique lines; a human decides what the merged file is"
    return result


def iter_conflicts(targets):
    for target in targets:
        if os.path.isfile(target) and CONFLICT_MARK in os.path.basename(target):
            yield target
        elif os.path.isdir(target):
            for dirpath, _dirnames, filenames in os.walk(target):
                for name in sorted(filenames):
                    if CONFLICT_MARK in name:
                        yield os.path.join(dirpath, name)


def cmd_conflicts(args):
    results = [classify_conflict(p) for p in iter_conflicts(args.target)]
    if args.json:
        json.dump(results, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        if not results:
            print("no conflict copies found")
        for r in results:
            print(f"\n{r['verdict']}: {r['conflict']}")
            if "live_bytes" in r:
                print(f"  live     {r['live_bytes']:>12} bytes  {r['live_lines']:>7} lines")
                print(f"  conflict {r['conflict_bytes']:>12} bytes  {r['conflict_lines']:>7} lines")
                print(f"  shared   {r['shared_lines']:>7} lines   "
                      f"unique->live {r['unique_to_live']}  unique->conflict {r['unique_to_conflict']}")
            if r.get("note"):
                print(f"  {r['note']}")
    safe = [r for r in results if r["verdict"] in ("SAFE_TO_DELETE", "IDENTICAL")]
    if args.delete_safe:
        for r in safe:
            os.remove(r["conflict"])
            print(f"deleted {r['conflict']}")
    elif safe:
        print(f"\n{len(safe)} copies carry no unique content; re-run with --delete-safe to remove them")
    risky = [r for r in results if r["verdict"] in ("DIVERGED", "CONFLICT_IS_SUPERSET")]
    if risky:
        print(f"{len(risky)} need a human decision and were left alone")
    return 0


# --------------------------------------------------------------------------
# rescan
# --------------------------------------------------------------------------

def cmd_rescan(args):
    client = Client()
    by_name = {}
    for folder in client.folders():
        by_name[folder["label"]] = folder["id"]
        by_name[folder["id"]] = folder["id"]
    targets = [by_name[n] for n in args.folder if n in by_name]
    missing = [n for n in args.folder if n not in by_name]
    for name in missing:
        print(f"unknown folder: {name}", file=sys.stderr)
    if not targets:
        return 1
    for fid in targets:
        client.post(f"/rest/db/scan?folder={fid}")
        print(f"scan triggered: {fid}")
    if not args.wait:
        return 0
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        done = True
        rows = []
        for fid in targets:
            s = client.get(f"/rest/db/status?folder={fid}")
            rows.append(f"{fid} {s.get('state'):<10} files={s.get('localFiles')} "
                        f"need={s.get('needTotalItems')} err={s.get('errors')}")
            if s.get("state") != "idle" or s.get("needTotalItems"):
                done = False
        print(" | ".join(rows))
        if done:
            return 0
        time.sleep(args.interval)
    print("timed out waiting for idle", file=sys.stderr)
    return 1


# --------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("report", help="emit this host's Syncthing state as JSON")
    p.add_argument("--folder", action="append", help="folder label or id; repeatable")
    p.add_argument("--files", action="store_true",
                   help="include the tracked file inventory (needed for a real comparison)")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("compare", help="diff two reports")
    p.add_argument("report_a")
    p.add_argument("report_b")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("conflicts", help="classify .sync-conflict copies")
    p.add_argument("target", nargs="+", help="a folder to walk, or specific conflict files")
    p.add_argument("--json", action="store_true")
    p.add_argument("--delete-safe", action="store_true",
                   help="remove copies that hold no unique line")
    p.set_defaults(func=cmd_conflicts)

    p = sub.add_parser("rescan", help="trigger a rescan and optionally wait for idle")
    p.add_argument("folder", nargs="+", help="folder label or id")
    p.add_argument("--wait", action="store_true")
    p.add_argument("--interval", type=int, default=20)
    p.add_argument("--timeout", type=int, default=3600)
    p.set_defaults(func=cmd_rescan)

    args = parser.parse_args()
    try:
        return args.func(args)
    except SyncthingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
