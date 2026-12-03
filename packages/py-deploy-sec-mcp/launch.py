"""Trusted runner-side launch. No pulling or interpreting release-supplied flags."""
import argparse
import re
import subprocess
import sys
from itertools import combinations
from pathlib import Path


def invocation(image, roots, mode):
    if not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9_./-]+@sha256:[a-f0-9]{64}", image):
        raise ValueError("image must use a registry digest")
    if mode not in ("mcp", "verify"):
        raise ValueError("invalid mode")
    paths = [Path(path).resolve(strict=True) for path in roots]
    if len(paths) != 4 or any(not p.is_dir() or p == Path("/") or
                              not re.fullmatch(r"/[A-Za-z0-9_./ -]+", str(p)) for p in paths):
        raise ValueError("invalid mount")
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in combinations(paths, 2)):
        raise ValueError("overlapping mounts")
    if any(paths[-1].iterdir()):
        raise ValueError("use a fresh artifact directory for each run")
    argv = ["podman", "run", "--rm", "--pull=never", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--userns=keep-id:uid=65532,gid=65532",
            "--user=65532:65532", "--pids-limit=256", "--memory=4g", "--cpus=2",
            "--ulimit=fsize=16777216:16777216", "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=256m",
            "--http-proxy=false"]
    if mode == "mcp":
        argv.append("-i")
    for src, dest, access in zip(paths, ("/workspace", "/policy", "/opt/offline-dbs", "/artifacts"),
                                 ("ro", "ro", "ro", "rw"), strict=True):
        argv.extend(["-v", f"{src}:{dest}:{access},Z"])
    return argv + [image] + (["verify"] if mode == "verify" else [])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("mcp", "verify"))
    parser.add_argument("image")
    parser.add_argument("release")
    parser.add_argument("policy")
    parser.add_argument("db")
    parser.add_argument("artifacts")
    ns = parser.parse_args()
    try:
        cmd = invocation(ns.image, [ns.release, ns.policy, ns.db, ns.artifacts], ns.mode)
        code = subprocess.run(cmd, shell=False, check=False, stderr=subprocess.DEVNULL).returncode
        if code:
            print("[ERRO] Verificação não aprovada. Próximo passo: confira o recibo ou verifique Podman, o digest e as montagens.",
                  file=sys.stderr)
        return code
    except (ValueError, OSError):
        print("[ERRO] Lançamento recusado. Próximo passo: confira o digest local e os quatro diretórios de montagem.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
