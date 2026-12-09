# -*- coding: utf-8 -*-
"""基于 PySpark 的电影数据分析与混合推荐流水线（实验五）。

模块：
1. Spark SQL / DataFrame 离线分析：评分分布、热门电影、类型统计、用户活跃度、月度趋势；
2. 基线模型：Spark MLlib ALS 隐语义协同过滤；
3. 改进模型：ALS 预测分 + 流行度先验 + 用户类型偏好加权的混合重排；
4. 评估：Precision@10 / Recall@10 / NDCG@10 / Novelty / Coverage / 热门度分位。

输入既可以是本地目录，也可以是 HDFS，例如：
    spark-submit --master local[4] src/spark_movie_analytics.py \
        --input-dir hdfs://localhost:9000/user/yuan/lab5/input --output-dir out
"""
import argparse
import json
import math
import os
import time
from collections import defaultdict

import pandas as pd
from pyspark.ml.evaluation import RegressionEvaluator
from pyspark.ml.recommendation import ALS
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType, IntegerType

RELEVANT_THRESHOLD = 4.0      # 测试集中评分 >= 4 视为正反馈
TOP_K = 10
CANDIDATE_K = 100             # 每个用户先取 100 个候选，过滤已看过/冷门后保留 30 个
KEEP_K = 30


def build_spark_session(app_name="MovieAnalyticsHybridALS"):
    return (
        SparkSession.builder
        .appName(app_name)
        .config("spark.sql.shuffle.partitions", "8")
        .getOrCreate()
    )


def load_and_clean(spark, input_dir):
    """读取 movies.csv / ratings.csv，完成类型转换、去重、范围过滤与孤儿记录剔除。"""
    movies_path = os.path.join(input_dir, "movies.csv")
    ratings_path = os.path.join(input_dir, "ratings.csv")

    movies_raw = spark.read.option("header", True).option("inferSchema", True).csv(movies_path)
    ratings_raw = spark.read.option("header", True).option("inferSchema", True).csv(ratings_path)

    raw_count = ratings_raw.count()
    movies = (
        movies_raw
        .withColumn("movieId", F.col("movieId").cast(IntegerType()))
        .withColumn("title", F.trim(F.col("title")))
        .withColumn("genres", F.trim(F.col("genres")))
        .dropna(subset=["movieId", "title", "genres"])
        .dropDuplicates(["movieId"])
    )

    ratings = (
        ratings_raw
        .withColumn("userId", F.col("userId").cast(IntegerType()))
        .withColumn("movieId", F.col("movieId").cast(IntegerType()))
        .withColumn("rating", F.col("rating").cast(DoubleType()))
        .withColumn("timestamp", F.col("timestamp").cast("long"))
        .dropna(subset=["userId", "movieId", "rating"])
        .filter((F.col("rating") >= 0.5) & (F.col("rating") <= 5.0))
    )

    # 只保留电影表中存在的 movieId，再按 (userId, movieId) 去重（保留最新一条）
    ratings = (
        ratings.join(movies.select("movieId"), on="movieId", how="inner")
        .withColumn("rn", F.row_number().over(
            Window.partitionBy("userId", "movieId").orderBy(F.col("timestamp").desc())
        ))
        .filter(F.col("rn") == 1)
        .drop("rn")
    )
    clean_count = ratings.count()

    summary = {
        "raw_rating_rows": int(raw_count),
        "clean_rating_rows": int(clean_count),
        "dropped_rows": int(raw_count - clean_count),
        "movies": int(movies.count()),
        "users": int(ratings.select("userId").distinct().count()),
        "avg_rating": round(float(ratings.select(F.avg("rating")).first()[0]), 4),
        "min_timestamp": int(ratings.select(F.min("timestamp")).first()[0]),
        "max_timestamp": int(ratings.select(F.max("timestamp")).first()[0]),
    }
    summary["avg_ratings_per_user"] = round(
        clean_count / max(summary["users"], 1), 2
    )
    return movies, ratings, summary


def run_exploratory_analysis(spark, movies, ratings, output_dir, top_min=50):
    """Spark SQL 多维度统计分析，结果导出 CSV 供可视化界面使用。"""
    movies.createOrReplaceTempView("movies")
    ratings.createOrReplaceTempView("ratings")

    overview = spark.sql("""
        SELECT COUNT(*)                     AS total_ratings,
               COUNT(DISTINCT userId)       AS total_users,
               COUNT(DISTINCT movieId)      AS rated_movies,
               ROUND(AVG(rating), 4)        AS avg_rating,
               COUNT(DISTINCT date_format(from_unixtime(timestamp), 'yyyy-MM')) AS months
        FROM ratings
    """).collect()[0].asDict()

    rating_dist = (
        ratings.groupBy("rating").count().orderBy("rating").toPandas()
    )
    rating_dist.to_csv(os.path.join(output_dir, "rating_distribution.csv"), index=False)

    top_movies = spark.sql(f"""
        SELECT m.movieId, m.title, m.genres,
               COUNT(*)                    AS rating_count,
               ROUND(AVG(r.rating), 3)     AS avg_rating
        FROM ratings r JOIN movies m ON r.movieId = m.movieId
        GROUP BY m.movieId, m.title, m.genres
        HAVING COUNT(*) >= {int(top_min)}
        ORDER BY rating_count DESC, avg_rating DESC
        LIMIT 20
    """).toPandas()
    top_movies.to_csv(os.path.join(output_dir, "top_movies.csv"), index=False)

    genre_stats = (
        ratings.join(movies, on="movieId", how="inner")
        .withColumn("genre", F.explode(F.split(F.col("genres"), "\\|")))
        .groupBy("genre")
        .agg(
            F.count("*").alias("rating_count"),
            F.round(F.avg("rating"), 3).alias("avg_rating"),
            F.countDistinct("movieId").alias("movie_count"),
        )
        .orderBy(F.desc("rating_count"))
        .toPandas()
    )
    genre_stats.to_csv(os.path.join(output_dir, "genre_stats.csv"), index=False)

    user_activity = (
        ratings.groupBy("userId")
        .agg(
            F.count("*").alias("rating_count"),
            F.round(F.avg("rating"), 3).alias("avg_rating"),
        )
        .orderBy(F.desc("rating_count"))
        .toPandas()
    )
    user_activity.to_csv(os.path.join(output_dir, "user_activity.csv"), index=False)

    monthly = spark.sql("""
        SELECT date_format(from_unixtime(timestamp), 'yyyy-MM') AS month,
               COUNT(*) AS rating_count
        FROM ratings
        GROUP BY 1 ORDER BY 1
    """).toPandas()
    monthly.to_csv(os.path.join(output_dir, "monthly_activity.csv"), index=False)

    return overview


def fit_als(train_df):
    als = ALS(
        maxIter=12,
        regParam=0.08,
        rank=20,
        userCol="userId",
        itemCol="movieId",
        ratingCol="rating",
        coldStartStrategy="drop",
        nonnegative=True,
        implicitPrefs=False,
        seed=42,
    )
    return als.fit(train_df)


def collect_candidates(spark, model, train_pd, movie_genres, popularity,
                       per_user=100, keep_k=KEEP_K, min_pop=5, top_pop_n=100):
    """候选池 = ALS Top-N ∪ 全局热门 Top-N；过滤已看过和过于冷门的电影。"""
    seen = train_pd.groupby("userId")["movieId"].apply(set).to_dict()
    raw = model.recommendForAllUsers(per_user).collect()

    candidates = {}
    for row in raw:
        uid = int(row["userId"])
        seen_items = seen.get(uid, set())
        items = {}
        for rec in row["recommendations"]:
            mid = int(rec["movieId"])
            if mid in seen_items or popularity.get(mid, 0) < min_pop:
                continue
            items[mid] = float(rec["rating"])
        candidates[uid] = items

    # 全局热门电影也进入候选池：用 ALS 预测这些 (user, movie) 对的分数，
    # 让重排模型可以在“个性化长尾”与“大众热门”之间自由选择。
    top_items = [mid for mid, _ in sorted(popularity.items(),
                                          key=lambda x: x[1], reverse=True)[:top_pop_n]]
    users = sorted(candidates)
    pairs = [(u, m) for u in users for m in top_items]
    if pairs:
        pred_df = spark.createDataFrame(pairs, ["userId", "movieId"])
        for row in model.transform(pred_df).collect():
            uid, mid = int(row["userId"]), int(row["movieId"])
            if mid in seen.get(uid, set()):
                continue
            candidates.setdefault(uid, {})[mid] = float(row["prediction"])

    # 按 ALS 分数排序，每个用户最多保留 40 个候选供重排
    out = {}
    for uid, items in candidates.items():
        ordered = sorted(items.items(), key=lambda x: x[1], reverse=True)[:40]
        if ordered:
            out[uid] = ordered
    return out


def compute_user_genre_profiles(train_pd, movie_genres):
    """用户类型偏好：训练集中评分 >= 4 的电影按 (rating - 3.5) 加权并归一化。"""
    counts = defaultdict(lambda: defaultdict(float))
    for row in train_pd.itertuples(index=False):
        if row.rating >= RELEVANT_THRESHOLD:
            w = row.rating - 3.5
            for g in movie_genres.get(int(row.movieId), ()):
                counts[int(row.userId)][g] += w

    profiles = {}
    for uid, gd in counts.items():
        total = sum(gd.values())
        if total > 0:
            profiles[uid] = {g: v / total for g, v in gd.items()}
    return profiles


def rerank(candidates, profiles, movie_genres, popularity, max_pop, weights):
    """混合重排：ALS 分数、流行度先验、类型偏好三个分量加权。

    ALS 只优化评分误差，Top-N 排序会偏向长尾中预测分虚高的电影；
    流行度先验刻画“用户是否可能接触到这部电影”，类型偏好刻画内容匹配。
    三个分量都归一化到 [0, 1]，权重在验证集上搜索。
    """
    w_als, w_pop, w_genre = weights
    out = {}
    log_max = math.log1p(max(max_pop, 2))
    for uid, items in candidates.items():
        if not items:
            continue
        scores = [s for _, s in items]
        lo, hi = min(scores), max(scores)
        span = (hi - lo) or 1.0
        prof = profiles.get(uid, {})
        ranked = []
        for mid, als_score in items:
            norm = 1.0 if hi == lo else (als_score - lo) / span
            pop = popularity.get(mid, 1)
            pop_prior = math.log1p(pop) / log_max
            genre_sim = sum(prof.get(g, 0.0) for g in movie_genres.get(mid, ()))
            hybrid = w_als * norm + w_pop * pop_prior + w_genre * genre_sim
            ranked.append((mid, hybrid, als_score, genre_sim, pop))
        ranked.sort(key=lambda x: x[1], reverse=True)
        out[uid] = ranked[:KEEP_K]
    return out


def evaluate(recs, relevant, popularity, total_interactions, n_items, k=TOP_K):
    """Top-K 指标：Precision / Recall / NDCG / Novelty / Coverage / 平均热门度分位。"""
    # 热门度分位：1 = 最热门，0 = 最冷门
    ordered = sorted(popularity.items(), key=lambda x: x[1], reverse=True)
    n_pop = max(len(ordered), 1)
    pop_pct = {mid: 1.0 - i / n_pop for i, (mid, _) in enumerate(ordered)}

    precisions, recalls, ndcgs, novelties, pop_pcts = [], [], [], [], []
    recommended = set()
    n_users = 0

    for uid, items in recs.items():
        rel = relevant.get(uid)
        if not rel:
            continue
        n_users += 1
        ids = [mid for mid, *_ in items[:k]]
        recommended.update(ids)
        hits = [1 if mid in rel else 0 for mid in ids]

        precisions.append(sum(hits) / k)
        recalls.append(sum(hits) / len(rel))
        dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
        idcg = sum(1.0 / math.log2(i + 2) for i in range(min(len(rel), k)))
        ndcgs.append(dcg / idcg if idcg else 0.0)

        for mid in ids:
            p = max(popularity.get(mid, 1), 1) / max(total_interactions, 1)
            novelties.append(-math.log2(p))
            pop_pcts.append(pop_pct.get(mid, 0.5))

    def mean(xs):
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    return {
        "users_evaluated": n_users,
        "precision_at_10": mean(precisions),
        "recall_at_10": mean(recalls),
        "ndcg_at_10": mean(ndcgs),
        "novelty": mean(novelties),
        "coverage": round(len(recommended) / max(n_items, 1), 4),
        "avg_popularity_pct": mean(pop_pcts),
    }


def build_relevant(df):
    relevant = defaultdict(set)
    for row in df.select("userId", "movieId", "rating").toPandas().itertuples(index=False):
        if row.rating >= RELEVANT_THRESHOLD:
            relevant[int(row.userId)].add(int(row.movieId))
    return relevant


def main():
    parser = argparse.ArgumentParser(description="PySpark movie analytics + hybrid ALS")
    parser.add_argument("--input-dir", default="./data", help="Input dir (local or hdfs://)")
    parser.add_argument("--output-dir", default="./out", help="Local output dir")
    parser.add_argument("--top-min", type=int, default=50, help="Min ratings for Top movies")
    parser.add_argument("--tune", action="store_true", default=True,
                        help="Tune alpha/beta on validation split (default on)")
    args = parser.parse_args()

    started = time.time()
    os.makedirs(args.output_dir, exist_ok=True)
    spark = build_spark_session()
    spark.sparkContext.setLogLevel("WARN")

    movies, ratings, summary = load_and_clean(spark, args.input_dir)
    movies.cache()
    ratings.cache()

    overview = run_exploratory_analysis(spark, movies, ratings, args.output_dir, args.top_min)
    summary.update(overview)

    train, val, test = ratings.randomSplit([0.7, 0.1, 0.2], seed=42)
    train.cache()
    val.cache()
    test.cache()
    summary["split_rows"] = {
        "train": int(train.count()),
        "validation": int(val.count()),
        "test": int(test.count()),
    }

    movies_pd = movies.toPandas()
    movie_genres = {
        int(r.movieId): set(str(r.genres).split("|")) for r in movies_pd.itertuples(index=False)
    }
    title_map = {int(r.movieId): str(r.title) for r in movies_pd.itertuples(index=False)}
    train_pd = train.toPandas()

    popularity = train_pd["movieId"].value_counts().to_dict()
    popularity = {int(k): int(v) for k, v in popularity.items()}
    max_pop = max(popularity.values(), default=1)

    # ---------- 1) 在验证集上调混合重排权重 ----------
    model_val = fit_als(train)
    val_candidates = collect_candidates(spark, model_val, train_pd,
                                        movie_genres, popularity)
    profiles_val = compute_user_genre_profiles(train_pd, movie_genres)
    val_relevant = build_relevant(val)

    grid = []
    for w_pop in (2.0, 3.0, 4.0, 5.0, 6.0):
        for w_genre in (0.0, 1.0, 2.0, 3.0, 4.0):
            weights = (1.0, w_pop, w_genre)
            recs = rerank(val_candidates, profiles_val, movie_genres,
                          popularity, max_pop, weights)
            m = evaluate(recs, val_relevant, popularity, len(train_pd), len(movies_pd))
            grid.append({"w_als": 1.0, "w_pop": w_pop, "w_genre": w_genre, **m})

    # 以 NDCG@10 为主，NDCG 相同则选新颖度更高者
    best = max(grid, key=lambda r: (r["ndcg_at_10"], r["novelty"]))
    weights = (best["w_als"], best["w_pop"], best["w_genre"])
    grid.sort(key=lambda r: (r["ndcg_at_10"], r["novelty"]), reverse=True)

    # ---------- 2) 用 train + val 重新训练，在测试集上做最终对比 ----------
    train_full = train.unionByName(val)
    train_full.cache()
    model = fit_als(train_full)
    train_full_pd = train_full.toPandas()
    test_pd = test.toPandas()

    popularity_full = train_full_pd["movieId"].value_counts().to_dict()
    popularity_full = {int(k): int(v) for k, v in popularity_full.items()}
    max_pop_full = max(popularity_full.values(), default=1)

    profiles = compute_user_genre_profiles(train_full_pd, movie_genres)
    test_relevant = build_relevant(test)
    total_interactions = len(train_full_pd)

    candidates = collect_candidates(spark, model, train_full_pd,
                                    movie_genres, popularity_full)
    hybrid = rerank(candidates, profiles, movie_genres,
                    popularity_full, max_pop_full, weights)
    baseline = {
        uid: [(mid, score, score, 0.0, popularity_full.get(mid, 0))
              for mid, score in items]
        for uid, items in candidates.items()
    }

    top_pop = sorted(popularity_full.items(), key=lambda x: x[1], reverse=True)[:TOP_K]
    popular_recs = {uid: [(mid, 0.0, 0.0, 0.0, pop) for mid, pop in top_pop]
                    for uid in candidates}

    metrics_pop = evaluate(popular_recs, test_relevant, popularity_full,
                           total_interactions, len(movies_pd))
    metrics_base = evaluate(baseline, test_relevant, popularity_full,
                            total_interactions, len(movies_pd))
    metrics_hybrid = evaluate(hybrid, test_relevant, popularity_full,
                              total_interactions, len(movies_pd))

    # 评分预测精度（RMSE / MAE）
    predictions = model.transform(test)
    rmse = RegressionEvaluator(metricName="rmse", labelCol="rating",
                               predictionCol="prediction").evaluate(predictions)
    mae = RegressionEvaluator(metricName="mae", labelCol="rating",
                              predictionCol="prediction").evaluate(predictions)

    # ---------- 3) 导出推荐结果 ----------
    rows = []
    for uid, items in hybrid.items():
        for rank, (mid, h_score, als_score, genre_sim, pop) in enumerate(items[:TOP_K], 1):
            rows.append({
                "userId": uid,
                "rank": rank,
                "movieId": mid,
                "title": title_map.get(mid, f"Movie {mid}"),
                "genres": "|".join(sorted(movie_genres.get(mid, set()))),
                "als_score": round(als_score, 4),
                "genre_sim": round(genre_sim, 4),
                "hybrid_score": round(h_score, 4),
                "popularity": pop,
            })
    rec_df = pd.DataFrame(rows)
    rec_df.to_csv(os.path.join(args.output_dir, "user_recommendations.csv"), index=False)

    comparison = pd.DataFrame([
        {"model": "MostPopular", **metrics_pop},
        {"model": "ALS", **metrics_base},
        {"model": "Hybrid ALS", **metrics_hybrid},
    ])
    comparison.to_csv(os.path.join(args.output_dir, "model_comparison.csv"), index=False)

    elapsed = round(time.time() - started, 2)
    metrics = {
        "dataset_summary": summary,
        "evaluation": {
            "most_popular": metrics_pop,
            "baseline_als": metrics_base,
            "hybrid_als": metrics_hybrid,
            "als_rmse": round(float(rmse), 4),
            "als_mae": round(float(mae), 4),
        },
        "improvement": {
            "precision_delta": round(
                metrics_hybrid["precision_at_10"] - metrics_base["precision_at_10"], 4),
            "ndcg_delta": round(
                metrics_hybrid["ndcg_at_10"] - metrics_base["ndcg_at_10"], 4),
            "novelty_delta": round(
                metrics_hybrid["novelty"] - metrics_base["novelty"], 4),
            "coverage_delta": round(
                metrics_hybrid["coverage"] - metrics_base["coverage"], 4),
        },
        "hyperparameters": {
            "als_rank": 20,
            "als_maxIter": 12,
            "als_regParam": 0.08,
            "als_weight": best["w_als"],
            "popularity_weight": best["w_pop"],
            "genre_weight": best["w_genre"],
            "relevant_threshold": RELEVANT_THRESHOLD,
            "candidate_k": CANDIDATE_K,
            "keep_k": KEEP_K,
        },
        "validation_tuning": {
            "best": best,
            "top5": grid[:5],
            "grid_size": len(grid),
        },
        "runtime_seconds": elapsed,
    }
    with open(os.path.join(args.output_dir, "metrics_summary.json"), "w",
              encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)

    print("=== Spark pipeline finished in %.1fs ===" % elapsed)
    print(json.dumps({"dataset": summary,
                      "evaluation": metrics["evaluation"],
                      "improvement": metrics["improvement"],
                      "hyperparameters": metrics["hyperparameters"]},
                     indent=2, ensure_ascii=False))
    spark.stop()


if __name__ == "__main__":
    main()
