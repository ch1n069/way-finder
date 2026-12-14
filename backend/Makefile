# Same targets as the IntellaWaste gts-backend, run through uv.
RUN = uv run

# lint/black runs first because it shows the diff of what format would change
.PHONY: lint lint/black lint/isort lint/flake8 lint/mypy
lint: lint/black lint/isort lint/flake8 lint/mypy

lint/black:
	@$(RUN) black --diff --check .

lint/isort:
	@$(RUN) isort --diff --check .

lint/flake8:
	@$(RUN) flake8 .

lint/mypy:
	@$(RUN) mypy .

.PHONY: format format/isort format/black
format: format/isort format/black

format/isort:
	@$(RUN) isort .

format/black:
	@$(RUN) black .

.PHONY: unittests
unittests:
	@$(RUN) pytest

.PHONY: test
test: lint unittests

.PHONY: run/devserver
run/devserver:
	@DJANGO_DEBUG=1 $(RUN) python manage.py runserver
