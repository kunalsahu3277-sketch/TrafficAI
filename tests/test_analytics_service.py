import pytest

from backend.config import settings
from backend.services.analytics_service import TrafficAnalyticsService, intersect


@pytest.fixture
def svc():
    return TrafficAnalyticsService(frame_width=500, frame_height=500, speed_limit_kmh=30.0)


class TestIntersect:
    def test_crossing_segments(self):
        assert intersect((0, 0), (10, 10), (0, 10), (10, 0))

    def test_parallel_segments(self):
        assert not intersect((0, 0), (10, 0), (0, 5), (10, 5))

    def test_disjoint_segments(self):
        assert not intersect((0, 0), (1, 1), (5, 5), (6, 7))


class TestConflicts:
    def test_crossing_vehicle_and_pedestrian(self, svc):
        trajectories = {
            1: [(0, 0), (10, 10), (20, 20), (30, 30)],
            2: [(0, 30), (10, 20), (20, 10), (30, 0)],
        }
        out = svc.analyze_conflicts_and_ttc(trajectories, {1: "Car", 2: "Person"}, fps=30.0)
        assert out["total_conflicts"] == 1
        assert out["vehicle_pedestrian_conflicts"] == 1
        assert out["vehicle_vehicle_conflicts"] == 0
        assert out["pedestrian_pedestrian_conflicts"] == 0
        assert out["conflict_points_count"] == 1
        assert len(out["heatmap_5x5"]) == 25

    def test_classifies_vehicle_vehicle_and_ped_ped(self, svc):
        cross_a = [(0, 0), (10, 10), (20, 20), (30, 30)]
        cross_b = [(0, 30), (10, 20), (20, 10), (30, 0)]
        vv = svc.analyze_conflicts_and_ttc({1: cross_a, 2: cross_b}, {1: "Car", 2: "Truck"})
        pp = svc.analyze_conflicts_and_ttc({1: cross_a, 2: cross_b}, {1: "Person", 2: "pedestrian"})
        assert vv["vehicle_vehicle_conflicts"] == 1
        assert pp["pedestrian_pedestrian_conflicts"] == 1

    def test_far_apart_tracks_have_no_conflict(self, svc):
        trajectories = {
            1: [(0, 0), (1, 0), (2, 0), (3, 0)],
            2: [(400, 400), (401, 400), (402, 400), (403, 400)],
        }
        out = svc.analyze_conflicts_and_ttc(trajectories, {1: "Car", 2: "Car"})
        assert out["total_conflicts"] == 0

    def test_short_trajectories_are_ignored(self, svc):
        out = svc.analyze_conflicts_and_ttc({1: [(0, 0), (5, 5)], 2: [(0, 5), (5, 0)]}, {})
        assert out["total_conflicts"] == 0
        # With no usable pairs, min TTC falls back to the documented 3.2 s default.
        assert out["min_ttc_seconds"] == 3.2

    def test_threshold_defaults_and_overrides(self, svc):
        default = svc.analyze_conflicts_and_ttc({}, {})
        custom = svc.analyze_conflicts_and_ttc({}, {}, ttc_threshold=1.234)
        invalid = svc.analyze_conflicts_and_ttc({}, {}, ttc_threshold=-1)
        assert default["ttc_threshold_used"] == settings.TTC_CONFLICT_THRESHOLD_SEC
        assert custom["ttc_threshold_used"] == 1.23
        assert invalid["ttc_threshold_used"] == settings.TTC_CONFLICT_THRESHOLD_SEC

    def test_close_slow_tracks_count_as_proximity_conflict(self, svc):
        # Parallel (non-crossing) tracks 10 px apart closing slowly -> low TTC.
        trajectories = {
            1: [(100, 100), (101, 100), (102, 100), (103, 100)],
            2: [(130, 110), (125, 110), (120, 110), (113, 110)],
        }
        out = svc.analyze_conflicts_and_ttc(trajectories, {1: "Car", 2: "Car"}, fps=30.0, ttc_threshold=5.0)
        assert out["total_conflicts"] == 1
        assert 0.1 < out["min_ttc_seconds"] < 5.0


class TestHeatmap:
    def test_empty_input_returns_baseline_grid(self, svc):
        grid = svc.generate_5x5_heatmap([], {})
        assert len(grid) == 25
        assert grid[12] == 0.9  # centre cell of the ambient baseline

    def test_normalised_and_weighted_toward_conflicts(self, svc):
        grid = svc.generate_5x5_heatmap([(450, 450)], {1: [(50, 50)]})
        assert max(grid) == 1.0
        assert grid[24] == 1.0  # bottom-right cell holds the conflict
        assert grid[0] == pytest.approx(0.2 / 3.0, abs=0.01)
        assert all(0.0 <= v <= 1.0 for v in grid)

    def test_out_of_frame_points_are_clamped(self, svc):
        grid = svc.generate_5x5_heatmap([(-50, 9999)], {})
        assert grid[20] == 1.0  # clamped into bottom-left cell


class TestSafetyIndices:
    def test_core_formulae(self, svc):
        out = svc.calculate_safety_indices(
            avg_speed_kmh=20, max_speed_kmh=40, traffic_volume=100,
            pedestrian_volume=50, min_ttc=2.0, ped_wait_time=10,
        )
        assert out["SRI"] == round(20 / 30, 2)
        assert out["CRI"] == 20 * 100 / 2.0
        assert out["PRI"] == 50 * 10 / 2.0
        assert out["PEI"] == 50 * 100
        assert 0.0 <= out["PSI"] <= 100.0
        assert out["parameters"]["speed_limit"] == 30.0

    @pytest.mark.parametrize(
        "avg,expected",
        [(15, "SRI < 1"), (30, "SRI = 1"), (45, "SRI > 1")],
    )
    def test_sri_condition(self, svc, avg, expected):
        out = svc.calculate_safety_indices(avg, avg, 100, 10, 2.0)
        assert out["sri_condition"] == expected

    @pytest.mark.parametrize(
        "max_speed,psi,band",
        [
            (20, 67.2, "High concern"),       # steady speeds: vsn = 1
            (40, 92.8, "Critical concern"),   # max = 2x avg: vsn = 2
            (200, 100.0, "Critical concern"),  # PSI is capped at 100
        ],
    )
    def test_psi_score_and_band(self, svc, max_speed, psi, band):
        out = svc.calculate_safety_indices(20, max_speed, 100, 10, 2.0)
        assert out["PSI"] == psi
        assert out["psi_band"] == band

    def test_high_risk_thresholds(self, svc):
        out = svc.calculate_safety_indices(
            avg_speed_kmh=40, max_speed_kmh=40, traffic_volume=1000,
            pedestrian_volume=500, min_ttc=1.0, ped_wait_time=20,
        )
        assert out["cri_concern"] == "High / critical concern"  # 40000
        assert out["pri_concern"] == "High / critical concern"  # 10000
        assert out["pei_concern"] == "High / critical concern"  # 500000

    def test_low_risk_thresholds_and_input_clamping(self, svc):
        out = svc.calculate_safety_indices(0, 0, 0, 0, 0, 0)
        p = out["parameters"]
        assert p["spd_avg"] == 1.0 and p["tv_avg"] == 1 and p["pv_avg"] == 1
        assert p["ttc"] == 0.1 and p["wt_ped"] == 0.5
        assert out["cri_concern"] == "Lower / moderate concern"
        assert out["pri_concern"] == "Lower / moderate concern"
        assert out["pei_concern"] == "Lower / moderate concern"


class TestComposition:
    def test_empty_counts_returns_placeholder(self, svc):
        comp = svc.format_composition({})
        assert [c["count"] for c in comp] == [0, 0, 0, 0]
        assert sum(c["percent"] for c in comp) == 100

    def test_percentages_colours_and_sorting(self, svc):
        comp = svc.format_composition({"Car": 6, "Person": 3, "Rickshaw": 1})
        assert [c["name"] for c in comp] == ["Car", "Person", "Rickshaw"]
        assert [c["percent"] for c in comp] == [60.0, 30.0, 10.0]
        assert comp[0]["color"] == "#3b82f6"
        assert comp[2]["color"] == "#64748b"  # unknown class -> neutral colour
