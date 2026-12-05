"""Проверка аппарата на смоделированных данных (не замеры СУБД!).
Все результаты воспроизводимы: seed фиксирован."""
import numpy as np
from oltp_criterion import wilson_lower, z_for

rng = np.random.default_rng(20261205)
Z1 = z_for(0.95, False)   # односторонняя, 1.645
Z2 = z_for(0.95, True)    # двусторонняя, 1.960
R = 20000


def wald_lower(k, n, z):
    p = k / n
    return p - z * np.sqrt(p * (1 - p) / n)


def wilson_vec(k, n, z):
    p = k / n
    v = p * (1 - p) / n + z * z / (4 * n * n)
    return (p + z * z / (2 * n) - z * np.sqrt(v)) / (1 + z * z / n)


print("== Эксп.1: покрытие P(L <= p_true), номинал 0.95 (односторонняя) ==")
print("n  p_true  wilson  wald")
for n in (50, 200, 1000):
    for p in (0.90, 0.95, 0.99):
        k = rng.binomial(n, p, R)
        cw = np.mean(wilson_vec(k, n, Z1) <= p)
        cl = np.mean(wald_lower(k, n, Z1) <= p)
        print(n, p, f"{cw:.3f}", f"{cl:.3f}")

print("\n== Эксп.2: ложное принятие при p_true < p_req=0.95 ==")
print("n  p_true  P(C=1) по L   P(C=1) по p_hat")
for n in (200, 1000):
    for p in (0.93, 0.94):
        k = rng.binomial(n, p, R)
        a = np.mean(wilson_vec(k, n, Z1) >= 0.95)
        b = np.mean(k / n >= 0.95)
        print(n, p, f"{a:.3f}", f"{b:.3f}")

print("\n== Эксп.3: мощность: P(C=1) при p_true >= p_req ==")
print("n  p_true  P(C=1) по L")
for n in (200, 1000, 5000):
    for p in (0.96, 0.98, 0.99):
        k = rng.binomial(n, p, R)
        print(n, p, f"{np.mean(wilson_vec(k, n, Z1) >= 0.95):.3f}")

print("\n== Эксп.4: чувствительность к порогу T (lognormal, мс) ==")
# Две гипотетические системы: A: медиана 12 мс, sigma 0.5; B: медиана 9 мс, sigma 0.9 (тяжёлый хвост)
n = 5000
sysA = rng.lognormal(np.log(12), 0.5, n)
sysB = rng.lognormal(np.log(9), 0.9, n)
print("T   pA_hat  LA     pB_hat  LB")
for T in (20, 30, 40, 50, 75, 100):
    out = []
    for s in (sysA, sysB):
        k = int((s <= T).sum())
        out += [k / n, wilson_lower(k, n, Z1)]
    print(T, *[f"{x:.4f}" for x in out])

print("\n== Эксп.5: зависимость наблюдений (блоки по 50), p_true=0.95, n=1000 ==")
# Модель: у каждого блока из 50 транзакций свой p_block ~ Beta (среднее 0.95), внутри блока независимо.
n, B = 1000, 50
nb = n // B
for conc in (1e9, 200, 40):   # conc -> inf: независимость
    cover = []
    for _ in range(R // 4):
        pb = rng.beta(0.95 * conc, 0.05 * conc, nb) if conc < 1e8 else np.full(nb, 0.95)
        k = rng.binomial(B, pb).sum()
        cover.append(wilson_vec(np.array([k]), n, Z1)[0] <= 0.95)
    print("conc", conc, f"{np.mean(cover):.3f}")
