# bigdata-lab5：电影数据分析与混合推荐系统

山东大学 计算机科学与技术学院《大数据管理与分析》课程 **实验五（数据分析系统的设计与实现）**。

系统以 **Hadoop HDFS + Apache Spark (PySpark/MLlib)** 为平台，对 MovieLens 格式的电影评分数据完成
离线统计分析、ALS 协同过滤训练与改进型混合重排，并通过 **Streamlit** 提供图形化交互界面。

> GitHub 仓库：<https://github.com/YuuAnnooo/sdu-bigdata-labs>（本实验位于 `bigdata-lab5/`）

## 目录

| 路径 | 说明 |
| --- | --- |
| `data/generate_dataset.py` | 生成 MovieLens 格式的合成数据（默认 1000 部电影 / 2000 用户 / 12 万条评分） |
| `data/movies.csv`、`data/ratings.csv` | 数据集 |
| `data/dataset_stats.json` | 数据规模统计 |
| `src/spark_movie_analytics.py` | Spark SQL 分析 + ALS 训练 + 混合重排 + 离线评估 |
| `src/app.py` | Streamlit 可视化大屏与交互式推荐查询 |
| `scripts/run_hdfs.sh` | 一键：启动 HDFS → 上传数据 → `spark-submit` |
| `scripts/run_local.sh` | 不依赖 HDFS 的本地运行 |
| `scripts/run_ui.sh` | 启动 Streamlit 界面 |
| `out/` | 分析结果 CSV、推荐列表、评估指标 JSON |
| `tools/make_figures.py` | 由 `out/` 生成报告用图表 |

## 数据集

使用 GroupLens 公开的 **MovieLens ml-latest-small**（Harper & Konstan, ACM TiiS 2015，DOI [10.1145/2827872](https://doi.org/10.1145/2827872)）：
610 个用户对 9 742 部电影的 **100 836 条评分**（0.5~5.0，时间跨度 1996-03 ~ 2018-09），
稀疏度约 1.70%。`data/movies.csv`、`data/ratings.csv` 与官方发布格式一致，无需任何转换。

> 无外网环境可运行 `python data/generate_dataset.py` 生成结构兼容的合成数据作为替代；
> 仓库内提交的是真实 MovieLens 数据，便于与公开基线对比。

## 算法与改进

### 1. Spark SQL 离线分析

`run_exploratory_analysis()` 用 DataFrame API 与 Spark SQL 完成：

- 数据概览：评分总数、用户数、电影数、全局均分、月份跨度；
- 评分分布：0.5~5.0 共 10 档的计数；
- 热门电影 Top 20（评分次数 ≥ 50）；
- 类型统计：`explode(split(genres, "\|"))` 后按类型聚合评分次数、均分、电影数；
- 用户活跃度与月度评分趋势。

### 2. 基线：ALS 协同过滤

把用户-电影评分矩阵分解为 `R ≈ U Vᵀ`，最小化

```
min Σ_{(u,i)∈Ω} (r_ui - u_uᵀ v_i)² + λ(||U||² + ||V||²)
```

用 Spark MLlib 的交替最小二乘求解（rank=20，regParam=0.08，maxIter=12，nonnegative）。
训练集/验证集/测试集按 7:1:2 随机划分；验证集只用于选择混合重排的三路权重，最终模型在
train+val 上重新训练，测试集只参与最后一次评估。

### 3. 改进：流行度校准 + 类型偏好混合重排

ALS 的目标是最小化评分误差，它给出的 Top-N 往往偏向“预测分虚高但曝光很少”的长尾电影；
而测试集中的正反馈记录本身服从流行度分布。因此只按预测评分排序，Top-N 命中率反而不如
“全局最热 10 部”。本实验在候选池上做二次重排：

```
als_norm   = (als_score - min) / (max - min)                  # 用户内归一化
pop_prior  = log(1 + pop_i) / log(1 + max_pop)                # 对数流行度先验
genre_sim  = Σ_{g ∈ genres(i)} profile_u[g]                   # 用户高分类型偏好（归一化）
hybrid     = w_als · als_norm + w_pop · pop_prior + w_genre · genre_sim
```

其中 `profile_u[g]` 由训练集中该用户评分 ≥ 4 的记录按 `(rating - 3.5)` 加权并归一化得到。
候选池 = `recommendForAllUsers(100)` 的 ALS 结果 ∪ 全局热门 Top 100，并过滤训练集中已看过的
电影与评分次数 < 5 的冷门电影；这样重排模型可以在“个性化长尾”和“大众热门”之间选择。

三组权重都归一化到同一量纲，在独立验证集上做 5×5 网格搜索（`w_als` 固定为 1，
`w_pop ∈ {2,3,4,5,6}`，`w_genre ∈ {0,1,2,3,4}`），以 NDCG@10 为主、Novelty 为辅选优。
为避免退化成纯热门推荐，流行度权重上限设为 6。

### 4. 评估指标

- **Precision@10 / Recall@10 / NDCG@10**：测试集中评分 ≥ 4 的记录视为正反馈；
- **Novelty**：`-log2(pop_i / N)` 的均值，衡量推荐结果的平均自信息（越大越长尾）；
- **Coverage**：推荐过的不同电影数 / 电影总数；
- **平均热门度分位**：推荐电影在训练集流行度排名中的平均分位（越小越偏向长尾）；
- 评分预测精度：RMSE、MAE。

同时给出 **MostPopular**（全局最热 10 部）作为非个性化基线，用于说明协同过滤与混合重排的增益。

## 运行

环境：Ubuntu 24.04（WSL2）+ JDK 1.8 + Hadoop 3.3.6 + Spark 3.5.3 + Python 3.12。

```bash
pip install -r requirements.txt

# 方式一：HDFS 存储 + Spark local[4] 计算（推荐，脚本会自动启动 HDFS）
bash scripts/run_hdfs.sh

# 方式二：纯本地文件
bash scripts/run_local.sh

# 启动可视化界面
bash scripts/run_ui.sh          # http://localhost:8501
```

提交到真正的 YARN 集群时，把 `--master` 换成 `yarn`、`--input-dir` 换成 HDFS 路径即可，
代码本身不需要修改。

## 结果

在 20% 测试集（正反馈阈值 4.0，595 个有正反馈的用户）上：

| 模型 | Precision@10 | Recall@10 | NDCG@10 | Novelty/bits | Coverage | 平均热门度分位 |
| --- | --- | --- | --- | --- | --- | --- |
| MostPopular | 0.0657 | 0.0779 | 0.0883 | 8.56 | 0.10% | 0.9995 |
| ALS | 0.0252 | 0.0180 | 0.0282 | 12.31 | 8.50% | 0.8271 |
| **Hybrid ALS** | **0.0936** | **0.0673** | **0.1305** | 9.97 | 5.88% | 0.9739 |

混合重排相对基线 ALS 的 Precision@10 提升 **3.7 倍**、NDCG@10 提升 **4.6 倍**，
同时 Precision/NDCG 均超过 MostPopular，覆盖率是 MostPopular 的 **58 倍**，新颖度也更高。
ALS 的 RMSE = 0.8838、MAE = 0.6801。

`out/` 内容：

```
out/
├── metrics_summary.json        # 数据概览 + 三组模型指标 + 验证集调参记录
├── model_comparison.csv        # MostPopular / ALS / Hybrid 对比表
├── rating_distribution.csv
├── top_movies.csv
├── genre_stats.csv
├── user_activity.csv
├── monthly_activity.csv
└── user_recommendations.csv    # 每个用户的 Top-10 混合推荐及分数拆解
```

具体指标见 `out/metrics_summary.json` 与实验报告。
