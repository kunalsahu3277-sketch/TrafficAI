"""
End-to-end API test: submits several videos at once, checks that every job
completes independently (no mixed results), that corrupt uploads are rejected
before queueing, and that the dashboard-facing fields are internally consistent.

Usage (server must be running on 127.0.0.1:8000):
    python tests/test_multi_video_api.py VIDEO_DIR [corrupt_file]
Each video may carry its own counting line via a sidecar JSON, otherwise a
horizontal line at 62 % height is used. Files named *rot90* get the equivalent
vertical line (x = 0.62).
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

URL = "http://127.0.0.1:8000"


def submit(path: Path):
    line = {"line_x1": 0, "line_y1": 0.62, "line_x2": 1, "line_y2": 0.62, "line_orientation": "horizontal"}
    if "rot90" in path.name:
        line = {"line_x1": 0.62, "line_y1": 0, "line_x2": 0.62, "line_y2": 1, "line_orientation": "vertical"}
    with open(path, "rb") as f:
        r = requests.post(f"{URL}/api/video/analyze", files={"file": (path.name, f, "video/mp4")},
                          data={"conf": 0.25, "ttc_threshold": 2.5, "volume_interval_sec": 15, **line}, timeout=600)
    return path.name, r.status_code, r.json()


def check_consistency(res):
    issues = []
    c, s = res["conflict_analytics"], res["safety_indices"]
    if sum(c["heatmap_counts_5x5"]) != c["total_conflicts"]:
        issues.append("heatmap counts != total conflicts")
    if c["total_conflicts"] and abs(sum(c["heatmap_share_5x5"]) - 100) > 0.5:
        issues.append("heatmap shares do not sum to 100")
    if c["total_conflicts"] != len(c["events"]):
        issues.append("event list length mismatch")
    if res["counts"]["total_vehicles"] != sum(res["counts"]["class_counts"].values()):
        issues.append("class counts do not sum to total vehicles")
    comp_total = sum(x["count"] for x in res["composition"] if x["supported"])
    if comp_total != res["counts"]["total_vehicles"]:
        issues.append("composition total != vehicle count")
    p = s["parameters"]
    if p["ttc"]:
        if abs(s["CRI"] - round(p["spd_avg"] * p["tv_avg"] / p["ttc"], 1)) > 1.0:
            issues.append("CRI formula mismatch")
    for k in ("vehicles", "pedestrians"):
        vv = res["volume_analytics"][k]
        if vv["peak_per_hour"] < vv["avg_per_hour"] - 0.1:
            issues.append(f"{k}: peak volume below average")
        if sum(iv["count"] for iv in vv["intervals"]) != vv["total"]:
            issues.append(f"{k}: interval counts do not sum to total")
    if not (0 <= s["PSI"] <= 100):
        issues.append("PSI out of range")
    return issues


def main():
    vdir = Path(sys.argv[1])
    videos = sorted(p for p in vdir.glob("v*.mp4"))
    corrupt = Path(sys.argv[2]) if len(sys.argv) > 2 else None

    if corrupt:
        with open(corrupt, "rb") as f:
            r = requests.post(f"{URL}/api/video/analyze", files={"file": (corrupt.name, f, "video/mp4")})
        print(f"corrupt upload -> HTTP {r.status_code}: {r.json().get('detail')}")
        assert r.status_code == 400
        r = requests.post(f"{URL}/api/video/analyze", files={"file": ("notes.txt", b"hello", "text/plain")})
        print(f"unsupported extension -> HTTP {r.status_code}: {r.json().get('detail')}")
        assert r.status_code == 400

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=len(videos)) as ex:
        subs = list(ex.map(submit, videos))
    jobs = {}
    for name, code, body in subs:
        assert code == 200, (name, body)
        jobs[body["job_id"]] = name
        print(f"submitted {name} -> {body['job_id']}")

    done = {}
    while len(done) < len(jobs):
        time.sleep(3)
        line = []
        for jid, name in jobs.items():
            if jid in done:
                continue
            st = requests.get(f"{URL}/api/jobs/{jid}").json()
            line.append(f"{name[:14]}:{st['status'][:4]} {st['progress']:.0f}%")
            if st["status"] in ("completed", "failed"):
                done[jid] = st
        print(" | ".join(line))
    print(f"all jobs finished in {time.time() - t0:.0f}s")

    summary = {}
    for jid, name in jobs.items():
        st = done[jid]
        assert st["status"] == "completed", (name, st.get("error_message"))
        res = requests.get(f"{URL}/api/jobs/{jid}/results").json()
        assert res["job_id"] == jid and res["filename"] == name, "results mixed between jobs!"
        issues = check_consistency(res)
        s, c = res["safety_indices"], res["conflict_analytics"]
        summary[name] = {
            "line": res["calibration"]["line"]["orientation"],
            "ground_model": res["calibration"]["ground_model"]["mode"],
            "vehicles_crossed": res["counts"]["total_vehicles"],
            "class_counts": res["counts"]["class_counts"],
            "directions": res["counts"]["direction_counts"],
            "pedestrians_unique": res["counts"]["total_pedestrians"],
            "avg_speed_kmh": res["speed_analytics"]["avg_speed_kmh"],
            "p85_kmh": res["speed_analytics"]["p85_speed_kmh"],
            "tv_avg_vph": res["volume_analytics"]["vehicles"]["avg_per_hour"],
            "tv_peak_vph": res["volume_analytics"]["vehicles"]["peak_per_hour"],
            "conflicts": c["total_conflicts"],
            "min_ttc": c["min_ttc_seconds"],
            "PSI": s["PSI"], "SRI": s["SRI"], "CRI": s["CRI"], "PRI": s["PRI"], "PEI": s["PEI"],
            "proc_s": res["processing_time_sec"],
            "consistency_issues": issues,
        }
        vr = requests.head(f"{URL}{res['annotated_video_url']}")
        assert vr.status_code == 200, "annotated video not served"
    print(json.dumps(summary, indent=1))
    assert all(not v["consistency_issues"] for v in summary.values())
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
