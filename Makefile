.PHONY: dev play shot check fix test assets

dev:            ## run the console in a window
	uv run pigames

play:           ## jump straight into one game: make play GAME=snake
	uv run pigames --game $(GAME)

shot:           ## headless PNG of a game after N frames: make shot GAME=snake [FRAMES=30]
	SDL_VIDEODRIVER=dummy uv run pigames --game $(GAME) --screenshot screenshots/$(GAME).png --frames $(or $(FRAMES),30)
	@echo screenshots/$(GAME).png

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

assets:         ## rebuild resized game assets from their originals (see engine/assets.py)
	uv run python -m pigames.build_assets
