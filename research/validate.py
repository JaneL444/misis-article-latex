"""Validate the completed main dataset without regenerating or altering measurements."""
import hashlib, csv, json, random
from collections import Counter, defaultdict
from pathlib import Path
from io_utils import open_measurements
BASE=Path(__file__).resolve().parent
P=json.loads((BASE/'protocol.json').read_text())
D=BASE/'data/main'
N=P['operations_per_run']; W=P['warmup_per_run']; R=P['repetitions']
def key(r):
    return r['db'],r['scenario'],int(r['clients']),int(r['run'])
configs=[(db,s,c,r) for db in ('PostgreSQL','CockroachDB') for s in P['scenarios'] for c in P['clients'] for r in range(1,R+1)]
random.Random(P['order_seed']).shuffle(configs)
config_set=set(configs)
runs=list(csv.DictReader((D/'runs.csv').open()))
assert [key(r) for r in runs]==configs, 'missing, repeated, or out-of-order run'
assert all(int(r['n'])==N and int(r['integrity']) in (0,1) and float(r['seconds'])>0 for r in runs)
ids=defaultdict(set); last={}; failure=Counter(); counts=Counter(); retries=Counter()
with open_measurements(D) as f:
    for row in csv.DictReader(f):
        k=key(row); doc=int(row['doc_id']); worker=int(row['worker']); start=int(row['start_ns']); latency=int(row['latency_ns']); ok=int(row['success']); retry=int(row['retries'])
        assert k in config_set and W<doc<=W+N and worker==(doc-W-1)%k[2]
        assert worker<k[2] and latency>0 and start>=0 and 0<=retry<=P['retry_limit'] and ok in (0,1)
        assert doc not in ids[k], (k,doc)
        ids[k].add(doc); counts[k]+=1
        assert start>=last.get((k,worker),-1)
        last[k,worker]=start
        assert (ok==1 and not row['sqlstate']) or (ok==0 and row['sqlstate'])
        if ok==0: failure[k[0],row['sqlstate']]+=1
        retries[k[0]]+=retry
assert set(ids)==set(configs) and all(len(v)==N for v in ids.values())
assert sum(counts.values())==len(configs)*N
report={'runs':len(runs),'measurements':sum(counts.values()),'integrity_passed':sum(int(r['integrity']) for r in runs),'failures':{db+':'+code:n for (db,code),n in sorted(failure.items())},'retries':dict(retries),'sha256':{}}
with open_measurements(D) as f:
    h=hashlib.sha256()
    for line in f: h.update(line.encode('utf-8'))
report['sha256']['measurements.csv']=h.hexdigest()
for file in ['runs.csv','metadata.json','resume_events.jsonl']:
    if (D/file).exists():
        report['sha256'][file]=hashlib.sha256((D/file).read_bytes()).hexdigest()
target=BASE/'analysis/main'
target.mkdir(parents=True,exist_ok=True)
(target/'validation.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
print(json.dumps(report,indent=2,ensure_ascii=False))
