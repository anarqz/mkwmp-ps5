# MKW PS5 (direction as of 2026-11-16: the roadmap, docs/ROADMAP.md). The old in-house runtime's Makefile is in legacy/Makefile.
PYTHON ?= python3

.PHONY: guard test

guard:
	$(PYTHON) tools/repo_guard.py

# The port/ (mkw-recomp) tests run inside the Linux container: see docs/ROADMAP.md, phase 0.
test: guard
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py' -v
