"""Критерий соответствия СУБД требованию онлайн-обработки транзакций (OLTP).

Формулы статьи: индикатор (2), доля (3), нижняя граница Уилсона (4), решение (5).
Запуск: python oltp_criterion.py latencies.csv --T 50 --p 0.95 --A 1
CSV: одна колонка latency_ms (с заголовком) либо числа по одному в строке.
"""
import argparse
import csv
import math
from dataclasses import dataclass
from statistics import NormalDist


def wilson_lower(successes: int, n: int, z: float) -> float:
    """Нижняя граница интервала Уилсона, формула (4)."""
    if n <= 0:
        raise ValueError("n must be > 0")
    p = successes / n
    v = p * (1 - p) / n + z * z / (4 * n * n)
    return (p + z * z / (2 * n) - z * math.sqrt(v)) / (1 + z * z / n)


def z_for(confidence: float, two_sided: bool) -> float:
    q = 1 - (1 - confidence) / (2 if two_sided else 1)
    return NormalDist().inv_cdf(q)


@dataclass
class Result:
    n: int
    p_hat: float
    lower: float
    compliant: int


def evaluate(latencies, T: float, p_req: float, A: int,
             confidence: float = 0.95, two_sided: bool = False) -> Result:
    lat = [float(x) for x in latencies]
    if not lat or any(x < 0 or math.isnan(x) for x in lat):
        raise ValueError("пустая выборка или некорректные значения задержек")
    n = len(lat)
    k = sum(1 for t in lat if t <= T)           # индикаторы X_i, формула (2)
    p_hat = k / n                                # формула (3)
    L = wilson_lower(k, n, z_for(confidence, two_sided))
    return Result(n, p_hat, L, int(L >= p_req and A == 1))  # формула (5)


def read_latencies(path):
    out = []
    with open(path, newline="") as f:
        for row in csv.reader(f):
            if not row:
                continue
            try:
                out.append(float(row[0]))
            except ValueError:
                continue  # заголовок
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--T", type=float, required=True, help="допустимая задержка, мс")
    ap.add_argument("--p", type=float, required=True, help="требуемая доля")
    ap.add_argument("--A", type=int, default=0, choices=[0, 1],
                    help="результат проверки гарантий корректности")
    ap.add_argument("--conf", type=float, default=0.95)
    ap.add_argument("--two-sided", action="store_true")
    a = ap.parse_args()
    r = evaluate(read_latencies(a.csv), a.T, a.p, a.A, a.conf, a.two_sided)
    print(f"n={r.n} p_hat={r.p_hat:.4f} L={r.lower:.4f} C={r.compliant}")
