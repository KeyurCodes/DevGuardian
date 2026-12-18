# Database connection pool exhaustion

## Symptoms
- `HikariPool` / `psycopg2.pool.PoolError` / "connection pool exhausted" errors
- Requests time out waiting for a database connection
- p99 latency spikes on endpoints that touch the database

## Likely causes
- Slow queries holding connections (missing index, lock contention)
- Connection leak: code path that does not return connections to the pool
- Pool size too small for current traffic, or Postgres `max_connections` reached

## Remediation
1. Check active connections: `SELECT count(*), state FROM pg_stat_activity GROUP BY state;`
2. Find long-running queries in `pg_stat_activity` and cancel them with `pg_cancel_backend(pid)`.
3. If traffic grew, raise the connection pool size, keeping the total across replicas under `max_connections`.
4. Restart the affected pods to release leaked connections, then look for the leak in recent deploys.
