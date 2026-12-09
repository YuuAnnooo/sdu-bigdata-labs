# -*- coding: utf-8 -*-
"""电影数据分析与混合推荐系统 —— Streamlit 可视化界面。

启动：
    streamlit run src/app.py --server.port 8501
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.font_manager import FontProperties
import pandas as pd
import streamlit as st

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE_DIR, "out")
DATA = os.path.join(BASE_DIR, "data")

BLUE = "#2563EB"
GREEN = "#059669"
GRAY = "#94A3B8"
ORANGE = "#F59E0B"


def setup_chinese_font():
    """优先使用系统里的中文字体，保证图表标题/坐标轴中文正常显示。"""
    candidates = [
        "/mnt/c/Windows/Fonts/msyh.ttc",
        "/mnt/c/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                font_manager.fontManager.addfont(path)
                name = FontProperties(fname=path).get_name()
                plt.rcParams["font.family"] = name
                plt.rcParams["axes.unicode_minus"] = False
                return name
            except Exception:
                continue
    plt.rcParams["axes.unicode_minus"] = False
    return None


setup_chinese_font()


@st.cache_data
def load_data():
    with open(os.path.join(OUT, "metrics_summary.json"), encoding="utf-8") as f:
        metrics = json.load(f)
    read = lambda name: pd.read_csv(os.path.join(OUT, name))
    return {
        "metrics": metrics,
        "rating_dist": read("rating_distribution.csv"),
        "top_movies": read("top_movies.csv"),
        "genre_stats": read("genre_stats.csv"),
        "user_activity": read("user_activity.csv"),
        "monthly": read("monthly_activity.csv"),
        "recs": read("user_recommendations.csv"),
        "comparison": read("model_comparison.csv"),
        "ratings": pd.read_csv(os.path.join(DATA, "ratings.csv")),
        "movies": pd.read_csv(os.path.join(DATA, "movies.csv")),
    }


def bar_chart(ax, labels, values, color=BLUE, horizontal=False, title=None):
    if horizontal:
        ax.barh(labels, values, color=color)
        ax.set_xlabel("评分次数")
        ax.grid(axis="x", linestyle="--", alpha=0.35)
    else:
        ax.bar(labels, values, color=color)
        ax.set_ylabel("评分次数")
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    if title:
        ax.set_title(title)


def main():
    st.set_page_config(page_title="电影数据分析与混合推荐系统", layout="wide")
    st.title("PySpark 电影数据分析与混合推荐系统")
    st.caption("《大数据管理与分析》实验五 · Spark SQL 离线分析 + 流行度校准/类型偏好混合 ALS")

    if not os.path.exists(os.path.join(OUT, "metrics_summary.json")):
        st.error("未找到 out/metrics_summary.json，请先运行 `bash scripts/run_hdfs.sh`。")
        st.stop()

    d = load_data()
    m, summary, ev = d["metrics"], d["metrics"]["dataset_summary"], d["metrics"]["evaluation"]
    hp = d["metrics"]["hyperparameters"]

    # ---------------- 侧边栏 ----------------
    with st.sidebar:
        st.header("运行概览")
        st.metric("数据规模", f"{summary['total_ratings']:,} 条评分")
        st.caption(f"清洗前 {summary['raw_rating_rows']:,} 条，剔除 {summary['dropped_rows']:,} 条")
        st.divider()
        st.subheader("模型超参数")
        st.write(f"ALS rank = {hp['als_rank']}，maxIter = {hp['als_maxIter']}")
        st.write(f"正则化 regParam = {hp['als_regParam']}")
        st.write(f"重排权重：ALS {hp['als_weight']} / 流行度 {hp['popularity_weight']}"
                 f" / 类型 {hp['genre_weight']}")
        st.caption(f"流水线总耗时 {d['metrics']['runtime_seconds']} s（Spark local[4]）")
        st.divider()
        st.caption("实验环境：Ubuntu 24.04 (WSL2) + Hadoop 3.3.6 HDFS + Spark 3.5.3")
        st.markdown("[GitHub 仓库](https://github.com/YuuAnnooo/sdu-bigdata-labs)")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("总评分数", f"{summary['total_ratings']:,}")
    c2.metric("独立用户数", f"{summary['total_users']:,}")
    c3.metric("电影总数", f"{summary['movies']:,}")
    c4.metric("全局平均分", f"{summary['avg_rating']:.2f} / 5.0")

    tab1, tab2, tab3 = st.tabs(
        ["① 数据分析大屏", "② 算法评估对比", "③ 个性化推荐查询"]
    )

    # ================= Tab 1 =================
    with tab1:
        left, right = st.columns(2)
        with left:
            st.subheader("评分分布")
            fig, ax = plt.subplots(figsize=(6.4, 3.9))
            bar_chart(ax, d["rating_dist"]["rating"].astype(str),
                      d["rating_dist"]["count"], BLUE)
            ax.set_xlabel("评分等级")
            st.pyplot(fig)
            plt.close(fig)
        with right:
            st.subheader("电影类型热度 Top 12")
            g = d["genre_stats"].sort_values("rating_count").tail(12)
            fig, ax = plt.subplots(figsize=(6.4, 3.9))
            bar_chart(ax, g["genre"], g["rating_count"], GREEN, horizontal=True)
            st.pyplot(fig)
            plt.close(fig)

        left, right = st.columns([1.05, 1])
        with left:
            st.subheader("热门电影 Top 15")
            st.dataframe(
                d["top_movies"][["title", "genres", "rating_count", "avg_rating"]].head(15),
                use_container_width=True, hide_index=True, height=360,
            )
        with right:
            st.subheader("用户活跃度长尾分布")
            fig, ax = plt.subplots(figsize=(6.2, 3.9))
            ua = d["user_activity"].head(300)
            ax.plot(range(1, len(ua) + 1), ua["rating_count"], color=ORANGE, linewidth=1.6)
            ax.set_xlabel("用户活跃度排名")
            ax.set_ylabel("评分次数")
            ax.grid(True, linestyle="--", alpha=0.35)
            ax.set_title("前 300 名用户")
            st.pyplot(fig)
            plt.close(fig)

        st.subheader("月度评分活跃度")
        fig, ax = plt.subplots(figsize=(12, 2.9))
        ax.plot(d["monthly"]["month"], d["monthly"]["rating_count"],
                marker="o", markersize=3, color=BLUE, linewidth=1.6)
        ax.set_ylabel("评分次数")
        ax.tick_params(axis="x", rotation=45)
        ax.grid(True, linestyle="--", alpha=0.35)
        st.pyplot(fig)
        plt.close(fig)

    # ================= Tab 2 =================
    with tab2:
        st.subheader("MostPopular / ALS / 混合重排 三组模型对比")
        st.caption("测试集为正反馈（评分 ≥ 4）的 20% 记录；Hybrid 的超参数在独立验证集上选择。")

        base = ev["baseline_als"]
        hyb = ev["hybrid_als"]
        pop = ev["most_popular"]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("ALS 预测 RMSE", f"{ev['als_rmse']:.4f}")
        k2.metric("ALS 预测 MAE", f"{ev['als_mae']:.4f}")
        k3.metric("Precision@10 (Hybrid)", f"{hyb['precision_at_10']:.4f}",
                  delta=f"{hyb['precision_at_10'] - base['precision_at_10']:+.4f}")
        k4.metric("Novelty (Hybrid)", f"{hyb['novelty']:.2f} bits",
                  delta=f"{hyb['novelty'] - base['novelty']:+.2f}")

        show = d["comparison"].copy()
        show.columns = ["模型", "评估用户数", "Precision@10", "Recall@10",
                        "NDCG@10", "Novelty(bits)", "Coverage", "平均热门度分位"]
        st.dataframe(show, use_container_width=True, hide_index=True)

        metrics = ["precision_at_10", "recall_at_10", "ndcg_at_10", "novelty"]
        titles = ["Precision@10", "Recall@10", "NDCG@10", "Novelty (bits)"]
        colors = [BLUE, GREEN, ORANGE, "#7C3AED"]
        fig, axes = plt.subplots(1, 4, figsize=(13, 3.1))
        names = ["Popular", "ALS", "Hybrid"]
        for ax, metric, title, color in zip(axes, metrics, titles, colors):
            vals = [pop[metric], base[metric], hyb[metric]]
            ax.bar(names, vals, color=[GRAY, "#60A5FA", color])
            ax.set_title(title)
            ax.grid(axis="y", linestyle="--", alpha=0.3)
            for i, v in enumerate(vals):
                ax.text(i, v, f"{v:.3f}", ha="center", va="bottom", fontsize=9)
        plt.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

        left, right = st.columns([1, 1])
        with left:
            st.subheader("超参数（验证集网格搜索）")
            tune = d["metrics"]["validation_tuning"]
            st.json(d["metrics"]["hyperparameters"])
            st.caption(f"共评估 {tune['grid_size']} 组 (w_pop, w_genre)，按 NDCG@10 选优")
            top5 = pd.DataFrame(tune["top5"])[
                ["w_als", "w_pop", "w_genre", "precision_at_10", "ndcg_at_10", "novelty"]
            ]
            top5.columns = ["w_ALS", "w_流行度", "w_类型", "Precision@10", "NDCG@10", "Novelty"]
            st.dataframe(top5, use_container_width=True, hide_index=True)
        with right:
            st.subheader("改进幅度")
            imp = d["metrics"]["improvement"]
            st.write(f"Precision@10：**{imp['precision_delta']:+.4f}**")
            st.write(f"NDCG@10：**{imp['ndcg_delta']:+.4f}**")
            st.write(f"Novelty：**{imp['novelty_delta']:+.2f} bits**")
            st.write(f"Coverage：**{imp['coverage_delta']:+.4f}**")
            st.info("混合重排把 ALS 预测分、对数流行度先验和用户历史高分类型偏好"
                    "归一化后加权：ALS 决定“是否喜欢”，流行度校准“是否可能被看到”，"
                    "类型偏好补充内容匹配，权重在验证集上搜索。")

    # ================= Tab 3 =================
    with tab3:
        st.subheader("交互式 Top-10 电影推荐")
        users = sorted(d["recs"]["userId"].unique().tolist())
        selected = st.selectbox("选择目标用户 ID", users, index=0)

        hist = (
            d["ratings"][d["ratings"]["userId"] == selected]
            .merge(d["movies"], on="movieId", how="left")
            .sort_values(["rating", "timestamp"], ascending=[False, False])
        )
        rec = d["recs"][d["recs"]["userId"] == selected]

        left, right = st.columns([1, 1.25])
        with left:
            st.markdown(f"**用户 {selected} 的评分记录（{len(hist)} 条，展示高分前 10）**")
            st.dataframe(hist[["title", "genres", "rating"]].head(10),
                         use_container_width=True, hide_index=True)
            if len(hist):
                st.caption(f"该用户平均分 {hist['rating'].mean():.2f}，"
                           f"评分数 {len(hist)}")
        with right:
            st.markdown(f"**用户 {selected} 的 Top-10 混合推荐**")
            st.dataframe(
                rec[["rank", "title", "genres", "als_score", "genre_sim",
                     "hybrid_score", "popularity"]],
                use_container_width=True, hide_index=True,
            )

        st.markdown("**推荐结果的类型构成**")
        genres = rec["genres"].str.split("|").explode().value_counts()
        fig, ax = plt.subplots(figsize=(10, 2.4))
        bar_chart(ax, genres.index, genres.values, BLUE)
        ax.set_ylabel("出现次数")
        st.pyplot(fig)
        plt.close(fig)


if __name__ == "__main__":
    main()
