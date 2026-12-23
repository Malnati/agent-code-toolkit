"""Publish toolkit/ubuntu from a reviewed, isolated runner. No report-file input."""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
from functools import partial
from pathlib import Path

REPO = "Malnati/agent-code-toolkit"
CONTEXT = "toolkit/ubuntu"
PATH = "/usr/local/bin:/usr/bin:/bin"
NETWORK = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy",
           "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR")


def require(condition):
    if not condition:
        raise ValueError("identidade, política, revisão ou evidência divergente")


def environment(names):
    return {"PATH": PATH, "LANG": "C.UTF-8",
            **{key: os.environ[key] for key in names if key in os.environ}}


def client(image, env):
    if image is None:
        return ["/usr/bin/curl"]
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", image))
    # Same managed proxy as lab/compose.yaml. No checkout, Docker socket or PAT in inspect.
    argv = ["/usr/local/bin/docker" if Path("/usr/local/bin/docker").is_file() else "/usr/bin/docker",
            "run", "--rm", "-i", "--pull=never", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--user=1000:1000", "--entrypoint=/usr/bin/curl"]
    for name in NETWORK:
        if name not in env or name.startswith("SSL_"):
            continue
        if env[name] == "http://proxy:8080":
            env[name] = f"http://{socket.gethostbyname('proxy')}:8080"
        argv.extend(["--env", name])
    argv.append(image)
    return argv


def exchange(path, payload, image, token):
    require(re.fullmatch(r"user|pulls/[1-9][0-9]*|git/commits/[a-f0-9]{40}|rules/branches/main|"
                         r"statuses/[a-f0-9]{40}|commits/[a-f0-9]{40}/status|rulesets", path))
    require((payload is not None) == (path.startswith("statuses/") or path == "rulesets"))
    route = "user" if path == "user" else "repos/" + REPO + "/" + path
    env = environment(NETWORK)
    argv = client(image, env)
    argv.extend(["-q", "--silent", "--max-time", "30", "--proto", "=https",
                 "--write-out", "\n%{http_code}\n%header{x-oauth-client-id}",
                 "--header", "@-", "--header", "Accept: application/vnd.github+json",
                 "--header", "X-GitHub-Api-Version: 2022-11-28", "https://api.github.com/" + route])
    if payload is not None:
        argv.extend(["--header", "Content-Type: application/json", "--data-binary", json.dumps(payload)])
    result = subprocess.run(
        argv, env=env, input=f"Authorization: Bearer {token}\n" if token else "",
        capture_output=True, text=True, check=True, timeout=180,
    )
    body, status, application = result.stdout.rsplit("\n", 2)
    return int(status), application.strip(), body


def probe(image):
    """GitHub /user must reject an anonymous request before sending a credential."""
    status, application, _ = exchange("user", None, image, None)
    print(f"[LOG] GitHub /user sem PAT retornou HTTP {status}. "
          f"Cliente OAuth presente={'sim' if application else 'não'}.")
    return status == 401 and not application


def api(path, payload=None, *, image=None):
    token = os.environ.get("AGENT_CODE_TOOLKIT_PAT")
    require(token and re.fullmatch(r"[a-zA-Z0-9_]+", token))
    status, application, body = exchange(path, payload, image, token)
    if application:
        raise PermissionError("identidade OAuth detectada em vez do PAT")
    if status == 403:
        permission = ("statuses=write" if path.startswith("statuses/") else
                      "administration=write" if path == "rulesets" else
                      "permissão de leitura da API")
        raise PermissionError(permission)
    require(status == (201 if payload is not None else 200))
    return json.loads(body)


def local_tree(head):
    def git(*args):
        return subprocess.run(
            ["/usr/bin/git", *args], env={"PATH": PATH, "GIT_CONFIG_NOSYSTEM": "1",
                                         "GIT_NO_REPLACE_OBJECTS": "1", "GIT_ALLOW_PROTOCOL": "file"},
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout.strip()

    require(git("rev-parse", "--show-toplevel") == str(Path.cwd()))
    require(git("remote", "get-url", "origin") == f"https://github.com/{REPO}.git")
    require(git("rev-parse", "HEAD") == head and not git("status", "--porcelain"))
    require(not git("ls-tree", "-r", head, "--", ".github/actions", ".github/workflows"))
    return git("rev-parse", "HEAD^{tree}")


def validate(head):
    # Only reviewed drivers run on the trusted host. Candidate tests stay in Docker.
    env = environment(NETWORK + ("HOME", "XDG_RUNTIME_DIR", "DOCKER_HOST", "CODEX_PROXY_CERT",
                                  "PYTHON_SECURITY_TOOL_DIR", "OFFLINE_CACHE_DIR"))
    env.update(TOOLKIT_EXPECT_COMMIT=head, GIT_NO_REPLACE_OBJECTS="1")
    for target in ("lab-revision", "lab-vps"):
        subprocess.run(["/usr/bin/make", target], env=env, stdin=subprocess.DEVNULL,
                       check=True, timeout=3600)


def inspect_revision(number, base, head, request):
    require(type(number) is int and number > 0)
    require(all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (base, head)) and base != head)
    tree = local_tree(head)
    pr = request(f"pulls/{number}")
    require(pr["state"] == "open" and pr["mergeable"] is True and pr["base"]["ref"] == "main")
    for key, expected in (("base", base), ("head", head)):
        require(pr[key]["repo"]["full_name"] == REPO and pr[key]["sha"] == expected)
    merge = pr["merge_commit_sha"]
    require(re.fullmatch("[0-9a-f]{40}", merge))
    commit = request("git/commits/" + merge)
    require([row["sha"] for row in commit["parents"]] == [base, head])
    require(commit["tree"]["sha"] == tree)
    rules = request("rules/branches/main")
    require(any(rule["type"] == "pull_request" for rule in rules))
    return rules


def protection(rules):
    for rule in rules:
        if rule["type"] == "required_status_checks":
            params = rule["parameters"]
            for check in params["required_status_checks"]:
                if check["context"] == CONTEXT:
                    require(params["strict_required_status_checks_policy"] is True)
                    return True
    return False


def publish(number, base, head, login, request, run, enforce):
    require(request("user")["login"] == login)
    protection(inspect_revision(number, base, head, request))
    run()
    inspect_revision(number, base, head, request)
    require(request("user")["login"] == login)
    payload = {"context": CONTEXT, "state": "success",
               "target_url": f"https://github.com/{REPO}/pull/{number}",
               "description": "Ubuntu aprovado para a base " + base}
    created = request("statuses/" + head, payload)
    require(created["context"] == CONTEXT and created["id"] > 0)
    require(created["creator"]["login"] == login and created["state"] == "success")
    combined = request("commits/" + head + "/status")
    require(combined["sha"] == head)
    results = [row for row in combined["statuses"] if row["context"] == CONTEXT]
    require(len(results) == 1 and results[0]["state"] == "success"
            and results[0]["id"] == created["id"]
            and results[0]["creator"]["login"] == login
            and results[0]["description"] == payload["description"])
    rules = inspect_revision(number, base, head, request)
    if enforce and not protection(rules):
        request("rulesets", {
            "name": "toolkit-ubuntu-main", "target": "branch", "enforcement": "active",
            "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
            "rules": [{"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [{"context": CONTEXT}],
            }}],
        })
        require(protection(inspect_revision(number, base, head, request)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-image", help="ID sha256 da imagem revisada do laboratório com curl")
    parser.add_argument("--probe", action="store_true", help="somente diagnóstico anônimo da rede")
    parser.add_argument("--pr", type=int)
    for name in ("base", "head", "login"):
        parser.add_argument("--" + name)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--require-status", action="store_true")
    args = parser.parse_args()
    if args.require_status and not args.publish:
        parser.error("--require-status exige --publish")
    if args.probe and args.publish:
        parser.error("--probe não permite publicação")
    if not args.probe and not all((args.pr, args.base, args.head, args.login)):
        parser.error("informe --pr, --base, --head e --login")
    try:
        if not probe(args.api_image):
            print("[ERRO] Não foi possível confirmar o acesso anônimo. "
                  "Próximo passo: confira a autenticação do proxy. Nenhum PAT enviado.", file=sys.stderr)
            return 1
        if args.probe:
            print("[LOG] GitHub recusou acesso anônimo. Próximo passo: verifique o emissor com o plano.")
            return 0
        if not os.environ.get("AGENT_CODE_TOOLKIT_PAT"):
            print("[ERRO] AGENT_CODE_TOOLKIT_PAT ausente. Próximo passo: confira o ambiente ativo.", file=sys.stderr)
            return 1
        request = partial(api, image=args.api_image)
        if args.publish:
            publish(args.pr, args.base, args.head, args.login, request,
                    lambda: validate(args.head), args.require_status)
            print(f"[LOG] Status confirmado para {args.head}. Próximo passo: confira a proteção e o PR.")
        else:
            require(request("user")["login"] == args.login)
            rules = inspect_revision(args.pr, args.base, args.head, request)
            print(f"[LOG] Plano conferido. Status obrigatório={protection(rules)}. "
                  "Próximo passo: revise o executor antes de publicar.")
    except PermissionError as error:
        print(f"[ERRO] GitHub recusou o acesso ({error}). Próximo passo: confira a credencial efetiva.",
              file=sys.stderr)
        return 1
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        print("[ERRO] Publicação não confirmada. Próximo passo: confira a revisão, "
              "o emissor, as validações e as regras.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
