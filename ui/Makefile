# Run every target from this directory (ui/).
.PHONY: sync dev demo account admin dev-keys lint

KEYS ?= $(HOME)/.aiab-dev
PORT ?= 8090
DEMO_PORT ?= 8093
DEMO_DIR ?= product-data/demo
AIAB_DEMO_STAGE_SECONDS ?= 6

sync:
	uv sync

# With dev keys made, the server certifies each member's browser key on their first Sign
# (AIAB_LAB_ROOT_KEY and AIAB_AUDITOR_ROOT_KEY from $(KEYS)/lab-root.key and auditor-root.key), and the
# lab card offers the server's Sign to the auditor (AIAB_LAB_KEY from lab.key).
dev:
	$(if $(wildcard $(KEYS)/lab.key),AIAB_LAB_KEY=$$(cat $(KEYS)/lab.key) AIAB_LAB_CERTIFICATE=$$(cat $(KEYS)/lab.cert),) $(if $(wildcard $(KEYS)/lab-root.key),AIAB_LAB_ROOT_KEY=$$(cat $(KEYS)/lab-root.key),) $(if $(wildcard $(KEYS)/auditor-root.key),AIAB_AUDITOR_ROOT_KEY=$$(cat $(KEYS)/auditor-root.key),) uv run uvicorn server.app:app --reload --port $(PORT)

# The product as a demo: test keys, synthetic logs, simulated runs, and a state folder of its
# own (README.md, "The product"). No --reload: a reload ends a run and the check for new
# commits. The empty variables keep a key in ui/.env from fetching real logs and from offering
# the old "Sign for the lab". The session secret is made once, beside the keys, so that a
# restart signs nobody out. A simulated run shows each of its five stages for
# AIAB_DEMO_STAGE_SECONDS; with 0 it ends at once.   make demo AIAB_GIT_FILE_ROOTS=$HOME/plans
demo: $(KEYS)/session-secret
	@test -f $(KEYS)/lab-root.key -a -f $(KEYS)/auditor-root.key -a -f $(KEYS)/trust.json || { echo "No test keys in $(KEYS). Run make dev-keys first."; exit 1; }
	AIAB_PRODUCT_DIR=$(DEMO_DIR) AIAB_RUN_MODE=demo AIAB_LOGS_SYNTHETIC=1 AIAB_LOG_SOURCES=prod,plant \
	AIAB_DEMO_STAGE_SECONDS=$(AIAB_DEMO_STAGE_SECONDS) \
	$(if $(AIAB_GIT_FILE_ROOTS),AIAB_GIT_FILE_ROOTS="$(AIAB_GIT_FILE_ROOTS)") \
	AIAB_LOG_KEY= AIAB_PROXY_KEY= AIAB_LOG_SERVER_KEY= AIAB_PROXY_SERVER_KEY= AIAB_PLANT_HUB_KEY= \
	AIAB_LAB_KEY= AIAB_LAB_CERTIFICATE= AIAB_TRUST_FILE=$(KEYS)/trust.json \
	AIAB_LAB_ROOT_KEY=$$(cat $(KEYS)/lab-root.key) AIAB_AUDITOR_ROOT_KEY=$$(cat $(KEYS)/auditor-root.key) \
	UI_SESSION_SECRET=$$(cat $(KEYS)/session-secret) \
	uv run uvicorn server.app:app --port $(DEMO_PORT)

.DELETE_ON_ERROR:
$(KEYS)/session-secret:
	@mkdir -p $(KEYS)
	@umask 077; uv run python -c "import secrets; print(secrets.token_hex(32))" > $@

# WorkOS login: admins are the lab, everyone else the auditor.   make admin EMAIL=teddy@lucid.example
# (REMOVE=1 takes them off; writes ui/admins.json, which is committed: commit and deploy)
admin:
	uv run python -m server.auth admin $(EMAIL) $(if $(REMOVE),--remove,)

# Local accounts (with or without WorkOS): make account NAME=teddy PARTY=lab
# (prompts for a password; writes ui/accounts.json)
account:
	uv run python -m server.auth add $(NAME) $(PARTY)

# Development party keys outside the repository, in the box's key format, plus a trust
# file that pins them. Start the server with AIAB_TRUST_FILE=$(KEYS)/trust.json.
dev-keys:
	uv run python -m server.devkeys $(KEYS)

lint:
	uv run ruff check .
	uv run ruff format --check server
