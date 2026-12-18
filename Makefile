# EuclidClusterViz command menu. All logic lives in setup_venv.sh and launch.sh; these
# targets only call them. Run "make" or "make help" for the list.
#
# Pass extra arguments with ARGS, e.g. make run ARGS="--config my.ini"

.DEFAULT_GOAL := help
.PHONY: help venv setup setup-dev rebuild run run-debug test docs docs-clean clear-cache clean-venv sif install-hooks run-sif connect-pack

PY := .venv/bin/python
DOCS := cluster_visualization/docs
SIF := euclid_cluster_viz.sif
SCRIPTS := cluster_visualization/scripts

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

venv: ## Sync .venv only if uv.lock/pyproject.toml changed
	./setup_venv.sh --if-stale

setup: ## Create or update .venv (installs uv if needed)
	./setup_venv.sh

setup-dev: ## Same, plus dev tools (pytest, black, mypy, ...)
	./setup_venv.sh --dev

rebuild: ## Delete .venv and rebuild it from scratch (keeps installed extras)
	./setup_venv.sh --recreate

run: ## Launch the app (re-syncs .venv first if outdated)
	./launch.sh $(ARGS)

run-debug: ## Launch the app in Dash debug mode
	./launch.sh --debug $(ARGS)

test: ## Run the test suite (adds the dev extra once)
	./setup_venv.sh --if-stale --dev
	$(PY) -m pytest -q cluster_visualization/tests $(ARGS)

docs: ## Build the Sphinx HTML docs into cluster_visualization/docs/_build/html
	./setup_venv.sh --if-stale --docs
	$(PY) -m sphinx -M html $(DOCS) $(DOCS)/_build $(ARGS)

docs-clean: ## Delete the built docs
	rm -rf $(DOCS)/_build

clear-cache: ## Delete the on-disk caches (~/.cache/clusterviz*)
	./launch.sh --clear-cache

clean-venv: ## Delete .venv
	rm -rf .venv

sif: ## Build the Apptainer image clusterviz.sif from Singularity.def (needs apptainer; ARGS=--force to overwrite)
	apptainer build --fakeroot $(ARGS) $(SIF) Singularity.def

install-hooks: ## Install the post-commit hook that rebuilds the SIF on main/develop
	chmod +x scripts/git-hooks/post-commit
	git config core.hooksPath scripts/git-hooks

run-sif: ## Launch the app from the Apptainer image via launch_sif.sh (binds what exists)
	CLUSTERVIZ_SIF=$(CURDIR)/$(SIF) ./cluster_visualization/scripts/launch_sif.sh $(ARGS)

connect-pack: ## Pack the clickable connect script for users into dist/EuclidClusterViz.tar.gz
	rm -rf dist/EuclidClusterViz
	mkdir -p dist/EuclidClusterViz
	cp $(SCRIPTS)/clusterviz_connect.sh dist/EuclidClusterViz/EuclidClusterViz.command
	cp $(SCRIPTS)/clusterviz_connect.sh dist/EuclidClusterViz/clusterviz_connect.sh
	cp $(SCRIPTS)/clusterviz_connect_README.txt dist/EuclidClusterViz/README.txt
	chmod 755 dist/EuclidClusterViz/EuclidClusterViz.command dist/EuclidClusterViz/clusterviz_connect.sh
	tar -czf dist/EuclidClusterViz.tar.gz --owner=0 --group=0 --numeric-owner -C dist/EuclidClusterViz EuclidClusterViz.command clusterviz_connect.sh README.txt
	rm -rf dist/EuclidClusterViz
