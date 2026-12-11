"""
Frontend / backend parity: the safety indices computed by frontend/src/utils/calculations.js
(Dashboard, Safety, Reports) must equal backend/services/analytics_service.calculate_safety_indices
for the same inputs. Runs the real JS module under Node.js. Skipped if node is not installed.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.analytics_service import PSI_WEIGHTS, calculate_safety_indices  # noqa: E402

CASES = [
    # spd_avg, spd_max, limit, tv_avg, tv_peak, pv_avg, pv_peak, ttc, wt
    (31.8, 41.2, 30, 406, 520, 214, 300, 2.9, 18.6),
    (15.5, 22.1, 30, 1210.4, 1680.0, 96.2, 240.0, 0.42, 6.3),
    (12.2, 18.0, 30, 2880, 3600, 1440, 2400, None, 4.0),   # no conflict observed
    (45.0, 60.0, 40, 100, 400, 10, 50, 0.05, 30),           # TTC below floor -> 0.1 s
    (0, 0, 30, 0, 0, 0, 0, None, 0),                        # empty video
    (20.0, 20.0, 30, 300, 300, 50, 50, 1.0, 10),            # flat flows -> ratios 1
]

JS = r"""
import { calculateIndices } from '%s';
const cases = JSON.parse(process.argv[2]);
const weights = JSON.parse(process.argv[3]);
const out = cases.map(c => {
  const r = calculateIndices({ basis: 'avg', spdAvg: c[0], spdMax: c[1], limit: c[2], tvAvg: c[3], tvMax: c[4],
    pvAvg: c[5], pvMax: c[6], ttc: c[7], wtPed: c[8], ttcN: 0.3, wtN: 0.3, weights,
    thresholds: { cri: 4000, pri: 1500, pei: 100000 } });
  return r.ok ? { PSI: r.PSI, PSI_raw: r.rawPSI, SRI: r.SRI, CRI: r.CRI, PRI: r.PRI, PEI: r.PEI } : { error: r.message };
});
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_frontend_matches_backend(tmp_path):
    calc = (ROOT / "frontend" / "src" / "utils" / "calculations.js").resolve().as_uri()
    script = tmp_path / "parity.mjs"
    script.write_text(JS % calc, encoding="utf-8")
    proc = subprocess.run(["node", str(script), json.dumps(CASES), json.dumps(PSI_WEIGHTS)],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    js = json.loads(proc.stdout)

    for case, fe in zip(CASES, js):
        be = calculate_safety_indices(*case, ttc_n=0.3, wt_n=0.3)
        assert "error" not in fe, (case, fe)
        # backend rounds: PSI 1 dp, SRI 3 dp, CRI/PRI/PEI 1 dp
        assert fe["PSI"] == pytest.approx(be["PSI"], abs=0.05), case
        assert fe["PSI_raw"] == pytest.approx(be["PSI_raw"], abs=0.005), case
        assert fe["SRI"] == pytest.approx(be["SRI"], abs=0.0005), case
        assert fe["CRI"] == pytest.approx(be["CRI"], abs=0.05), case
        assert fe["PRI"] == pytest.approx(be["PRI"], abs=0.05), case
        assert fe["PEI"] == pytest.approx(be["PEI"], abs=0.05), case


def test_hand_computed_case():
    """Independent hand calculation of case 1 (no code reuse)."""
    be = calculate_safety_indices(31.8, 41.2, 30, 406, 520, 214, 300, 2.9, 18.6, ttc_n=0.3, wt_n=0.3)
    vsn, tvn, pvn = 41.2 / 31.8, 520 / 406, 300 / 214
    raw = 100 * (0.5028 * 0.3 + 0.2562 * vsn + 0.1394 * tvn + 0.0670 * pvn + 0.0348 * 0.3)
    assert be["PSI_raw"] == pytest.approx(raw, abs=0.01)          # 67.08
    assert be["SRI"] == pytest.approx(31.8 / 30, abs=0.001)       # 1.06
    assert be["CRI"] == pytest.approx(31.8 * 406 / 2.9, abs=0.1)  # 4452.0
    assert be["PRI"] == pytest.approx(214 * 18.6 / 2.9, abs=0.1)  # 1372.6
    assert be["PEI"] == pytest.approx(214 * 406, abs=0.1)         # 86884
