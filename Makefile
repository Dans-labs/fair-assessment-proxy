.DEFAULT_GOAL := help

ENV_FILE ?= .env

# Load environment variables if the file exists
-include $(ENV_FILE)

# Export variables to subprocesses
export

export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),:$(PYTHONPATH))

PORT       ?= 8080
HOST_PORT  ?= 8080
DB      ?= $(or $(POSTGRES_DB),fairdb)
DB_USER ?= $(or $(POSTGRES_USER),fairma)

BACKUP_DIR ?= backups

ORG_NAME   := dans-labs
IMAGE_NAME := $(ORG_NAME)/fair-assessment-proxy
REGISTRY   := ghcr.io
IMAGE      := $(REGISTRY)/$(IMAGE_NAME)

VERSION    = $(shell awk -F '"' '/^version[[:space:]]*=/ {print $$2; exit}' pyproject.toml)
PLATFORMS  ?= linux/amd64,linux/arm64
DEV_PLATFORM ?= linux/amd64

COMPOSE := docker compose


.PHONY: help print-version \
        up down restart build rebuild fresh logs postgres-shell \
        bump git-tag git-push-tag \
        docker-login docker-check-login docker-build \
        docker-build-dev docker-push docker-release docker-run \
        release check-clean check-version

# ----------------------------------------
# General
# ----------------------------------------

help: ## Show available commands
	@echo "FAIR Assessment Proxy"
	@echo ""
	@echo "Usage: make <command>"
	@echo ""
	@awk 'BEGIN {FS = ":.*## "}; \
		/^[a-zA-Z0-9_-]+:.*## / { \
			printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2 \
		}' $(MAKEFILE_LIST)

print-version: check-version ## Print the current project version
	@echo "Version: $(VERSION)"

# ----------------------------------------
# Docker Compose
# ----------------------------------------

up: ## Start all services in the background
	$(COMPOSE) up -d

down: ## Stop and remove all services
	$(COMPOSE) down

restart: ## Restart all services
	$(COMPOSE) restart

build: ## Build Docker Compose images
	$(COMPOSE) build

rebuild: ## Update assessor versions, rebuild images and recreate containers
	./update_env_file_with_assessor_versions.py
	$(COMPOSE) build --no-cache
	$(COMPOSE) up -d --force-recreate

fresh: ## Destroy volumes and rebuild the entire environment
	@echo "WARNING: This will destroy all Docker Compose volumes and their data."
	@printf "Type DELETE to confirm: "; \
	read -r confirm; \
	if [ "$$confirm" != "DELETE" ]; then \
		echo "Operation cancelled."; \
		exit 1; \
	fi
	./update_env_file_with_assessor_versions.py
	$(COMPOSE) down -v --remove-orphans
	$(COMPOSE) build --no-cache
	$(COMPOSE) up -d --force-recreate

logs: ## Follow logs from all services
	$(COMPOSE) logs -f

postgres-shell: ## Open an interactive PostgreSQL shell
	$(COMPOSE) exec postgres \
		psql -U "$(DB_USER)" -d "$(DB)"

# ----------------------------------------
# Version management and Git
# ----------------------------------------

bump: check-clean ## Bump the patch version, commit and push changes
	git pull --ff-only
	uv version --bump patch
	uv lock
	git add pyproject.toml uv.lock
	@V=$$(awk -F '"' '/^version[[:space:]]*=/ {print $$2; exit}' pyproject.toml); \
	git commit -m "Bump version to v$$V"
	git push

git-tag: check-clean check-version ## Create an annotated Git release tag
	@echo "Tagging version v$(VERSION)"
	git tag -a "v$(VERSION)" -m "Release v$(VERSION)"

git-push-tag: check-version ## Push the current version tag to GitHub
	git push origin "refs/tags/v$(VERSION)"

# ----------------------------------------
# Docker registry authentication
# ----------------------------------------

docker-login: ## Authenticate with GitHub Container Registry
	@if [ -z "$$GITHUB_TOKEN" ]; then \
		echo "ERROR: GITHUB_TOKEN not set"; \
		exit 1; \
	fi
	@if [ -z "$$GITHUB_USER" ]; then \
		echo "ERROR: GITHUB_USER not set"; \
		exit 1; \
	fi
	@docker info >/dev/null 2>&1 || { \
		echo "ERROR: Docker daemon not accessible"; \
		exit 1; \
	}
	@echo "Logging in to $(REGISTRY) as $$GITHUB_USER"
	@printf '%s' "$$GITHUB_TOKEN" | \
		docker login "$(REGISTRY)" \
			-u "$$GITHUB_USER" \
			--password-stdin

docker-check-login: docker-login ## Verify GHCR credentials by authenticating
	@echo "Successfully authenticated with $(REGISTRY)"

# ----------------------------------------
# Docker images
# ----------------------------------------

docker-build: check-version ## Build and publish multi-platform Docker images
	@echo "Building $(IMAGE):$(VERSION)"
	uv lock --check
	docker buildx build \
		--platform "$(PLATFORMS)" \
		-t "$(IMAGE):$(VERSION)" \
		-t "$(IMAGE):latest" \
		--push \
		.

docker-build-dev: check-version ## Build a local development Docker image
	@echo "Building $(IMAGE):$(VERSION)-dev"
	docker build \
		--platform "$(DEV_PLATFORM)" \
		-t "$(IMAGE):$(VERSION)-dev" \
		.

docker-push: docker-build ## Build and push versioned and latest Docker images
	@echo "Published $(IMAGE):$(VERSION)"
	@echo "Published $(IMAGE):latest"

docker-release: docker-push ## Publish a Docker release
	@echo "Released $(IMAGE):$(VERSION)"

docker-run: ## Run the latest published Docker image locally
	docker run \
		-e PORT=$(PORT) \
		-p $(HOST_PORT):$(PORT) \
		-v "$(CURDIR)/config:/app/config" \
		"$(IMAGE):latest"

# ----------------------------------------
# Backups
# ----------------------------------------

backup-db: ## Create a timestamped PostgreSQL database backup
	@set -eu; \
	umask 077; \
	mkdir -p "$(BACKUP_DIR)"; \
	FILE="$(BACKUP_DIR)/$(DB)_$$(date -u +%Y%m%dT%H%M%SZ).dump"; \
	TMP=$$(mktemp "$$FILE.tmp.XXXXXX"); \
	trap 'rm -f "$$TMP"' EXIT; \
	echo "Backing up database $(DB)..."; \
	$(COMPOSE) exec -T postgres \
		pg_dump -U "$(DB_USER)" -d "$(DB)" --format=custom > "$$TMP"; \
	mv "$$TMP" "$$FILE"; \
	echo "Backup saved: $$FILE"

# ----------------------------------------
# Release management
# ----------------------------------------

release: check-clean check-version ## Publish Docker images and create a GitHub release tag
	@git show-ref --verify --quiet "refs/tags/v$(VERSION)" && { \
		echo "ERROR: Tag v$(VERSION) already exists"; \
		exit 1; \
	} || test $$? -eq 1
	$(MAKE) --no-print-directory print-version
	$(MAKE) --no-print-directory docker-check-login
	$(MAKE) --no-print-directory docker-release
	$(MAKE) --no-print-directory git-tag
	$(MAKE) --no-print-directory git-push-tag
	@echo "Successfully released version $(VERSION)"

# ----------------------------------------
# Internal validation
# ----------------------------------------

check-clean:
	@if [ -n "$$(git status --porcelain)" ]; then \
		echo "ERROR: Working tree is not clean"; \
		git status --short; \
		exit 1; \
	fi

check-version:
	@if [ -z "$(VERSION)" ]; then \
		echo "ERROR: Could not determine version from pyproject.toml"; \
		exit 1; \
	fi
