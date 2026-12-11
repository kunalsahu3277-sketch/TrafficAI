import numpy as np
import pytest

from backend.config import settings
from backend.services.tracking_service import (
    CentroidTracker,
    TrafficTracker,
    auto_calibrate_ttc_threshold,
    auto_detect_counting_line,
)
from fakes import make_results


class TestAutoCalibrateTTC:
    @pytest.mark.parametrize(
        "speeds,expected",
        [([10, 15], 3.5), ([20, 30], 2.5), ([45, 50], 1.8), ([70, 80], 1.2)],
    )
    def test_speed_bands(self, speeds, expected):
        assert auto_calibrate_ttc_threshold(speeds) == expected

    def test_no_samples_uses_default(self):
        assert auto_calibrate_ttc_threshold([]) == settings.TTC_CONFLICT_THRESHOLD_SEC


def test_auto_detect_line_falls_back_for_unreadable_video(tmp_path):
    assert auto_detect_counting_line(str(tmp_path / "missing.mp4")) == settings.LINE_POSITION_RATIO


class TestCentroidTracker:
    def test_keeps_ids_for_nearby_boxes(self):
        t = CentroidTracker(max_dist=50)
        first = t.update(np.array([[0, 0, 10, 10], [200, 200, 210, 210]], dtype=float))
        second = t.update(np.array([[5, 5, 15, 15], [205, 205, 215, 215]], dtype=float))
        assert first == [1, 2]
        assert second == [1, 2]

    def test_new_id_when_box_jumps_too_far(self):
        t = CentroidTracker(max_dist=50)
        t.update(np.array([[0, 0, 10, 10]], dtype=float))
        assert t.update(np.array([[400, 400, 410, 410]], dtype=float)) == [2]

    def test_lost_tracks_are_dropped(self):
        t = CentroidTracker(max_lost=2)
        t.update(np.array([[0, 0, 10, 10]], dtype=float))
        for _ in range(3):
            t.update(np.zeros((0, 4)))
        assert t.tracks == {}


def _car_at(y, track_id=None, cls=1):
    row = (100, y - 10, 140, y + 10, 0.9, cls)
    return row + (track_id,) if track_id is not None else row


class TestTrafficTracker:
    def make(self, **kw):
        kw.setdefault("frame_width", 400)
        kw.setdefault("frame_height", 200)
        kw.setdefault("fps", 10.0)
        kw.setdefault("line_ratio", 0.5)  # line_y = 100
        return TrafficTracker(**kw)

    def test_invalid_line_ratio_uses_default(self):
        t = self.make(line_ratio=2.0)
        assert t.line_ratio == round(settings.LINE_POSITION_RATIO, 3)

    def test_counts_vehicle_crossing_line_inbound(self):
        t = self.make()
        t.process_frame(0, make_results([_car_at(80)]))
        out = t.process_frame(1, make_results([_car_at(120)]))
        assert t.counted_vehicles == {1}
        assert t.direction_counts == {"inbound": 1, "outbound": 0}
        assert t.class_counts == {"Car": 1}
        det = out["detections"][0]
        # 40 px in 0.1 s at 0.05 m/px = 20 m/s = 72 km/h
        assert det["speed_kmh"] == pytest.approx(72.0)
        assert det["class_name"] == "Car" and det["is_pedestrian"] is False

    def test_counts_pedestrian_outbound_once(self):
        t = self.make()
        t.process_frame(0, make_results([_car_at(110, cls=2)]))
        t.process_frame(1, make_results([_car_at(95, cls=2)]))
        t.process_frame(2, make_results([_car_at(85, cls=2)]))
        assert t.counted_pedestrians == {1}
        assert t.direction_counts["outbound"] == 1
        assert t.class_counts == {"Person": 1}

    def test_uses_tracker_ids_from_model_when_present(self):
        t = self.make()
        out = t.process_frame(0, make_results([_car_at(50, track_id=42)], with_ids=True))
        assert out["detections"][0]["track_id"] == 42

    def test_scales_boxes_back_to_original_resolution(self):
        t = self.make()
        out = t.process_frame(0, make_results([(10, 10, 20, 20, 0.9, 1)]), scale_x=2.0, scale_y=3.0)
        assert out["detections"][0]["bbox"] == [20, 30, 40, 60]

    def test_empty_frame(self):
        t = self.make()
        out = t.process_frame(0, make_results([]))
        assert out["detections"] == [] and out["active_tracks"] == 0
        assert t.active_tracks_per_frame == [0]

    def test_summary_after_crossings(self):
        t = self.make(speed_limit_kmh=50.0)
        t.process_frame(0, make_results([_car_at(80)]))
        t.process_frame(1, make_results([_car_at(120)]))
        s = t.get_summary()
        assert s["vehicle_count"] == 1 and s["pedestrian_count"] == 0
        assert s["avg_speed_kmh"] == 72.0 and s["max_speed_kmh"] == 72.0
        assert s["speed_violations"] == 1 and s["speed_compliance_rate"] == 0.0
        assert s["avg_walk_speed_mps"] == 1.2  # documented default with no pedestrians

    def test_summary_falls_back_when_nothing_crosses(self):
        t = self.make()
        # Car moves 2 px/frame well above the line: never crosses.
        for i in range(5):
            t.process_frame(i, make_results([(100 + 2 * i, 10, 140 + 2 * i, 30, 0.9, 1)]))
        s = t.get_summary()
        assert s["vehicle_count"] == 1
        assert s["class_counts"] == {"Car": 1}
        assert s["avg_speed_kmh"] == pytest.approx(3.6)
