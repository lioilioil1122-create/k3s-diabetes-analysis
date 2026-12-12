# -*- coding: utf-8 -*-
"""在本机（Windows）生成报告用的三张图。

不依赖 pandas，用 csv 模块直接聚合；图内文字用英文，避免中文字体缺失。
运行：D:\\python\\python.exe fig_local.py
"""

import csv
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import chi2_2x2, wilson  # noqa: E402

CSV_PATH = r"D:\云计算与大数据\diabetes_binary_health_indicators_BRFSS2015.csv"
OUT_DIR = r"D:\云计算与大数据\图表"

GROUPS = ["Underweight\n(<18.5)", "Normal\n[18.5,24)", "Overweight\n[24,28)", "Obese\n(>=28)"]


def group_of(bmi):
    if bmi < 18.5:
        return 0
    if bmi < 24:
        return 1
    if bmi < 28:
        return 2
    return 3


def main():
    if not os.path.exists(CSV_PATH):
        print("找不到数据文件：%s" % CSV_PATH)
        return 1
    os.makedirs(OUT_DIR, exist_ok=True)

    n_bmi = [0, 0, 0, 0]
    k_bmi = [0, 0, 0, 0]
    n_ht = [0, 0]      # 0 无高血压, 1 有高血压
    k_ht = [0, 0]
    cross_n = [[0, 0] for _ in range(4)]
    cross_k = [[0, 0] for _ in range(4)]
    total = 0
    cases = 0

    with open(CSV_PATH, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            bmi = float(row["BMI"])
            hbp = int(float(row["HighBP"]))
            dia = int(float(row["Diabetes_binary"]))
            g = group_of(bmi)
            n_bmi[g] += 1
            k_bmi[g] += dia
            n_ht[hbp] += 1
            k_ht[hbp] += dia
            cross_n[g][hbp] += 1
            cross_k[g][hbp] += dia
            total += 1
            cases += dia

    rate_bmi = [k_bmi[i] / n_bmi[i] * 100 for i in range(4)]
    rate_ht = k_ht[1] / n_ht[1] * 100
    rate_no = k_ht[0] / n_ht[0] * 100
    ci_ht = wilson(k_ht[1], n_ht[1])
    ci_no = wilson(k_ht[0], n_ht[0])
    chi2, p_value = chi2_2x2(k_ht[1], n_ht[1] - k_ht[1], k_ht[0], n_ht[0] - k_ht[0])

    print("总记录 %d，患病 %d，患病率 %.2f%%" % (total, cases, cases / total * 100))
    print("BMI 四组患病率：%s" % ", ".join("%.2f%%" % r for r in rate_bmi))
    print("高血压组 %.2f%%（CI %.2f-%.2f），无高血压组 %.2f%%（CI %.2f-%.2f）"
          % (rate_ht, ci_ht[0], ci_ht[1], rate_no, ci_no[0], ci_no[1]))
    print("卡方 %.2f，p = %.3e" % (chi2, p_value))

    # 图一：BMI 分组患病率
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    bars = ax.bar(GROUPS, rate_bmi, color=["#94a3b8", "#38bdf8", "#f59e0b", "#ef4444"], width=0.6)
    for bar, rate, n in zip(bars, rate_bmi, n_bmi):
        ax.text(bar.get_x() + bar.get_width() / 2, rate + 0.4, "%.2f%%" % rate,
                ha="center", fontsize=10)
        ax.text(bar.get_x() + bar.get_width() / 2, -1.4, "n=%s" % format(n, ","),
                ha="center", fontsize=8, color="#6b7280")
    ax.set_ylabel("Diabetes prevalence (%)")
    ax.set_title("Prevalence by BMI group (BRFSS 2015, n=%s)" % format(total, ","))
    ax.set_ylim(0, max(rate_bmi) * 1.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "fig_bmi_by_group.png"), dpi=200)
    plt.close(fig)

    # 图二：高血压对比（带 95% 置信区间）
    fig, ax = plt.subplots(figsize=(6.0, 4.4))
    rates = [rate_no, rate_ht]
    errs = [[rate_no - ci_no[0], rate_ht - ci_ht[0]], [ci_no[1] - rate_no, ci_ht[1] - rate_ht]]
    bars = ax.bar(["No hypertension", "Hypertension"], rates,
                  color=["#94a3b8", "#ef4444"], width=0.5,
                  yerr=errs, capsize=6, ecolor="#111827")
    for bar, rate in zip(bars, rates):
        ax.text(bar.get_x() + bar.get_width() / 2, rate + 1.0, "%.2f%%" % rate,
                ha="center", fontsize=11)
    ax.annotate("RR = %.2f\np < 0.001" % (rate_ht / rate_no), xy=(1, rate_ht),
                xytext=(0.55, rate_ht * 0.92), fontsize=11,
                arrowprops=dict(arrowstyle="->", color="#111827"))
    ax.set_ylabel("Diabetes prevalence (%)")
    ax.set_title("Prevalence by hypertension status (95% CI)")
    ax.set_ylim(0, rate_ht * 1.3)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "fig_hbp_compare.png"), dpi=200)
    plt.close(fig)

    # 图三：BMI x 高血压 热力图
    import numpy as np
    matrix = np.array([[cross_k[g][h] / cross_n[g][h] * 100 for h in (0, 1)] for g in range(4)])
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    im = ax.imshow(matrix, cmap="OrRd", aspect="auto")
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["No hypertension", "Hypertension"])
    ax.set_yticks(range(4))
    ax.set_yticklabels([g.replace("\n", " ") for g in GROUPS])
    for i in range(4):
        for j in range(2):
            ax.text(j, i, "%.2f%%" % matrix[i, j], ha="center", va="center",
                    fontsize=11, color="#111827")
    ax.set_title("Prevalence by BMI group x hypertension (%)")
    fig.colorbar(im, ax=ax, label="Prevalence (%)")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "fig_cross_heatmap.png"), dpi=200)
    plt.close(fig)

    print("三张图已输出到 %s" % OUT_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
