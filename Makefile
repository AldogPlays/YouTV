.PHONY: check lint lint-code test compose install-hooks

PYTHON ?= python3
COMPOSE = docker-compose --env-file /dev/null -f compose.yaml

# A focused run must never narrow the full check, including the pre-push hook.
ifneq ($(MAKECMDGOALS),test-ui)
override UI_TESTS :=
endif

check: lint compose test test-ui

lint: lint-code
	git diff --check HEAD

lint-code:
	ruff check --no-cache --target-version py311 --select E9,F src tests smoke/yt-dlp smoke/*.py
	@for file in src/admin/static/*.js; do node --input-type=module --check < "$$file" || { echo "$$file" >&2; exit 1; }; done

compose:
	$(COMPOSE) config --quiet
	$(COMPOSE) -f compose.vaapi.yaml config --quiet
	$(COMPOSE) -f smoke/compose.yaml config --quiet
	docker-compose --env-file /dev/null -f deploy/truenas.yaml config --quiet

unexport YOUTV_TEST_FEED YOUTV_BROADCASTER YOUTV_TEST_DATA YOUTV_SCREENSHOTS
test:
	PYTHONPATH=src $(PYTHON) -B -m unittest discover -v -s tests -t .

.PHONY: test-ui screenshots
test-ui:
	set -f; bash smoke/browser.sh $${UI_TESTS:-}

screenshots:
	YOUTV_SCREENSHOTS=.runtime/screenshots bash smoke/browser.sh

install-hooks:
	@path=$$(git config --get core.hooksPath || true); \
	if [ -n "$$path" ] && [ "$$path" != .githooks ]; then \
		echo "Existing hooks path: $$path. Integrate .githooks manually." >&2; exit 1; \
	fi; \
	if [ -z "$$path" ]; then \
		for hook in "$$(git rev-parse --git-path hooks)"/*; do \
			case "$$hook" in *.sample) continue;; esac; \
			if [ -f "$$hook" ] && [ -x "$$hook" ]; then \
				echo "Existing hook: $$hook. Integrate .githooks manually." >&2; exit 1; \
			fi; \
		done; \
	fi
	git config --local core.hooksPath .githooks
