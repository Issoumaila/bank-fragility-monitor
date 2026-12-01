# Decisions

## 1. Source code in `src/`
- **Decision:** the package `bfm` lives in `src/bfm/`, not at the repository root.
- **Why:** with this layout, Python can only import `bfm` once the project is installed
  (`pip install -e .`). The smoke test in CI therefore checks that the packaging works,
  not just that a folder happens to sit in the current directory.
- **Alternative rejected:** a flat layout (`bfm/` at the root). Simpler, but tests can pass
  locally even when `pyproject.toml` is broken.

## 2. Data kept out of Git
- **Decision:** everything under `data/` is ignored by Git; only the empty folder
  `data/raw/` is kept, through a `.gitkeep` file.
- **Why:** Call Reports bulk files weigh several GB over 25 years, GitHub rejects files above
  100 MB, and the data is public and can be downloaded again from the FFIEC. Git versions
  code, not data: the README documents how to rebuild `data/` from the source.
- **Alternative rejected:** committing the files, or Git LFS. Both bloat the repository and
  add nothing, since the source is public. Later, the raw zone moves to S3.