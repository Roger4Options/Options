---
description: Mandatory CI verification, safe file editing, IBKR privacy/read-only safety, code/UX invariants, and documentation sync for Options Lab.
---

# Options Lab Workspace Rules

## 1. Mandatory Full CI Mirror on Every Code Change
Before concluding any turn that modifies code, config, or tests, run the **full** local mirror of `.github/workflows/ci.yml` and confirm every step passes with exit code `0`:

1. **TOML & Python syntax:**
   - `python -c "import tomllib, pathlib; tomllib.loads(pathlib.Path('pyproject.toml').read_text(encoding='utf-8'))"`
   - `python -m compileall -q src tests run.py`
2. **Frontend JS syntax & unit tests:**
   - `node --check src/options_lab/app/static/app.js` and every `src/options_lab/app/static/js/*.js`
   - `node --test tests/js/*.test.mjs`
3. **Lint & Typecheck (exact CI targets):**
   - `ruff check src tests run.py` (0 errors)
   - `mypy src` (0 errors)
4. **Both Test Runners & Coverage Floor (>= 80%):**
   - `python run.py test` (zero-dependency stdlib `unittest` suite)
   - `coverage run --source=src/options_lab -m pytest -q` followed by `coverage report --fail-under=80` (delete `.coverage` afterward if created)
5. **Final Disk Check:** Run `git status --short` and `git diff --stat` after all checks to confirm the exact on-disk diff is clean and intended.

Do not skip steps or substitute a partial check (e.g., `mypy src/options_lab` instead of `mypy src`, or skipping `run.py` / `coverage`).

## 2. Safe File Editing (OneDrive & Open Editor Guard)
- Always apply edits to tracked files using structured editor tools (`edit_file` / `write_file`), never via shell auto-fixers (`ruff check --fix`, inline Python rewrites, or shell redirects), so open IDE buffers and OneDrive sync cannot overwrite or revert changes.
- Re-run `ruff check src tests run.py` as a read-only check **after** the final edit.

## 3. IBKR Security, Read-Only Safety & `.gitignore` Discipline
- **Read-only broker invariant:** Never introduce `transmit=True` or live order submission anywhere in `src/options_lab`.
- **Zero secrets or personal IBKR data in tracked files:** Never commit or log raw IBKR account IDs (always mask, e.g. `U***411`), Flex tokens, `.env`, `data/positions.json`, `data/signals.db`, `data/ibkr_*`, `config/alerts.json`, `config/social.json`, or local launcher scripts (`scripts/start_options_lab*.ps1`). Verify `.gitignore` covers any new IBKR-related local artifact before creating it.
- Never auto-commit or auto-push unless explicitly requested.

## 4. Code Quality, Comments & UX Invariants
- **Comments & test names:** Explain *why* (domain math, broker quirk, or invariant). Never leave meaningless internal task/phase tags (`2A`, `2B`, `Phase A`, etc.) in comments, docstrings, or test names.
- **Quality ratchets:** Respect `tests/test_quality_ratchet.py` (`max_module_lines < 960`, `fn_over_200 == 0`, `max_branches <= 40`, `dict_str_any <= 200`, `broad_except <= 6`, frontend JS `< 850` lines). Refactor cleanly instead of squeezing workarounds under limits.
- **UX & metrics:** Keep the desktop-first, warm low-glare palette (avoid bright glowing red/green; no mobile/tablet redesigns needed). Never fabricate closed-trade risk (`risk == |pnl|`) or fake return percentages when broker cost/BPR is unknown.

## 5. Documentation & Assumption Sync
- **Update docs in the same turn as code/config changes:** Whenever you change strategy defaults, risk/hysteresis rules, `config/profiles.json`, watchlists, CLI commands/flags, broker/Web UI features, architecture/module layout, or test counts, update the corresponding sections of `README.md`, `docs/guides/*.md`, `docs/<strategy>/*.md`, and affected module docstrings before finishing.
- **Keep live assumptions separate from historical backtest records:** Current specs (`quantitative_spec.md`, `strategy_report.md`, `docs/guides/*`, `glossary.md`) must always match the live code defaults. When historical backtest tables were captured under earlier parameters, explicitly annotate the baseline parameters and record updated-default metrics rather than leaving contradictory numbers.
- **Verify every documented reference:** Confirm every CLI command, flag, function/field name, profile name, and relative markdown link exists in `src/options_lab/` and `config/` before concluding.
