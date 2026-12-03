.PHONY: install dev test run web cli check-bank docker

install:
	pip install -r requirements.txt

dev:
	pip install -r requirements-dev.txt
	pip install -e .

test:
	python -m pytest

run: web

web:
	python run.py

cli:
	python -m punjab_test_studio --cli

check-bank:
	python scripts/check_bank.py

docker:
	docker compose up --build
