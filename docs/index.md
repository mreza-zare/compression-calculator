# Documentation Index

Audience: users, contributors, and coding agents. All documents listed below are **current**; keep this index complete whenever docs are added, renamed, or removed.

| Document | Covers | Audience / When to read | Status |
| --- | --- | --- | --- |
| [README](../README.md) | Overview, CLI quick start, open-source reuse note, tests, and Persian summary | Users and operators | Current |
| [product.md](product.md) | Purpose, scope, supported profiles, calibration rules, privacy guarantees, and limitations | Users and contributors evaluating behavior | Current |
| [architecture.md](architecture.md) | Module layout, estimation equations, shrinkage calibration, anonymized JSONL storage, and verification | Contributors and coding agents before changing code | Current |
| [MIT License](../LICENSE) | Reuse and distribution terms | Anyone copying or distributing this repository | Current |

Notes:
- **No `docs/database.md`:** state is stored in local gitignored JSON/JSONL files (`observations.jsonl`, `model_params.json`), not a database.
- **Runtime/private data:** `data/`, `*.local.json`, `observations*.jsonl`, `model_params*.json`, and `*.csv` are excluded via `.gitignore`.
