#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
base="$PWD"
pids=()
PGB="$base/vendor/pgserver/pginstall/bin"
export PATH="$PGB:$PATH"
export PYTHONPATH="$base/vendor${PYTHONPATH:+:$PYTHONPATH}"
export PG_DSN="${PG_DSN:-postgresql://$(id -un)@127.0.0.1:55432/postgres?sslmode=disable}"
export CR_DSN="${CR_DSN:-postgresql://root@127.0.0.1:26257/defaultdb?sslmode=disable}"
export COCKROACH_SKIP_ENABLING_DIAGNOSTIC_REPORTING=true
export COCKROACH_SKIP_UPDATE_CHECK=true
cleanup() { for p in "${pids[@]}"; do kill "$p" 2>/dev/null || true; done; wait || true; }
trap cleanup EXIT
mkdir -p local
if [[ ! -f local/pg/PG_VERSION ]]; then initdb -D "$base/local/pg" --auth=trust --encoding=UTF8 --no-locale > local/pg_init.log; fi
postgres -D "$base/local/pg" -h 127.0.0.1 -p 55432 -c unix_socket_directories='' > local/pg.log 2>&1 &
pids+=("$!")
for i in 1 2 3; do
 bin/cockroach start --insecure --listen-addr=127.0.0.1:$((26256+i)) --http-addr=127.0.0.1:$((8180+i)) --join=127.0.0.1:26257,127.0.0.1:26258,127.0.0.1:26259 --store="$base/local/cr$i" --cache=128MiB --max-sql-memory=128MiB > "local/cr$i.log" 2>&1 &
 pids+=("$!")
done
timeout 60 bin/cockroach init --insecure --host=127.0.0.1:26257 || true
python - <<'PY'
import os,time,psycopg
for d in [os.environ['PG_DSN'],os.environ['CR_DSN']]:
 for i in range(60):
  try:
   with psycopg.connect(d,connect_timeout=2,autocommit=True) as c:
    print(c.execute('select version()').fetchone(),flush=True)
   break
  except psycopg.Error:
   time.sleep(1)
 else: raise RuntimeError('server not ready')
PY
bin/cockroach node status --insecure --host=127.0.0.1:26257
sleep 10
python research/bench.py --pilot
python research/bench.py
