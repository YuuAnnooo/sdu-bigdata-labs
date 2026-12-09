# -*- coding: utf-8 -*-
"""从 out/ 的分析结果生成报告与 README 用图表。

用法：python tools/make_figures.py
输出：docs/figures/*.png
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.font_manager import FontProperties
import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "out")
FIG = os.path.join(BASE, "docs", "figures")
os.makedirs(FIG, exist_ok=True)


def setup_font():
    for p in [
        "/mnt/c/Windows/Fonts/msyh.ttc",
        "/mnt/c/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]:
        if os.path.exists(p):
            font_manager.fontManager.addfont(p)
            plt.rcParams["font.family"] = FontProperties(fname=p).get_name()
            break
    plt.rcParams["axes.unicode_minus"] = False


setup_font()
plt.rcParams["figure.dpi"] = 160
plt.rcParams["savefig.bbox"] = "tight"


def fig_ratings():
    df = pd.read_csv(os.path.join(OUT, "rating_distribution.csv"))
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    ax.bar(df["rating"].astype(str), df["count"], color="#3B82F6", edgecolor="#1D4ED8")
    ax.set_xlabel("评分等级")
    ax.set_ylabel("评分次数")
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    for x, y in zip(df["rating"].astype(str), df["count"]):
        ax.text(x, y, f"{y/1000:.1f}k" if y >= 1000 else str(y),
                ha="center", va="bottom", fontsize=8)
    fig.savefig(os.path.join(FIG, "fig_rating_distribution.png"))
    plt.close(fig)


def fig_genres():
    df = pd.read_csv(os.path.join(OUT, "genre_stats.csv")).sort_values("rating_count").tail(12)
    fig, ax = plt.subplots(figsize=(6.2, 3.6))
    ax.barh(df["genre"], df["rating_count"], color="#10B981")
    ax.set_xlabel("累计评分次数")
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    fig.savefig(os.path.join(FIG, "fig_genre_stats.png"))
    plt.close(fig)


def fig_longtail():
    df = pd.read_csv(os.path.join(OUT, "user_activity.csv"))
    counts = df["rating_count"].values
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    ax.loglog(np.arange(1, len(counts) + 1), np.sort(counts)[::-1],
              color="#F59E0B", linewidth=1.8)
    ax.set_xlabel("用户活跃度排名（log）")
    ax.set_ylabel("评分数（log）")
    ax.grid(True, which="both", linestyle="--", alpha=0.3)
    fig.savefig(os.path.join(FIG, "fig_user_longtail.png"))
    plt.close(fig)


def fig_metrics():
    with open(os.path.join(OUT, "metrics_summary.json"), encoding="utf-8") as f:
        m = json.load(f)
    ev = m["evaluation"]
    rows = [("MostPopular", ev["most_popular"]),
            ("ALS", ev["baseline_als"]),
            ("Hybrid ALS", ev["hybrid_als"])]
    metrics = [("precision_at_10", "Precision@10"),
               ("recall_at_10", "Recall@10"),
               ("ndcg_at_10", "NDCG@10"),
               ("novelty", "Novelty (bits)")]
    fig, axes = plt.subplots(1, 4, figsize=(11.5, 2.9))
    colors = ["#94A3B8", "#60A5FA", "#2563EB"]
    for ax, (key, title) in zip(axes, metrics):
        vals = [r[1][key] for r in rows]
        ax.bar([r[0] for r in rows], vals, color=colors)
        ax.set_title(title, fontsize=11)
        ax.grid(axis="y", linestyle="--", alpha=0.3)
        for i, v in enumerate(vals):
            ax.text(i, v, f"{v:.3f}", ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig_model_metrics.png"))
    plt.close(fig)


def fig_architecture():
    fig, ax = plt.subplots(figsize=(11, 3.6))
    ax.axis("off")
    boxes = [
        (0.02, 0.55, 0.16, 0.28, "movies.csv\nratings.csv", "#E0F2FE"),
        (0.24, 0.55, 0.16, 0.28, "HDFS\n/user/.../lab5/input", "#DBEAFE"),
        (0.46, 0.72, 0.20, 0.22, "Spark SQL\n离线统计分析", "#DCFCE7"),
        (0.46, 0.40, 0.20, 0.22, "Spark MLlib\nALS 训练/预测", "#FEF3C7"),
        (0.72, 0.72, 0.24, 0.22, "CSV / JSON\n分析结果", "#F1F5F9"),
        (0.72, 0.40, 0.24, 0.22, "混合重排\n流行度校准 + 类型偏好", "#FCE7F3"),
        (0.46, 0.05, 0.50, 0.18, "Streamlit 可视化大屏（分析 / 评估 / 推荐查询）", "#EDE9FE"),
    ]
    for x, y, w, h, text, color in boxes:
        ax.add_patch(plt.Rectangle((x, y), w, h, facecolor=color,
                                   edgecolor="#334155", linewidth=1.1))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=9)
    arrows = [
        ((0.18, 0.69), (0.24, 0.69)),
        ((0.40, 0.69), (0.46, 0.80)),
        ((0.40, 0.64), (0.46, 0.51)),
        ((0.66, 0.80), (0.72, 0.80)),
        ((0.66, 0.51), (0.72, 0.51)),
        ((0.84, 0.62), (0.84, 0.40)),
        ((0.65, 0.40), (0.62, 0.23)),
        ((0.84, 0.40), (0.82, 0.23)),
    ]
    for (x1, y1), (x2, y2) in arrows:
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="->", color="#334155", lw=1.2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    fig.savefig(os.path.join(FIG, "fig_architecture.png"))
    plt.close(fig)


if __name__ == "__main__":
    fig_ratings()
    fig_genres()
    fig_longtail()
    fig_metrics()
    fig_architecture()
    print("saved to", FIG)
