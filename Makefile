.PHONY: dev play check fix test

dev:            ## run the console in a window
	uv run pigames

play:           ## jump straight into one game: make play GAME=snake
	uv run pigames --game $(GAME)

check:          ## everything CI runs
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy src tests
	uv run pytest -q

fix:            ## auto-format and auto-fix lint
	uv run ruff format .
	uv run ruff check --fix .

test:
	uv run pytest -q
