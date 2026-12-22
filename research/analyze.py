"""Generate per-run statistics, tables and figures from measured CSV, no simulation of DB latency."""
import argparse, csv, json, math
from pathlib import Path
from io_utils import open_measurements
import numpy as np
from scipy.stats import binom
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from collections import defaultdict
BASE=Path(__file__).resolve().parent
P=json.loads((BASE/'protocol.json').read_text())
Z=P['confidence_z']; Q=P['required_fraction']
def wilson(k,n):
    if not 0<=k<=n or n<=0: raise ValueError('invalid counts')
    p=k/n
    return (p+Z*Z/(2*n)-Z*math.sqrt(p*(1-p)/n+Z*Z/(4*n*n)))/(1+Z*Z/n)
def minimum(n):
    k=min(n+1,math.ceil(n*Q+Z*math.sqrt(n*Q*(1-Q))))
    assert k>n or wilson(k,n)>=Q-1e-12
    assert k==0 or wilson(k-1,n)<Q+1e-12
    return k
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=['pilot','main'])
    parser.add_argument('--allow-partial',action='store_true')
    a=parser.parse_args()
    src=BASE/'data'/a.stage
    target=BASE/'analysis'/a.stage
    target.mkdir(parents=True,exist_ok=True)
    metadata=json.loads((src/'metadata.json').read_text())
    n=metadata['n']
    with (src/'runs.csv').open() as f:
        complete={(r['db'],r['scenario'],int(r['clients']),int(r['run'])):int(r['integrity']) for r in csv.DictReader(f)}
    rows=defaultdict(list)
    with open_measurements(src) as f:
        for x in csv.DictReader(f):
            if None in x.values(): continue
            key=(x['db'],x['scenario'],int(x['clients']),int(x['run']))
            if key in complete: rows[key].append(x)
    expected=12*(1 if a.stage=='pilot' else P['repetitions'])
    assert len(complete)==expected or a.allow_partial,(len(complete),expected)
    result=[]
    arrays={}
    for key,arr in sorted(rows.items()):
        assert len(arr)==n and len({r['doc_id'] for r in arr})==n
        t=np.array([int(r['latency_ns'])/1e6 for r in arr])
        ok=np.array([int(r['success'])==1 for r in arr])
        arrays[key]=np.where(ok,t,np.inf)
        for T in P['sensitivity_thresholds_ms']:
            k=int(np.count_nonzero(ok&(t<=T)))
            L=wilson(k,n)
            result.append(dict(zip(['db','scenario','clients','run'],key),threshold_ms=T,n=n,k=k,failed=int((~ok).sum()),retries=sum(int(r['retries']) for r in arr),integrity=complete[key],observed=k/n,wilson_lower=L,point_decision=int(complete[key] and k/n>=Q),wilson_decision=int(complete[key] and L>=Q),p50_success_ms=float(np.median(t[ok])) if ok.any() else '',p95_success_ms=float(np.quantile(t[ok],.95)) if ok.any() else ''))
    with (target/'per_run.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,result[0].keys());w.writeheader();w.writerows(result)
    summary=[]
    for db,s,c in sorted({k[:3] for k in rows}):
        rr=[r for r in result if (r['db'],r['scenario'],r['clients'])==(db,s,c) and r['threshold_ms']==P['primary_threshold_ms']]
        summary.append(dict(db=db,scenario=s,clients=c,runs=len(rr),failed=sum(x['failed'] for x in rr),median_p95_ms=float(np.median([x['p95_success_ms'] for x in rr])),min_observed=min(x['observed'] for x in rr),max_observed=max(x['observed'] for x in rr),median_wilson=float(np.median([x['wilson_lower'] for x in rr])),point_passes=sum(x['point_decision'] for x in rr),wilson_passes=sum(x['wilson_decision'] for x in rr)))
    with (target/'summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,summary[0].keys());w.writeheader();w.writerows(summary)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False,'figure.dpi':180})
    fig,ax=plt.subplots(figsize=(4.5,2.7),layout='constrained')
    ps=np.linspace(.90,.99,300)
    for count,color in [(200,'#777777'),(1000,'#2b6f9e'),(5000,'#216e49')]:
        ax.plot(ps,binom.sf(minimum(count)-1,count,ps),label=f'n = {count}',color=color)
    ax.axvline(Q,color='black',linestyle='--',linewidth=.8)
    ax.set(xlabel='Истинная доля своевременных операций',ylabel='Вероятность подтверждения',ylim=(0,1.02))
    ax.legend(frameon=False,loc='upper left');ax.grid(alpha=.2)
    fig.savefig(target/'power.pdf');plt.close(fig)
    fig,axes=plt.subplots(2,1,figsize=(4.5,4.35),sharex=True,sharey=True,layout='constrained')
    for s,ax in zip(P['scenarios'],axes):
        for db,color in [('PostgreSQL','#2b6f9e'),('CockroachDB','#ba6327')]:
            ar=[t for k,t in arrays.items() if k[:3]==(db,s,4)]
            if not ar:continue
            for t in ar:
                finite=np.sort(t[np.isfinite(t)])
                ax.step(finite,np.arange(1,len(finite)+1)/len(t),where='post',color=color,alpha=.16,lw=.7)
            grid=np.geomspace(.05,500,500)
            ec=np.array([np.searchsorted(np.sort(t),grid,side='right')/len(t) for t in ar])
            ax.plot(grid,np.median(ec,axis=0),color=color,label=db)
        ax.axhline(Q,color='black',linestyle=':',lw=.8)
        ax.axvline(P['primary_threshold_ms'],color='black',linestyle='--',lw=.8)
        ax.set(xscale='log',xlabel='Задержка, мс',title={'register':'Регистрация','change_status':'Смена статуса'}[s],ylim=(0,1.02))
        ax.grid(alpha=.18)
    fig.supylabel('Доля успешных операций к моменту t')
    axes[1].legend(frameon=False,loc='lower right')
    fig.savefig(target/'ecdf.pdf');plt.close(fig)
    print(f'{len(complete)}/{expected} runs; {sum(len(x) for x in rows.values())} observations')
    print((target/'summary.csv').read_text())
if __name__=='__main__':main()
