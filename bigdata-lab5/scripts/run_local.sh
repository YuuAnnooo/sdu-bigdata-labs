#!/usr/bin/env bash
# 不依赖 HDFS 的本地运行方式（输入输出均为本地文件）
set -euo pipefail
cd "$(dirname "$0")/.."
spark-submit --master local[4] --driver-memory 3g \
  src/spark_movie_analytics.py \
  --input-dir ./data --output-dir ./out
