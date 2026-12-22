# One image per line of `bases`: its tag, and the official image it extends, by digest.
.DEFAULT_GOAL := build
SHELL := bash
VARIANTS := $(shell cut -d' ' -f1 bases)
VARIANT ?= 17-trixie
BASE = $(shell awk '$$1 == "$(VARIANT)" { print $$2 }' bases)
MAJOR = $(firstword $(subst -, ,$(VARIANT)))
IMAGE = ember-postgres:$(VARIANT)

SENSOR = data/sensor/$(shell cat sensor.version)/$(MAJOR)
SENSOR_URL := https://github.com/cloudproud/ember.postgresql/releases/download
RUNTIME = data/runtime/$(shell cat runtime.version)
RUNTIME_URL := https://github.com/cloudproud/ember.runtime/releases/download
DOWNLOAD := curl --proto '=https' -fsSL --retry 3

.PHONY: build build-all lint test test-all tags update

build: $(SENSOR)
	@test -n "$(BASE)" || { echo "no $(VARIANT) in bases" >&2; exit 1; }
	docker build --platform linux/amd64 -t "$(IMAGE)" --build-arg BASE="$(BASE)" --build-context sensor="$(SENSOR)" .

build-all:
	for variant in $(VARIANTS); do $(MAKE) build VARIANT="$$variant" || exit 1; done

lint:
	bash -n ember-entrypoint.sh
	shellcheck ember-entrypoint.sh

test: build $(RUNTIME)
	IMAGE="$(IMAGE)" BASE="$(BASE)" MAJOR="$(MAJOR)" RUNTIME="$(CURDIR)/$(RUNTIME)" python3 -B tests/test_image.py

test-all:
	for variant in $(VARIANTS); do $(MAKE) test VARIANT="$$variant" || exit 1; done

# The built image's tags. The first names exactly these inputs and never moves; the others follow updates.
tags:
	@set -euo pipefail; \
	  version=$$(docker image inspect "$(IMAGE)" --format '{{join .Config.Env "\n"}}' | sed -n 's/^PG_VERSION=\([0-9.]*\).*/\1/p'); \
	  inputs=$$({ echo "$(BASE)"; cat sensor.version sensor.sha256 Dockerfile ember-entrypoint.sh; } | sha256sum | cut -c1-12); \
	  test -n "$$version"; printf '%s\n' "$$version-$(VARIANT:$(MAJOR)-%=%)-$$inputs" "$$version-$(VARIANT:$(MAJOR)-%=%)" "$(VARIANT)"

# Moves every base to the official image's current digest.
update:
	@set -euo pipefail; for variant in $(VARIANTS); do \
	  digest=$$(docker buildx imagetools inspect "postgres:$$variant" --format '{{.Manifest.Digest}}'); \
	  [[ "$$digest" =~ ^sha256:[0-9a-f]{64}$$ ]]; echo "$$variant postgres:$$variant@$$digest"; \
	done > bases.new; mv bases.new bases

$(SENSOR): sensor.version sensor.sha256
	@set -eu; asset=ember-postgres-$(MAJOR)-linux-amd64.tar.gz; mkdir -p data; tmp=$$(mktemp -d data/.sensor.XXXXXX); \
	  trap 'rm -rf "$$tmp"' EXIT; mkdir "$$tmp/out"; \
	  $(DOWNLOAD) "$(SENSOR_URL)/$$(cat sensor.version)/$$asset" -o "$$tmp/$$asset"; \
	  grep "  $$asset$$" sensor.sha256 > "$$tmp/sums"; (cd "$$tmp" && sha256sum -c sums); \
	  tar -xzf "$$tmp/$$asset" -C "$$tmp/out"; rm -rf "$@"; mkdir -p "$(@D)"; mv "$$tmp/out" "$@"; touch "$@"

# `ember-receiver`, the platform the tests enroll with.
$(RUNTIME): runtime.version runtime.sha256
	@set -eu; asset=ember-conformance-linux-amd64.tar.gz; mkdir -p data; tmp=$$(mktemp -d data/.runtime.XXXXXX); \
	  trap 'rm -rf "$$tmp"' EXIT; mkdir "$$tmp/out"; \
	  $(DOWNLOAD) "$(RUNTIME_URL)/$$(cat runtime.version)/$$asset" -o "$$tmp/$$asset"; \
	  (cd "$$tmp" && sha256sum -c "$(CURDIR)/runtime.sha256"); \
	  tar -xzf "$$tmp/$$asset" -C "$$tmp/out"; rm -rf "$@"; mkdir -p "$(@D)"; mv "$$tmp/out" "$@"; touch "$@"
