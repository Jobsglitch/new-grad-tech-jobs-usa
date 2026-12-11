.PHONY: update sample test

update:
	@test -n "$$JOBSGLITCH_API_KEY" || (echo "Set JOBSGLITCH_API_KEY first" && exit 2)
	python3 build.py

sample:
	python3 build.py --input local-sample/preview.json --min-rows 5

test:
	python3 -m pytest -q tests
