"""Transactional document workload. All measured attempts, including failures, are retained."""
import argparse, csv, json, time, random, math, os, platform
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import psycopg
from psycopg import IsolationLevel

BASE=Path(__file__).resolve().parent
P=json.loads((BASE/'protocol.json').read_text())
DSNS={
    'PostgreSQL':os.environ.get('PG_DSN','postgresql://agent@127.0.0.1:55432/postgres?sslmode=disable'),
    'CockroachDB':os.environ.get('CR_DSN','postgresql://root@127.0.0.1:26257/defaultdb?sslmode=disable')
}
FIELDS=['db','scenario','clients','run','worker','doc_id','start_ns','latency_ns','success','retries','sqlstate']
def connect(db):
    c=psycopg.connect(DSNS[db],connect_timeout=15,autocommit=True,prepare_threshold=None)
    c.isolation_level=IsolationLevel.SERIALIZABLE
    return c
def setup(db,scenario,total):
    with connect(db) as c:
        c.execute('DROP TABLE IF EXISTS sed_history')
        c.execute('DROP TABLE IF EXISTS sed_docs')
        c.execute('CREATE TABLE sed_docs(id BIGINT PRIMARY KEY, title VARCHAR(128) NOT NULL, status INT NOT NULL)')
        c.execute('CREATE TABLE sed_history(doc_id BIGINT NOT NULL REFERENCES sed_docs(id), status INT NOT NULL, PRIMARY KEY(doc_id,status))')
        if scenario=='change_status':
            c.execute("INSERT INTO sed_docs SELECT i, 'Document-' || CAST(i AS VARCHAR), 0 FROM generate_series(1,%s) AS s(i)",(total,))
            c.execute('INSERT INTO sed_history SELECT id,0 FROM sed_docs')
def transaction(c,scenario,i):
    retries=0
    start=time.perf_counter_ns()
    while True:
        try:
            with c.transaction():
                if scenario=='register':
                    c.execute('INSERT INTO sed_docs VALUES (%s,%s,0)',(i,f'Document-{i}'))
                    c.execute('INSERT INTO sed_history VALUES (%s,0)',(i,))
                else:
                    cur=c.execute('UPDATE sed_docs SET status=1 WHERE id=%s AND status=0',(i,))
                    if cur.rowcount!=1:
                        raise ValueError(f'Unexpected updated row count {cur.rowcount}')
                    c.execute('INSERT INTO sed_history VALUES (%s,1)',(i,))
            return start,time.perf_counter_ns()-start,1,retries,''
        except psycopg.Error as e:
            if e.sqlstate=='40001' and retries<P['retry_limit']:
                retries+=1
                continue
            return start,time.perf_counter_ns()-start,0,retries,e.sqlstate or type(e).__name__
def trial(db,scenario,clients,r,n):
    warm=P['warmup_per_run']
    setup(db,scenario,n+warm)
    barrier=Barrier(clients)
    def worker(w):
        allrows=[]
        with connect(db) as c:
            for i in range(w+1,warm+1,clients):
                st,dt,ok,rr,err=transaction(c,scenario,i)
                allrows.append((i,ok))
            barrier.wait(timeout=120)
            rows=[]
            for i in range(warm+w+1,warm+n+1,clients):
                st,dt,ok,rr,err=transaction(c,scenario,i)
                rows.append(dict(zip(FIELDS,(db,scenario,clients,r,w,i,st,dt,ok,rr,err))))
                allrows.append((i,ok))
            return rows,allrows
    with ThreadPoolExecutor(clients) as pool:
        results=list(pool.map(worker,range(clients)))
    rows=[row for rs,_ in results for row in rs]
    outcomes={i:ok for _,rs in results for i,ok in rs}
    assert sorted(outcomes)==list(range(1,n+warm+1))
    with connect(db) as c:
        docs=c.execute('SELECT id,status FROM sed_docs ORDER BY id').fetchall()
        history=c.execute('SELECT doc_id,status FROM sed_history ORDER BY doc_id,status').fetchall()
    if scenario=='register':
        expect_docs=[(i,0) for i in sorted(outcomes) if outcomes[i]]
        expect_hist=expect_docs
    else:
        expect_docs=[(i,outcomes[i]) for i in sorted(outcomes)]
        expect_hist=[(i,s) for i in sorted(outcomes) for s in range(outcomes[i]+1)]
    integrity=docs==expect_docs and history==expect_hist
    return rows,integrity
def main():
    a=argparse.ArgumentParser()
    a.add_argument('--pilot',action='store_true')
    a.add_argument('--resume',action='store_true')
    a.add_argument('--db',choices=DSNS,action='append')
    args=a.parse_args()
    dbs=args.db or list(DSNS)
    n=256 if args.pilot else P['operations_per_run']
    clients=[1,4,8]
    reps=1 if args.pilot else P['repetitions']
    suffix='pilot' if args.pilot else 'main'
    out=BASE/'data'/suffix
    out.mkdir(parents=True,exist_ok=args.resume)
    metadata={'platform':platform.platform(),'cpu':platform.processor(),'logical_cpus':os.cpu_count(),'python':platform.python_version(),'psycopg':psycopg.__version__,'protocol':P,'n':n,'versions':{}}
    for db in dbs:
        with connect(db) as c:
            metadata['versions'][db]=c.execute('SELECT version()').fetchone()[0]
            if db=='PostgreSQL':
                metadata['pg_settings']={k:c.execute('SHOW '+k).fetchone()[0] for k in ('fsync','synchronous_commit','full_page_writes')}
            else:
                metadata['cr_nodes']=c.execute('SELECT node_id,address FROM crdb_internal.gossip_nodes ORDER BY node_id').fetchall()
    if args.resume:
        initial=json.loads((out/'metadata.json').read_text())
        for key in ('platform','logical_cpus','python','psycopg','versions','protocol','n','pg_settings'):
            if initial.get(key)!=metadata.get(key): raise RuntimeError(f'Changed benchmark configuration: {key}')
        assert len(metadata['cr_nodes'])==len(initial['cr_nodes'])==3
    else:
        (out/'metadata.json').write_text(json.dumps(metadata,indent=2,ensure_ascii=False))
    configs=[(db,s,c,r) for db in dbs for s in P['scenarios'] for c in clients for r in range(1,reps+1)]
    random.Random(P['order_seed']).shuffle(configs)
    done=set()
    if args.resume:
        with (out/'runs.csv').open() as f:
            completed=list(csv.DictReader(f))
        def key(x): return (x['db'],x['scenario'],int(x['clients']),int(x['run']))
        done={key(x) for x in completed}
        assert len(done)==len(completed) and done.issubset(set(configs))
        counts={k:0 for k in done}
        temp=out/'measurements.resume.tmp'
        with (out/'measurements.csv').open() as src,temp.open('w',newline='') as dst:
            writer=csv.DictWriter(dst,FIELDS);writer.writeheader()
            for row in csv.DictReader(src):
                if None in row.values(): continue
                k=key(row)
                if k in done:
                    counts[k]+=1
                    writer.writerow(row)
        assert all(v==n for v in counts.values()),counts
        temp.replace(out/'measurements.csv')
        with (out/'resume_events.jsonl').open('a') as f:
            f.write(json.dumps({'completed_before_resume':len(done),'timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'metadata':metadata,'note':'Restarted server processes on same virtual hardware profile; fresh local data directories, same benchmark settings.'})+'\n')
        print('Resuming after',len(done),'completed runs',flush=True)
    mode='a' if args.resume else 'w'
    with (out/'measurements.csv').open(mode,newline='') as f,(out/'runs.csv').open(mode,newline='') as g:
        w=csv.DictWriter(f,FIELDS)
        gg=csv.writer(g)
        if not args.resume:
            w.writeheader();gg.writerow(['db','scenario','clients','run','n','integrity','seconds'])
        for idx,(db,s,c,r) in enumerate(configs,1):
            if (db,s,c,r) in done: continue
            t=time.perf_counter()
            rows,integrity=trial(db,s,c,r,n)
            assert len(rows)==n
            w.writerows(rows);f.flush()
            dur=time.perf_counter()-t
            gg.writerow([db,s,c,r,n,int(integrity),f'{dur:.6f}']);g.flush()
            print(idx,len(configs),db,s,c,r,'success',sum(x['success'] for x in rows),'integrity',integrity,'sec',round(dur,2),flush=True)
if __name__=='__main__':main()
