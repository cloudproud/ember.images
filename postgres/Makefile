# One image per line of `bases`: its tag, and the official image it extends, by digest.
.DEFAULT_GOAL := build
VARIANTS := $(shell cut -d' ' -f1 bases)
VARIANT ?= 17-trixie
BASE = $(shell awk '$$1 == "$(VARIANT)" { print $$2 }' bases)
MAJOR = $(firstword $(subst -, ,$(VARIANT)))
IMAGE = ember-postgres:$(VARIANT)

SENSOR = data/sensor/$(shell cat sensor.version)/$(MAJOR)
RUNTIME = data/runtime/$(shell cat runtime.version)
RUNTIME_URL := https://github.com/cloudproud/ember.runtime/releases/download

.PHONY: build build-all lint test test-all

build: $(SENSOR)
	@test -n "$(BASE)" || { echo "no $(VARIANT) in bases" >&2; exit 1; }
	docker build --platform linux/amd64 -t "$(IMAGE)" --build-arg BASE="$(BASE)" --build-context sensor="$(SENSOR)" .

build-all:
	for variant in $(VARIANTS); do $(MAKE) build VARIANT="$$variant" || exit 1; done

lint:
	bash -n ember-entrypoint.sh
	shellcheck ember-entrypoint.sh

test: build $(RUNTIME)
	IMAGE="$(IMAGE)" BASE="$(BASE)" RUNTIME="$(CURDIR)/$(RUNTIME)" python3 -B tests/test_image.py

test-all:
	for variant in $(VARIANTS); do $(MAKE) test VARIANT="$$variant" || exit 1; done

# The sensor's repository is private: gh needs access to it (GH_TOKEN in CI).
$(SENSOR): sensor.version sensor.sha256
	@set -eu; asset=ember-postgres-$(MAJOR)-linux-amd64.tar.gz; mkdir -p data; tmp=$$(mktemp -d data/.sensor.XXXXXX); \
	  trap 'rm -rf "$$tmp"' EXIT; mkdir "$$tmp/out"; \
	  gh release download "$$(cat sensor.version)" --repo cloudproud/ember.postgresql --pattern "$$asset" --dir "$$tmp"; \
	  grep "  $$asset$$" sensor.sha256 > "$$tmp/sums"; (cd "$$tmp" && sha256sum -c sums); \
	  tar -xzf "$$tmp/$$asset" -C "$$tmp/out"; rm -rf "$@"; mkdir -p "$(@D)"; mv "$$tmp/out" "$@"; touch "$@"

# `ember-receiver`, the platform the tests enroll with.
$(RUNTIME): runtime.version runtime.sha256
	@set -eu; asset=ember-conformance-linux-amd64.tar.gz; mkdir -p data; tmp=$$(mktemp -d data/.runtime.XXXXXX); \
	  trap 'rm -rf "$$tmp"' EXIT; mkdir "$$tmp/out"; \
	  curl --proto '=https' -fsSL --retry 3 "$(RUNTIME_URL)/$$(cat runtime.version)/$$asset" -o "$$tmp/$$asset"; \
	  (cd "$$tmp" && sha256sum -c "$(CURDIR)/runtime.sha256"); \
	  tar -xzf "$$tmp/$$asset" -C "$$tmp/out"; rm -rf "$@"; mkdir -p "$(@D)"; mv "$$tmp/out" "$@"; touch "$@"
