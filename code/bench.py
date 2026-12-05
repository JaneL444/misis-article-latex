"""Замер задержек сценариев СЭД на PostgreSQL-совместимых СУБД
(PostgreSQL, CockroachDB, YugabyteDB YSQL). Пишет CSV для oltp_criterion.py.

pip install psycopg[binary]
python bench.py "postgresql://user@host:port/db" --scenario register --n 2000 --out ../data/pg_register.csv
Не проверялся на кластерах в момент написания: запускать на своих развёрнутых СУБД.
"""
import argparse, csv, random, time, uuid
import psycopg

DDL = """
CREATE TABLE IF NOT EXISTS documents(
  id UUID PRIMARY KEY, reg_no TEXT NOT NULL, author TEXT NOT NULL,
  dept INT NOT NULL, status TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL);
CREATE TABLE IF NOT EXISTS doc_history(
  id UUID PRIMARY KEY, doc_id UUID NOT NULL REFERENCES documents(id),
  old_status TEXT, new_status TEXT NOT NULL, changed_at TIMESTAMPTZ NOT NULL);
"""
ALLOWED = {"new": "review", "review": "approved"}


def register(conn):
    d = uuid.uuid4()
    with conn.transaction():
        conn.execute("INSERT INTO documents VALUES (%s,%s,%s,%s,'new',now())",
                     (d, f"REG-{d.hex[:8]}", "user", random.randint(1, 50)))
        conn.execute("INSERT INTO doc_history VALUES (%s,%s,NULL,'new',now())",
                     (uuid.uuid4(), d))
    return d


def change_status(conn, d):
    with conn.transaction():
        row = conn.execute("SELECT status FROM documents WHERE id=%s FOR UPDATE", (d,)).fetchone()
        new = ALLOWED.get(row[0])
        if new is None:
            return False
        conn.execute("UPDATE documents SET status=%s WHERE id=%s", (new, d))
        conn.execute("INSERT INTO doc_history VALUES (%s,%s,%s,%s,now())",
                     (uuid.uuid4(), d, row[0], new))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dsn"); ap.add_argument("--scenario", choices=["register", "status"], required=True)
    ap.add_argument("--n", type=int, default=2000); ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with psycopg.connect(a.dsn, autocommit=True) as conn:
        conn.execute(DDL)
        pool = [register(conn) for _ in range(a.n + a.warmup)] if a.scenario == "status" else []
        lat = []
        for i in range(a.n + a.warmup):
            t0 = time.perf_counter()
            register(conn) if a.scenario == "register" else change_status(conn, pool[i])
            dt = (time.perf_counter() - t0) * 1000
            if i >= a.warmup:
                lat.append(dt)
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["latency_ms"]); w.writerows([[x] for x in lat])


if __name__ == "__main__":
    main()
