LAB := lab/.tmp
COMPOSE := docker compose -f lab/compose.yaml
MOBY := 8c7b0d245fcc96dcb12ded02e1c2a976933cda90
export LAB_PROXY := $(if $(filter http://proxy:8080,$(https_proxy)),http://$(shell getent ahostsv4 proxy | head -1 | cut -d" " -f1):8080,)
ARCH := linux-$(shell dpkg --print-architecture)
pin = jq -er --arg arch "$(ARCH)" '.pinned_third_party[] | select(.name=="codex") | $(1)' manifest/sources.lock
export CODEX_SHA = $(shell $(call pin,.assets[$$arch]))

.PHONY: cloud-setup cloud-maintenance lab-setup cloud-check cloud-test cloud-exec cloud-down native-test
cloud-setup lab-setup:
	@sh lab/setup-codex-cloud.sh

cloud-maintenance:
	@sh lab/maintain-codex-cloud.sh

cloud-check:
	@sh lab/setup-codex-cloud.sh --check

cloud-test:
	@sh lab/cloud-runtime.sh test

cloud-exec:
	@sh lab/cloud-runtime.sh exec

cloud-down:
	@sh lab/cloud-runtime.sh down

native-test:
	@sh lab/test-codex-cloud.sh

.PHONY: lab-docker-setup lab-build lab-test lab-unit
lab-docker-setup:
	@docker info --format '{{json .SecurityOptions}}' | jq -e 'index("name=rootless") != null'
	docker compose version
	mkdir -p $(LAB)
	@if test -n "$$LAB_PROXY"; then cp "$$CODEX_PROXY_CERT" $(LAB)/proxy.crt; else : >$(LAB)/proxy.crt; fi
	@set -e; cd $(LAB); \
	if ! echo "3320527d4568265ac97a077609b1bfd4cfd0d789eeb9239b7e094b1526675406  default.json" | sha256sum --status -c - 2>/dev/null; then \
	  curl --retry 3 -fsSL https://raw.githubusercontent.com/moby/profiles/$(MOBY)/seccomp/default.json -o default.json; \
	fi; \
	echo "3320527d4568265ac97a077609b1bfd4cfd0d789eeb9239b7e094b1526675406  default.json" | sha256sum -c -
	jq '.syscalls += [{"names":["clone","unshare","mount","umount2","pivot_root"],"action":"SCMP_ACT_ALLOW"}]' $(LAB)/default.json > $(LAB)/seccomp.json
	@set -e; if ! echo "$$CODEX_SHA  $(LAB)/codex.tgz" | sha256sum --status -c - 2>/dev/null; then \
	  url=$$($(call pin,.url + "/" + .filenames[$$arch])); \
	  curl --retry 3 -fsSL "$$url" -o $(LAB)/codex.tgz; \
	fi; echo "$$CODEX_SHA  $(LAB)/codex.tgz" | sha256sum -c -
	$(COMPOSE) config --quiet

lab-build: lab-docker-setup
	$(COMPOSE) build probe

lab-unit:
	sh tests/test-cloud-setup.sh
	python3 -m unittest discover -s lab
	node --test lab/external.test.mjs

.PHONY: lab-exec lab-validate
lab-exec lab-validate:
	@$(COMPOSE) exec -T -w /srv/workspaces/agent-code-toolkit codex \
	  /home/dev/.local/agent-code-toolkit/bin/node lab/control.mjs $@

lab-test: lab-unit lab-build
	$(COMPOSE) run --rm probe

EXEC := $(COMPOSE) exec -T codex
.PHONY: lab-up lab-down lab-shell lab-diff lab-codex lab-plan
lab-up: lab-build
	$(COMPOSE) up -d codex
	$(MAKE) lab-check
	@if test -n "$$LAB_CONFIG"; then $(EXEC) sh -ec 'cd "$$CODEX_HOME"; umask 077; tmp=$$(mktemp); cat > "$$tmp"; mv -T "$$tmp" config.toml' < "$$LAB_CONFIG"; fi
	@if test "$$LAB_LOGIN" = yes; then $(MAKE) lab-login; fi
lab-down:
	$(COMPOSE) down
lab-shell: lab-check
	$(COMPOSE) exec codex bash
lab-codex: lab-check
	$(COMPOSE) exec codex sh -c 'exec codex $${LAB_MODEL:+--model "$$LAB_MODEL"}'
lab-diff: lab-check
	$(EXEC) sh -ec 'for dir in */.git; do echo "$${dir%/.git}"; git -C "$${dir%/.git}" status --short --branch; done'
lab-plan: lab-check
	$(EXEC) sh -ec 'cd agent-code-toolkit && sh install/install.sh install --deployment codex-vps --target-user dev --workspace-root /srv/workspaces --dry-run'

.PHONY: lab-install lab-doctor
lab-install: lab-build
	@test -n "$$APPROVE_DEPS"
	mkdir -p $(LAB)/build
	git ls-files -z > $(LAB)/tracked
	tar --null --no-recursion --mode='go+rX' -cf $(LAB)/build/source.tar -T $(LAB)/tracked
	docker build -t agent-code-toolkit-lab:installed --build-arg LAB_PROXY --build-arg APPROVE_DEPS -f lab/toolkit/Dockerfile $(LAB)/build

lab-doctor: lab-check
	$(EXEC) toolkit-doctor

.PHONY: lab-default lab-login lab-run
lab-default: lab-build
	$(COMPOSE) -f lab/default.yaml run --rm probe

lab-login: lab-check
	@test -n "$$OPENAI_API_KEY" || { echo 'OPENAI_API_KEY ausente' >&2; exit 1; }
	@printf '%s' "$$OPENAI_API_KEY" | $(EXEC) codex login --with-api-key
	$(EXEC) codex login status

lab-run: lab-check
	$(EXEC) codex login status
	$(EXEC) sh -ec 'exec codex exec --skip-git-repo-check --sandbox workspace-write $${LAB_MODEL:+--model "$$LAB_MODEL"} -' < "$${LAB_PROMPT:-lab/smoke.md}"

.PHONY: lab-check
lab-check:
	@docker info --format '{{json .SecurityOptions}}' | jq -e 'index("name=rootless") != null'
	$(EXEC) sh -ec '\
	  id; test "$$(id -u)" = 1000; test ! -S /var/run/docker.sock; \
	  grep -Eq "^NoNewPrivs:[[:space:]]+1$$" /proc/self/status; \
	  grep -Eq "^CapEff:[[:space:]]+0+$$" /proc/self/status; \
	  for repo in agent-code-toolkit framey framey-agents framey-backend framey-devops framey-qa framey-sspa framey-website; do \
	    echo "$$repo"; test -w "$$repo" && test -w "$$repo/.git" || exit 1; \
	    test "$$(git -C "$$repo" rev-parse --show-toplevel)" = "$$PWD/$$repo"; \
	    git -C "$$repo" rev-parse --short HEAD; \
	  done'

.PHONY: lab-integration
lab-integration: lab-check
	$(EXEC) python3 -B /opt/probe.py
	@set -eu; file=$$(mktemp $(LAB)/mount-XXXXXXXX); \
	trap 'unlink "$$file"' EXIT; \
	$(COMPOSE) exec -T -w /srv/workspaces/agent-code-toolkit codex \
	  codex sandbox -c 'sandbox_mode="workspace-write"' -- sh -ec 'printf verified > "$$1"' sh "$$file"; \
	test "$$(cat "$$file")" = verified; echo "bind mount PASS"

.PHONY: lab-verify-chatgpt
lab-verify-chatgpt: lab-check
	@$(EXEC) sh -ec '\
	  test "$$(id -un)" = dev; \
	  unset OPENAI_API_KEY CODEX_API_KEY CODEX_ACCESS_TOKEN; \
	  status=$$(codex login status 2>&1) || { echo "Sessão ChatGPT ausente no container." >&2; exit 1; }; \
	  case "$$status" in *"Logged in using ChatGPT"*) ;; *) echo "É necessário login pelo ChatGPT." >&2; exit 1;; esac; \
	  umask 077; result=$$(mktemp /dev/shm/lab-response.XXXXXXXX); \
	  trap "unlink $$result" EXIT; \
	  a=$$(shuf -i 100-999 -n 1); b=$$(shuf -i 11-29 -n 1); \
	  timeout 90 codex exec -c forced_login_method=\"chatgpt\" --ephemeral \
	    --skip-git-repo-check --sandbox read-only $${LAB_MODEL:+--model "$$LAB_MODEL"} \
	    --output-last-message "$$result" "Quanto é $$a vezes $$b? Responda só com os dígitos, sem usar ferramentas." >/dev/null; \
	  test "$$(cat "$$result")" = "$$((a*b))" || { echo "Resposta inesperada." >&2; exit 1; }; \
	  echo "ChatGPT PASS (dev): $$a x $$b = $$((a*b))"'

.PHONY: lab-revision
lab-revision: lab-docker-setup
	docker build -t agent-code-toolkit-lab:checks lab/revision
	sh lab/validate-revision.sh

.PHONY: lab-vps
lab-vps: lab-build
	@test "$$(git rev-parse HEAD)" = "$$TOOLKIT_EXPECT_COMMIT"
	mkdir -p $(LAB)/vps
	git archive --format=tar HEAD > $(LAB)/vps/source.tar
	docker build --build-arg LAB_PROXY -f lab/revision/vps.Dockerfile $(LAB)/vps
	@test "$$(git rev-parse HEAD)" = "$$TOOLKIT_EXPECT_COMMIT"
