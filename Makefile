.PHONY: install data run validate test lint docs onboard-demo review-export clean all

install:        ## install the package and dev tools
	pip install -e ".[dev,ai]"

data:           ## regenerate the synthetic demo dataset
	bds generate

validate:       ## check config and source files without running
	bds validate

run:            ## run the full pipeline (exit 2 if a quality gate fails)
	bds run

test:           ## run the test suite
	pytest

lint:
	ruff check src tests

docs:           ## regenerate docs/generated/data_catalog.md from config
	bds docs

onboard-demo:   ## draft a contract for the unfamiliar incoming file
	bds onboard data/incoming/station_export_einbeck_2026.csv --name station_einbeck --crop sugar_beet

review-export:  ## write the steward decision sheet
	bds review export

clean:
	rm -rf output/* config/sources/_drafts .pytest_cache

all: data validate run test lint docs
