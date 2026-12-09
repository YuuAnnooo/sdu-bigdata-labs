#!/usr/bin/env bash
# 一键运行：启动 HDFS -> 上传数据 -> spark-submit 计算 -> 输出到 out/
set -euo pipefail
cd "$(dirname "$0")/.."

export HADOOP_HOME="${HADOOP_HOME:-$HOME/hadoop-3.3.6}"
export PATH="$HADOOP_HOME/bin:$HADOOP_HOME/sbin:$PATH"

# 1) 确保 HDFS 已启动（NameNode 未运行则拉起）
if ! jps | grep -q NameNode; then
  echo "[1/4] 启动 HDFS ..."
  start-dfs.sh
  sleep 3
else
  echo "[1/4] HDFS 已在运行"
fi

# 2) 上传数据到 HDFS
HDFS_DIR="/user/${USER}/lab5/input"
echo "[2/4] 上传数据到 $HDFS_DIR ..."
hdfs dfs -mkdir -p "$HDFS_DIR"
hdfs dfs -put -f data/movies.csv data/ratings.csv "$HDFS_DIR/"

# 3) Spark 计算（local[4]，输入走 HDFS，结果写本地 out/ 供界面读取）
echo "[3/4] spark-submit ..."
spark-submit --master local[4] --driver-memory 3g \
  src/spark_movie_analytics.py \
  --input-dir "hdfs://localhost:9000${HDFS_DIR}" \
  --output-dir out

# 4) 完成
echo "[4/4] 结果已写入 out/，启动界面：bash scripts/run_ui.sh"
