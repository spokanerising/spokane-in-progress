#!/usr/bin/env bash
# The data refresh: read the permit reports and uploaded agendas, check which
# reports are in, then build. "Refresh project data" (.github/workflows/build.yml)
# runs this, and runs it again from the newest main if saving collides with
# another commit (tools/save_refresh.sh, issue #79).
#
# The three report steps fail soft: the build still publishes without them.
# The build itself has to work, and has to pass its publish check.
# Everything is also written to refresh.log, which tools/refresh_alert.py
# reads to say what went wrong.
set -uo pipefail
export PYTHONUNBUFFERED=1   # keep the log in order
: > refresh.log

{
  python3 permit_reports.py || echo "::warning::Reading the permit reports failed. The build goes on without new report data."
  python3 agendas.py        || echo "::warning::Reading uploaded agendas for incentive contracts failed."
  python3 sepa.py           || echo "::warning::Reading uploaded SEPA checklists failed."
  python3 report_status.py  || echo "::warning::Checking which permit reports are in failed."
} 2>&1 | tee -a refresh.log

python3 build.py 2>&1 | tee -a refresh.log
status=$?
python3 evidence.py 2>&1 | tee -a refresh.log || echo "::warning::The Atlas's market evidence (evidence.py) failed; the last good file stays."
exit $status   # the build's own result decides the refresh
