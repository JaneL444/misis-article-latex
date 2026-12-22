"""Generate article inputs only once all planned main runs exist and have been analyzed."""
from pathlib import Path
import csv, subprocess, sys, shutil, json
BASE=Path(__file__).resolve().parent
ARTICLE=BASE.parent/'article' if (BASE.parent/'article').is_dir() else BASE.parent
subprocess.run([sys.executable,str(BASE/'validate.py')],check=True)
subprocess.run([sys.executable,str(BASE/'analyze.py'),'main'],check=True)
subprocess.run([sys.executable,str(BASE/'diagnose.py')],check=True)
root=BASE/'analysis/main'
rows=list(csv.DictReader((root/'per_run.csv').open()))
summary=list(csv.DictReader((root/'summary.csv').open()))
diag=json.loads((root/'diagnostics.json').read_text())
validation=json.loads((root/'validation.json').read_text())
assert len(summary)==12 and all(int(x['runs'])==8 for x in summary)
rr=[x for x in rows if x['threshold_ms']=='10']
assert len(rr)==96 and all(int(x['n'])==5000 for x in rr)
n=sum(int(x['n']) for x in rr)
failed=sum(int(x['failed']) for x in rr)
bad=sum(int(x['integrity'])==0 for x in rr)
diff=sum(x['point_decision']!=x['wilson_decision'] for x in rr)
def f(x,d=2): return f'{float(x):.{d}f}'.replace('.',',')
def aggregate(th):
    r=[x for x in rows if int(x['threshold_ms'])==th]
    return (sum(int(x['point_decision']) for x in r),sum(int(x['wilson_decision']) for x in r))
p,w=aggregate(10)
p20,w20=aggregate(20)
a=(r'\abstract{В работе рассматривается оценка соответствия систем управления базами данных (СУБД) требованиям оперативной обработки транзакций систем электронного документооборота. Сопоставляются правила по наблюдаемой доле своевременных операций и по её нижней доверительной границе Уилсона. При истинной доле 94\% и нормативе 95\% вероятность ошибочного подтверждения для тысячи независимых испытаний уменьшается с 10,06 до 0,12\%. '
   +f'Проведено 96 прогонов, включающих {n} измерений на PostgreSQL и CockroachDB. '
   +(f'При основном пороге 10 мс оба правила дали по {p} подтверждений. ' if p==w else f'При основном пороге 10 мс получено {p} и {w} подтверждений соответственно. ')
   +f'При дополнительном пороге 20 мс число подтверждений составило {p20} и {w20} соответственно. '
   +r'Результаты характеризуют проверку конкретных сценариев и конфигураций на локальном стенде.}')
(ARTICLE/'abstract_stage.tex').write_text(a+'\n')
out=[r'\subsection{Результаты основных испытаний}',
     f'Выполнено восемь повторов для каждой из двенадцати конфигураций, по 5000 измеряемых операций в прогоне. Всего получено {n} измерений. Из них {failed} завершились ошибкой. Число прогонов с расхождением итогового состояния карточек и истории составило {bad}.',
     r'В табл.~\ref{tab:main} представлены медиана 95-го процентиля задержек успешных операций по восьми прогонам, число неуспешных операций ($F$), число подтверждений по наблюдаемой доле ($C_0$) и по нижней границе ($C_1$) при основном пороге. Р обозначает регистрацию, С --- смену статуса.',
     r'\begin{table}[htbp]\caption{Результаты при пороге 10 мс}\label{tab:main}\centering',
     r'\setlength{\tabcolsep}{3.5pt}\begin{tabular}{lrrrrrr}\toprule СУБД & Сц. & Кл. & $t_{95}$, мс & $F$ & $C_0$ & $C_1$ \\ \midrule']
for x in sorted(summary,key=lambda x:(x['db']!='PostgreSQL',x['scenario']!='register',int(x['clients']))):
    out.append(' & '.join([x['db'],'Р' if x['scenario']=='register' else 'С',x['clients'],f(x['median_p95_ms']),x['failed'],x['point_passes'],x['wilson_passes']])+r' \\')
out.append(r'\bottomrule\end{tabular}\end{table}')
if failed and all(k.endswith(':40001') for k in validation['failures']):
    out.append('Все неуспешные измеряемые операции завершились ошибкой сериализации (SQLSTATE 40001) после исчерпания допустимых повторных попыток. Их влияние отражено в доле своевременных операций; процентиль задержки успешных вызовов отдельно не даёт полной оценки соответствия.')
widest=max(summary,key=lambda x:float(x['max_observed'])-float(x['min_observed']))
sc='регистрации' if widest['scenario']=='register' else 'смены статуса'
out.append(f"Наибольший наблюдаемый разброс своевременности при пороге 10 мс получен для {widest['db']} в сценарии {sc} при числе клиентов {widest['clients']}: доли по восьми прогонам лежат в диапазоне от {f(100*float(widest['min_observed']))} до {f(100*float(widest['max_observed']))}\\%. Поэтому характеристика конкретной конфигурации по одному прогону может существенно зависеть от выбранного повторного испытания.")
out.append((f'При основном пороге решения совпали во всех прогонах ({p} подтверждений). ' if diff==0 else f'При пороге 10 мс решения разошлись в {diff} из 96 прогонов. ')+f'Количество подтверждений при изменении временного порога приведено в табл.~\\ref{{tab:sensitivity}}. Суммарные количества относятся к равному набору конфигураций и не характеризуют вероятность соответствия произвольной СЭД.')
out.extend([r'\begin{table}[htbp]\caption{Число подтверждений среди 96 прогонов}\label{tab:sensitivity}\centering\begin{tabular}{rrr}\toprule $T$, мс & $C_0$ & $C_1$ \\ \midrule'])
for th in (5,10,20):
    c0,c1=aggregate(th)
    out.append(fr'{th} & {c0} & {c1} \\')
out.append(r'\bottomrule\end{tabular}\end{table}')
out.append(r'На рис.~\ref{fig:ecdf} показаны накопленные доли успешных операций к моменту $t$ при четырёх клиентах. Тонкие кривые соответствуют отдельным прогонам, насыщенная линия --- медиане долей по восьми прогонам для каждого времени. Горизонтальная линия задаёт норматив, вертикальная --- основной временной порог.')
out.extend([r'\begin{figure}[!htbp]\centering\includegraphics[width=\columnwidth]{figures/ecdf.pdf}\caption{Накопленные доли успешно завершённых операций}\label{fig:ecdf}\end{figure}',
    r'Совместное использование одного оборудования и отличающихся архитектур хранения ограничивает сравнение параметрами этого стенда. Последовательные измерения могут зависеть друг от друга, поэтому доли подтверждений в повторных прогонах являются описательными показателями. Номинальная вероятность ошибочного подтверждения относится к биномиальной модели, а не к совокупности измерений стенда.'])
# Add clear empirical interpretation before the concluding caveat.
observed_fig=r'На рис.~\ref{fig:observed} показаны доли своевременных операций в отдельных повторных прогонах при основном пороге. Точки соответствуют прогонам, отрезки --- медианам внутри конфигурации.'
out[-1:-1]=[observed_fig,r'\begin{figure}[!htbp]\centering\includegraphics[width=\columnwidth]{figures/observed.pdf}\caption{Разброс доли своевременных операций при пороге 10 мс}\label{fig:observed}\end{figure}']
# Select a single actual disagreement (prefer 10 ms) as an explanatory example.
if diag['disagreements']:
    example=sorted(diag['disagreements'],key=lambda x:(int(x['threshold_ms'])!=10,abs(float(x['observed'])-.95),x['db'],x['scenario'],int(x['clients']),int(x['run'])))[0]
    scenario='регистрации' if example['scenario']=='register' else 'смены статуса'
    msg=f"В качестве примера расхождения рассмотрен повтор №~{example['run']} для {example['db']} в сценарии {scenario} при числе клиентов {example['clients']} и пороге {example['threshold_ms']} мс. Своевременно завершились {example['k']} из 5000 операций, доля составила {f(100*float(example['observed']))}\\%, нижняя граница --- {f(100*float(example['wilson_lower']))}\\%. Базовое правило подтвердило соответствие, тогда как по нижней границе подтверждение отсутствует."
    out[-1:-1]=[msg]
else:
    out[-1:-1]=['При всех трёх исследованных порогах правила дали совпадающие решения; в этих прогонах наблюдаемые доли не попадали в диапазон между порогами подтверждения. Различие свойств правил установлено биномиальным расчётом.']
out[-1:-1]=[f"Для описания последовательной зависимости вычислены коэффициенты корреляции соседних индикаторов своевременности внутри каждого клиента. При пороге 10 мс коэффициент определён для {diag['rho_valid_workers']} последовательностей из {diag['rho_total_workers']}; у остальных отсутствует вариация хотя бы в одном сдвинутом ряду. Медиана по прогонам от медиан абсолютных коэффициентов составляет {f(diag['median_run_absolute_rho'],3) if diag['median_run_absolute_rho'] is not None else 'не определена'}. Этот показатель используется для описания зависимости измерений и сам по себе не доказывает независимость."]
result='\n\n'.join(out)+'\n'
# Avoid paragraph breaks within tabular environments.
import re
result=re.sub(r'\\begin\{tabular\}.*?\\end\{tabular\}',lambda m:m.group(0).replace('\n\n','\n'),result,flags=re.S)
(ARTICLE/'results_stage.tex').write_text(result)
(ARTICLE/'conclusion_stage.tex').write_text((f'При основном пороге 10 мс оба правила подтвердили соответствие в одних и тех же {p} прогонах из 96. ' if p==w else f'При основном пороге 10 мс получено {p} и {w} подтверждений соответственно. ')+f'При пороге 20 мс получено {p20} и {w20} подтверждений. Различие решений при пограничной доле своевременных операций иллюстрирует применение статистического критерия к результатам испытаний. Повторные прогоны показали существенный разброс измеряемых долей для отдельных конфигураций.\n')
for name in ['power.pdf','ecdf.pdf','observed.pdf']:
    shutil.copy(root/name,ARTICLE/'figures'/name)
print('Main article inputs generated; check interpretation and add verified public dataset URL before submission.')
