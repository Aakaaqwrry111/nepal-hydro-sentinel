#!/usr/bin/env bash
# Leak-fix deployment pipeline: retrain flood (rung D) -> parity test -> exports -> build -> alert tables.
# Usage (from repo root): bash ml/eval/run_leakfix_pipeline.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
export PYTHONDONTWRITEBYTECODE=1
PY="${PY:-python}"
step() { echo; echo "::step $1"; echo "========== $2"; }
echo "::steps Retrain flood model | Parity test | Offline fallback | Demo data | Timeline | Build dashboard | Alert tables"
echo "sha256 before:"; sha256sum ml/artifacts/*.joblib ml/artifacts/p95_discharge.json ml/artifacts/backtest.json

step 1 "retrain_flood_rungD.py"
(cd ml && $PY retrain_flood_rungD.py) || exit 1
(cd ml && $PY -c "from inference import Engine; e=Engine(); print('Engine loaded', e.loaded, sorted(e.art), {n: a.get('convention', 'original') for n, a in e.art.items()}); assert e.loaded and len(e.art) == 2") || exit 1

step 2 "eval/test_live_parity.py"
(cd ml && $PY eval/test_live_parity.py); echo "parity exit code: $?"

step 3 "make_fallback.py"
(cd ml && $PY make_fallback.py) || exit 1
step 4 "export_demo_data.py"
(cd ml && $PY export_demo_data.py) || exit 1
step 5 "export_timeline.py"
(cd ml && $PY export_timeline.py) || exit 1
step 6 "frontend/mockup/build.py"
$PY frontend/mockup/build.py || exit 1
step 7 "eval/alert_tables_rungD.py"
$PY ml/eval/alert_tables_rungD.py || exit 1

echo; echo "sha256 after:"; sha256sum ml/artifacts/*.joblib ml/artifacts/p95_discharge.json ml/artifacts/backtest.json
