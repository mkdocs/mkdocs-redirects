clean:  ## Clean intermediate build files
	find . -name '__pycache__' | xargs rm -rf
	find . -name '*.pyc' | xargs rm -rf
	rm -rf dist/
.PHONY: clean

build: clean  ## Build the package (source distribution + wheel)
	hatch build
.PHONY: build

dev: clean  ## Setup development environment
	hatch env create
.PHONY: dev

test:  ## Run tests
	hatch run test:test
.PHONY: test

release: build  ## Release to PyPi
	hatch publish
.PHONY: release
