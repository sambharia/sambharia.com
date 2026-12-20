# Agent guide

This repository is the personal site and digital garden of Siddharth Sambharia, including the public `/life` dashboard and its local sync tooling.

## Agent skills

### Issue tracker

Issues, specs, and tickets live in GitHub Issues for `sambharia/sambharia.com`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical roles use their default GitHub label strings. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context domain docs: `GLOSSARY.md` at the repo root plus ADRs in `docs/adr/`. See `docs/agents/domain.md`.

## Working conventions

- Do not commit secrets, cookies, tokens, service-account keys, raw Health samples, or exact location data. Local credentials live in `~/.config/life-sync/` (mode `600`).
- Ship code, docs, design, and content changes through pull requests. Automated `life-sync` data updates may commit only generated dashboard data/assets when `auto_push` is enabled.
- Run the no-network sync test suite after changes: `python3 -m unittest discover -s scripts/life-sync -p 'test_*.py'`.
- Use `GLOSSARY.md` vocabulary in issues, specs, and code. Surface conflicts with existing ADRs instead of silently overriding them.
