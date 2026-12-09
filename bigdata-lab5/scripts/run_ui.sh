#!/usr/bin/env bash
# 启动 Streamlit 可视化界面：http://localhost:8501
set -euo pipefail
cd "$(dirname "$0")/.."
streamlit run src/app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
