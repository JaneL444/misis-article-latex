"""Descriptive diagnostics of between-run variation and serial dependence."""
import csv, json
from pathlib import Path
from io_utils import open_measurements
from collections import defaultdict, Counter
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
BASE=Path(__file__).resolve().parent
P=json.loads((BASE/'protocol.json').read_text())
D=BASE/'data/main'; A=BASE/'analysis/main'
rows=list(csv.DictReader((A/'per_run.csv').open()))
runs=list(csv.DictReader((D/'runs.csv').open()))
def key(x): return x['db'],x['scenario'],int(x['clients']),int(x['run'])
events=(D/'resume_events.jsonl')
bounds=[0]+[int(json.loads(s)['completed_before_resume']) for s in events.read_text().splitlines() if s.strip()]+[len(runs)] if events.exists() else [0,len(runs)]
phase={key(r):p for p,(start,stop) in enumerate(zip(bounds[:-1],bounds[1:]),1) for r in runs[start:stop]}
counts=Counter(phase.values())
with (A/'runs_with_phase.csv').open('w',newline='') as f:
    fields=list(rows[0])+['phase']
    w=csv.DictWriter(f,fields);w.writeheader()
    for x in rows: w.writerow(dict(x,phase=phase[key(x)]))
# Serial dependence: within each client and run, at the preselected primary threshold.
work=defaultdict(list)
T=P['primary_threshold_ms']
with open_measurements(D) as f:
    for x in csv.DictReader(f):
        k=key(x); w=int(x['worker'])
        work[k,w].append((int(x['start_ns']),int(x['success'])==1 and int(x['latency_ns'])<=T*1e6))
corrs=defaultdict(list)
rho_rows=[]
for (k,w),s in sorted(work.items()):
    x=np.array([v for _,v in sorted(s)],dtype=float)
    rho=None
    if len(x)>2 and np.var(x[:-1])>0 and np.var(x[1:])>0:
        rho=float(np.corrcoef(x[:-1],x[1:])[0,1])
        corrs[k].append(rho)
    rho_rows.append(dict(zip(['db','scenario','clients','run'],k),worker=w,rho_lag1='' if rho is None else rho))
with (A/'serial_diagnostics.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,rho_rows[0].keys());w.writeheader();w.writerows(rho_rows)
disagreements=[]
for r in rows:
    if r['point_decision']!=r['wilson_decision']:
        disagreements.append(r)
m={}
for s in ('register','change_status'):
    for db in ('PostgreSQL','CockroachDB'):
        for c in (1,4,8):
            cfg=[r for r in rows if r['db']==db and r['scenario']==s and int(r['clients'])==c and int(r['threshold_ms'])==T]
            m[f'{db}:{s}:{c}']={'observed_min':min(float(x['observed']) for x in cfg),'observed_max':max(float(x['observed']) for x in cfg)}
diag={'phase_counts':dict(counts),'diagnostics_per_config':m,'disagreements':disagreements,'rho_valid_workers':sum(len(v) for v in corrs.values()),'rho_total_workers':len(work),'max_abs_rho':max((abs(v) for vals in corrs.values() for v in vals),default=None),'median_run_absolute_rho':float(np.median([np.median(np.abs(v)) for v in corrs.values()])) if corrs else None}
(A/'diagnostics.json').write_text(json.dumps(diag,ensure_ascii=False,indent=2))
# Show all 96 measurements of observed proportion at T=10 ms, with a different mark
# for phase and individual outcomes, two panels by operation.
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False})
fig,axes=plt.subplots(2,1,figsize=(4.5,4.35),sharex=True,sharey=True,layout='constrained')
for s,ax in zip(P['scenarios'],axes):
    for i,c in enumerate(P['clients']):
        for db,delta,col in [('PostgreSQL',-.16,'#2b6f9e'),('CockroachDB',.16,'#ba6327')]:
            rr=sorted([r for r in rows if r['db']==db and r['scenario']==s and int(r['clients'])==c and int(r['threshold_ms'])==T],key=lambda r:int(r['run']))
            xx=np.linspace(-.09,.09,len(rr))+i+delta
            yy=[float(r['observed']) for r in rr]
            ax.scatter(xx,yy,s=14,color=col,alpha=.72,label=db if i==0 else None)
            ax.plot([i+delta-.08,i+delta+.08],[np.median(yy)]*2,color=col,lw=2.2)
    ax.axhline(P['required_fraction'],color='#222',linestyle='--',linewidth=.8)
    ax.set(title={'register':'Регистрация','change_status':'Смена статуса'}[s],ylim=(-.02,1.035),xticks=[0,1,2],xticklabels=['1','4','8'])
    ax.grid(axis='y',alpha=.2)
axes[1].set_xlabel('Число параллельных клиентов')
axes[1].legend(frameon=False,loc='lower left')
fig.supylabel('Доля своевременных операций')
fig.savefig(A/'observed.pdf');plt.close(fig)
print(json.dumps({k:v for k,v in diag.items() if k not in ('diagnostics_per_config','disagreements')},ensure_ascii=False))
