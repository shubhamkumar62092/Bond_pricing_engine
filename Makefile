PY ?= python3
export PYTHONPATH := src

.PHONY: run test bench docker
run:            ## build + run end-to-end on sample data (<1 min)
	$(PY) -m bondengine demo --input data/sample_bonds.json --output out/results.json
test:
	$(PY) -m pytest -q
bench:
	$(PY) -m bondengine bench --n 5000
docker:
	docker build -t yubi-bond . && docker run --rm yubi-bond
