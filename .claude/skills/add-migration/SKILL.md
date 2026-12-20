---
name: add-migration
description: Change the Postgres schema of the oncall-lab orders service with an Alembic migration (new table, column, index, constraint or seed data). Use this whenever models.py changes, a query needs an index, data must be backfilled, or someone mentions schema, migration, alembic, table or column in this repo.
---

# Add a database migration (orders only)

Only `orders` owns the database. Migrations live inside the package so they ship in the image:

```text
shop/orders/src/orders/migrate.py              # python -m orders.migrate
shop/orders/src/orders/migrations/env.py       # async engine, reads the URL from config attributes
shop/orders/src/orders/migrations/versions/    # 0001_initial.py, 0002_..., ...
```

There is no `alembic.ini`. `migrate.upgrade(database_url)` builds the configuration in code.

## Steps

1. **Write the failing test first,** usually in `shop/orders/tests/test_repository.py`. The test session runs `upgrade()` on a fresh Postgres 17 testcontainer, so a test that uses the new column fails until the migration exists.
2. **Change `models.py`** to match.
3. **Add `versions/000N_<what>.py` by hand.** Number it after the last one, with `revision = "000N"` and `down_revision = "000(N-1)"`. Use `op.add_column`, `op.create_index` and so on, and write a real `downgrade()`.
4. **Run:** `make test-orders`, then `make test`.
5. **Deploy:** `make deploy MSG="orders: <what changed in the schema>"`. The `orders-migrate` Job runs the migration before the rollouts.

## Keep in mind

- **Deploy order:** new orders pods can start while the Job runs. A migration must work with the old code and with the new code. Add a column as nullable first, then fill it, then tighten it in a later release.
- **`ix_orders_customer_created` must stay.** Failure 2 drops it on purpose at runtime. Do not rename or remove it in a migration.
- **Large tables:** failure 2 needs an orders table with hundreds of thousands of rows. Seed large data in a migration or a script, never row by row through the API.
- **Never edit a migration** that has been deployed. Add a new one.
