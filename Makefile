.PHONY: check lint test compose

PYTHON ?= python3
COMPOSE = docker-compose --env-file /dev/null -f compose.yaml

check: lint compose test

lint:
	ruff check --no-cache --target-version py311 --select E9,F *.py admin smoke/yt-dlp
	@for file in admin/static/*.js; do node --input-type=module --check < "$$file" || { echo "$$file" >&2; exit 1; }; done
	git diff --check HEAD

compose:
	$(COMPOSE) config --quiet
	$(COMPOSE) -f compose.vaapi.yaml config --quiet
	$(COMPOSE) -f smoke/compose.yaml config --quiet

unexport YOUTV_TEST_FEED YOUTV_BROADCASTER YOUTV_TEST_DATA
test:
	$(PYTHON) -B -m unittest -v
