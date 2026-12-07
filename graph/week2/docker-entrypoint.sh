#!/usr/bin/env sh
# A2-5 容器 entrypoint：等 Neo4j healthy 后自动 建 schema → 灌数 → 校验 → 出报告。
# 由 E 的 compose 引用；本机不直接用。
set -eu

WAIT_SECONDS="${NEO4J_WAIT_SECONDS:-180}"
ARGS="--wait ${WAIT_SECONDS} --report ${REPORT_PATH:-docs/graph_report.md} --log-dir ${LOG_DIR:-graph/logs}"
if [ "${INIT_RESET:-0}" = "1" ]; then
  ARGS="${ARGS} --reset"
fi

echo "[a2-init] python graph/init_graph.py ${ARGS}"
# shellcheck disable=SC2086
exec python graph/init_graph.py ${ARGS}
