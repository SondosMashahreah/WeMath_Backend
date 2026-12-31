"""Check every runtime pin. Surface the reviewed non-applicable advisory explicitly."""
import json
import os
from pathlib import Path
import subprocess
import sys

def run():
    locked = Path("ops/runtime.lock").read_text().splitlines()
    required = [x.strip() for x in Path("requirements.txt").read_text().splitlines()
                if x.strip() and not x.startswith("#")]
    if not set(required).issubset(locked) or not Path("app/cms/antivirus.py").is_file():
        raise SystemExit("Storage patch missing or requirements changed. Rebuild and review runtime.lock.")
    result = subprocess.run([sys.executable, "-m", "pip_audit", "--disable-pip", "--no-deps",
                             "-r", "ops/runtime.lock", "-f", "json", "--progress-spinner", "off"],
                            stdout=subprocess.PIPE, text=True)
    if result.returncode not in (0, 1):
        raise SystemExit("Audit failed")
    deps = json.loads(result.stdout)["dependencies"]
    if len(deps) != sum("==" in line for line in locked) or any("skip_reason" in d for d in deps):
        raise SystemExit("Incomplete dependency audit")
    blocked = False
    issues = 0
    for dep in deps:
        for issue in dep["vulns"]:
            issues += 1
            if (dep["name"].lower() == "pillow" and dep["version"] == "13.0.0"
                    and issue["id"] == "CVE-2026-137940" and not issue["fix_versions"]
                    and not any("imagemath" in p.read_text(encoding="utf-8").lower()
                                for p in Path("app").rglob("*.py"))):
                print("::warning::CVE-2026-137940 remains open. App does not use ImageMath. Recheck weekly.")
                if os.getenv("WM_ACCEPT_PILLOW_137940") != "true":
                    blocked = True
                    print("::error::Explicit risk review required before release.")
            else:
                print("::error::",dep["name"],dep["version"],issue["id"])
                blocked = True
    if blocked or (result.returncode and not issues):
        raise SystemExit(1)


if __name__ == "__main__":
    run()
