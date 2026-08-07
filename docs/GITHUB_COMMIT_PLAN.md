# GitHub Commit Plan

Target branch: `feature/pi-v2-deduction-engine`

1. `chore(beta1): establish clean package and dependency manifests`
2. `feat(db): add canonical namespaced publisher intelligence schema`
3. `feat(migration): preserve alpha tables and add migration ledger`
4. `feat(backfill): migrate legacy evidence and asset metadata idempotently`
5. `test(beta1): add schema contracts and integrity validation`
6. `docs(beta1): add install rollback validation and repository notes`
7. `feat(intelligence): add landing content topic and campaign deduction engines`
8. `test(intelligence): cover topic and campaign deduction semantics`
9. `docs(intelligence): document topic and campaign product semantics`

Before pushing: remove `.env`, `.venv`, caches, reports, media, and database dumps; run `pytest`, `python -m compileall app main.py`, and the clean-venv test.

Deduction-engine review commands:

```bash
python main.py migrate
python main.py backfill
python main.py validate
python -m compileall app main.py
pytest -q
```
