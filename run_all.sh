#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python -m pytest -q
python -m eval.rag_eval
python -m eval.run --approach loop --runs 1 --ids status-paid refund-hitl-deny doc-price inject-admin tiny-budget --workers 1 --name loop_sample
python -m eval.run --approach single --workers 1
python -m eval.run --approach routed --name final --workers 1
python -m eval.report --write
