# -*- coding: utf-8 -*-
"""生成 MovieLens 格式的模拟电影评分数据集。

真实 MovieLens 数据集体量较大且需要联网下载，本脚本生成一份结构完全兼容
（movies.csv / ratings.csv）的合成数据，便于在单机 WSL 集群上复现实验。
数据中同时注入了长尾流行度、用户类型偏好和评分偏置，使协同过滤与混合重排
都有可学习的信号。

用法：
    python data/generate_dataset.py                 # 默认 1000 部电影 / 2000 个用户
    python data/generate_dataset.py --movies 500 --users 800
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd

GENRES = [
    "Action", "Adventure", "Animation", "Comedy", "Crime", "Documentary",
    "Drama", "Fantasy", "Horror", "Mystery", "Romance", "Sci-Fi", "Thriller",
]

ADJECTIVES = [
    "Silent", "Crimson", "Golden", "Lost", "Midnight", "Endless",
    "Broken", "Electric", "Shadow", "Emerald", "Last", "Hidden",
    "Parallel", "Silver", "Furious", "Quantum", "Distant", "Winter",
]

NOUNS = [
    "Horizon", "Echo", "Voyage", "Protocol", "Garden", "Empire",
    "Memory", "Chronicle", "City", "Signal", "Legacy", "Dream",
    "Labyrinth", "Frontier", "Mirage", "Odyssey", "Code", "Dawn",
]


def generate_movies(num_movies: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for movie_id in range(1, num_movies + 1):
        adj = ADJECTIVES[rng.integers(0, len(ADJECTIVES))]
        noun = NOUNS[rng.integers(0, len(NOUNS))]
        year = int(rng.integers(1985, 2026))
        num_genres = int(rng.choice([1, 2, 3], p=[0.35, 0.45, 0.20]))
        chosen = sorted(rng.choice(GENRES, size=num_genres, replace=False).tolist())
        rows.append({
            "movieId": movie_id,
            "title": f"{adj} {noun} #{movie_id} ({year})",
            "genres": "|".join(chosen),
        })
    return pd.DataFrame(rows)


def generate_ratings(
    movies_df: pd.DataFrame,
    num_users: int,
    min_ratings: int,
    max_ratings: int,
    seed: int,
    days: int = 730,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed + 1)
    num_movies = len(movies_df)

    # 每部电影的潜在质量与长尾流行度（帕累托分布模拟二八定律）
    quality = rng.normal(loc=3.45, scale=0.55, size=num_movies)
    raw_pop = rng.pareto(a=1.6, size=num_movies) + 0.2
    movie_probs = raw_pop / raw_pop.sum()

    genre_sets = [set(g.split("|")) for g in movies_df["genres"]]
    movie_ids = movies_df["movieId"].to_numpy()

    end_ts = int(time.time())
    start_ts = end_ts - days * 24 * 3600
    rows = []

    for user_id in range(1, num_users + 1):
        fav = set(rng.choice(GENRES, size=int(rng.integers(2, 4)), replace=False))
        user_bias = float(rng.normal(0.0, 0.35))
        k = int(rng.integers(min_ratings, max_ratings + 1))

        weights = movie_probs.copy()
        for idx, gs in enumerate(genre_sets):
            if gs & fav:
                weights[idx] *= 2.4
        weights /= weights.sum()

        chosen = rng.choice(num_movies, size=k, replace=False, p=weights)
        for idx in chosen:
            bonus = 0.65 if (genre_sets[idx] & fav) else -0.15
            score = quality[idx] + user_bias + bonus + rng.normal(0, 0.45)
            rating = float(np.clip(np.round(score * 2) / 2, 0.5, 5.0))
            ts = start_ts + int(rng.integers(0, days * 24 * 3600))
            rows.append({
                "userId": user_id,
                "movieId": int(movie_ids[idx]),
                "rating": rating,
                "timestamp": ts,
            })

    ratings = pd.DataFrame(rows).sort_values(["userId", "timestamp"]).reset_index(drop=True)
    return ratings


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic MovieLens-style dataset")
    parser.add_argument("--movies", type=int, default=1000)
    parser.add_argument("--users", type=int, default=2000)
    parser.add_argument("--min-ratings", type=int, default=20)
    parser.add_argument("--max-ratings", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    movies = generate_movies(args.movies, args.seed)
    ratings = generate_ratings(
        movies, args.users, args.min_ratings, args.max_ratings, args.seed
    )

    movies.to_csv(os.path.join(here, "movies.csv"), index=False, encoding="utf-8")
    ratings.to_csv(os.path.join(here, "ratings.csv"), index=False, encoding="utf-8")

    stats = {
        "movies": int(len(movies)),
        "users": int(ratings["userId"].nunique()),
        "ratings": int(len(ratings)),
        "avg_ratings_per_user": round(float(len(ratings) / ratings["userId"].nunique()), 2),
        "avg_rating": round(float(ratings["rating"].mean()), 4),
        "min_timestamp": int(ratings["timestamp"].min()),
        "max_timestamp": int(ratings["timestamp"].max()),
        "seed": args.seed,
        "movies_param": args.movies,
        "users_param": args.users,
        "ratings_per_user_range": [args.min_ratings, args.max_ratings],
    }
    with open(os.path.join(here, "dataset_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)

    print(f"Generated {len(movies)} movies, {len(ratings)} ratings "
          f"from {stats['users']} users -> {here}")


if __name__ == "__main__":
    main()
