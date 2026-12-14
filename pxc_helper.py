"""Helper around the PLEXOS Cloud CLI (plexos-cloud.exe) for the read-and-download jobs.

    python pxc_helper.py studies [--match REGEX]
    python pxc_helper.py sims --study ID [--match REGEX] [--active] [--progress]
    python pxc_helper.py download --study ID --out DIR MODEL [MODEL ...]
    python pxc_helper.py find-solutions --study ID [--match REGEX] SOLUTION_ID [SOLUTION_ID ...]

download: for each model takes the latest CompletedSuccess simulation, downloads its Raw solution zip and checks it
against the size the cloud reports and with a full zip test. A file that fails is renamed *.BROKEN.zip, never placed.
find-solutions: simulation id, model and run date for solution ids (full or the first 8 characters), e.g. to report
broken downloads to Energy Exemplar.
Starting and cancelling runs are left to the plain CLI and need the user's approval; archiving or deleting is never done (see SKILL.md).
"""
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path


def exe():
    found = shutil.which("plexos-cloud") or shutil.which("pxc")
    default = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "PLEXOS.Cloud" / "plexos-cloud.exe"
    if found:
        return found
    if default.is_file():
        return str(default)
    sys.exit("plexos-cloud.exe not found (install it from PLEXOS Cloud > Marketplace > Tools)")


def run(*args):
    """Run the CLI with JSON output; returns all JSON objects it printed (list output can come in several pages)."""
    try:
        p = subprocess.run([exe(), *args, "--format", "json", "--quiet"], capture_output=True, text=True, encoding="utf-8",
                           timeout=300)
    except subprocess.TimeoutExpired:  # an expired login waits for a browser login instead of failing
        sys.exit("CLI did not answer in 5 min: check 'pxc auth status' and log in again ('pxc auth login')")
    text, out, i, dec = p.stdout, [], 0, json.JSONDecoder()
    if "not logged in" in (p.stdout + p.stderr).lower() or "unauthenticated" in (p.stdout + p.stderr).lower():
        sys.exit("Not logged in: run 'pxc auth login' in a terminal first")
    while (i := text.find("[", i)) >= 0:
        try:
            obj, i = dec.raw_decode(text, i)
        except ValueError:
            i += 1
            continue
        out += [x for x in obj if isinstance(x, dict)] if isinstance(obj, list) else []
    if p.returncode and not out:
        sys.exit(f"CLI failed ({p.returncode}): {(p.stderr or p.stdout).strip()[:500]}")
    return out


def sims(study):
    return run("simulation", "list", "--studyId", study, "--orderBy", "CreatedAt", "--descending", "--top", "250")


def missing_at_start(path):
    """Bytes missing at the start of a cut zip (0 = none), from the end-of-central-directory record."""
    b = Path(path).read_bytes()
    i = b.rfind(b"PK\x05\x06")
    if i < 0:
        return None
    cd_size, cd_off = struct.unpack("<II", b[i + 12:i + 20])
    return cd_off + cd_size + (len(b) - i) - len(b)


def check_zip(path, expected):
    size = os.path.getsize(path)
    if size != expected:
        return f"size {size:,} instead of {expected:,} (missing at start: {missing_at_start(path)})"
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
        return f"corrupt entry {bad}" if bad else ""
    except Exception as e:
        return f"cannot open: {e}"


def cmd_studies(a):
    for s in run("study", "list", "--orderBy", "LastUpdatedAtUtc", "--descending", "--top", "250"):
        if not a.match or re.search(a.match, s["Name"], re.I):
            print(s["Id"], s["LastUpdatedAtUtc"][:16], s["Name"])


def cmd_sims(a):
    for s in sims(a.study):
        model = ",".join(s["Models"])
        if a.match and not re.search(a.match, model, re.I):
            continue
        if a.active and s["Status"] not in ("Running", "Queued"):
            continue
        pct = ""
        if a.progress and s["Status"] == "Running":
            p = subprocess.run([exe(), "simulation", "progress", "--simulationId", s["Id"]], capture_output=True, text=True)
            m = re.search(r"Percent Complete:\s*([\d.]+%)", p.stdout)
            pct = m.group(1) if m else "?"
        print(f"{s['Status']:<17} {pct:>7} {s['CreatedAt'][:16]} {s['Id']} {model}")


def cmd_find_solutions(a):
    want = {x.lower() for x in a.solutions}
    found = set()
    for s in sims(a.study):
        model = ",".join(s["Models"])
        if a.match and not re.search(a.match, model, re.I):
            continue
        for sol in {x["SolutionId"] for x in run("solution", "list", "--simulationId", s["Id"])}:
            hit = next((w for w in want if sol.lower().startswith(w)), None)
            if hit:
                found.add(hit)
                print(f"{model}  simulation {s['Id']}  solution {sol}  created {s['CreatedAt'][:16]}  {s['Status']}")
    for w in sorted(want - found):
        print(f"NOT FOUND     {w}")
    sys.exit(1 if want - found else 0)


def cmd_download(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    latest = {}
    for s in sorted(sims(a.study), key=lambda s: s["CreatedAt"]):
        if s["Status"] == "CompletedSuccess":
            for m in s["Models"]:
                latest[m] = s
    bad = 0
    for model in a.models:
        s = latest.get(model)
        if not s:
            print(f"NOT FINISHED  {model}")
            bad += 1
            continue
        sol = next(x["SolutionId"] for x in run("solution", "list", "--simulationId", s["Id"]) if x.get("Type") == "Raw")
        files = run("solution", "files", "list", "--solutionId", sol, "--type", "Raw")[0]["Files"]
        name, expected = files[0]["FileName"], files[0]["FileSizeBytes"]
        target = out / name
        if target.exists():
            print(f"EXISTS        {model}: {target} (not overwritten)")
            continue
        subprocess.run([exe(), "solution", "files", "download", "--solutionId", sol, "--type", "Raw", "-d", str(out), "--quiet"],
                       capture_output=True)
        problem = check_zip(target, expected) if target.exists() else "nothing downloaded"
        if problem:
            bad += 1
            if target.exists():
                target.rename(target.with_suffix(".BROKEN.zip"))
            print(f"BROKEN        {model}: {problem} (solution {sol})")
        else:
            print(f"OK            {model}: {expected:,} bytes (simulation {s['Id']}, solution {sol})")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("studies"); p.add_argument("--match"); p.set_defaults(f=cmd_studies)
    p = sub.add_parser("sims"); p.add_argument("--study", required=True); p.add_argument("--match")
    p.add_argument("--active", action="store_true"); p.add_argument("--progress", action="store_true"); p.set_defaults(f=cmd_sims)
    p = sub.add_parser("download"); p.add_argument("--study", required=True); p.add_argument("--out", required=True)
    p.add_argument("models", nargs="+"); p.set_defaults(f=cmd_download)
    p = sub.add_parser("find-solutions"); p.add_argument("--study", required=True); p.add_argument("--match")
    p.add_argument("solutions", nargs="+"); p.set_defaults(f=cmd_find_solutions)
    a = ap.parse_args()
    a.f(a)
