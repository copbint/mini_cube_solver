from src.calib import Calib, PATH


def test_saving_roi_preserves_comments_and_writes_one_line_per_point(tmp_path):
    path = tmp_path / "calib.yaml"
    original = "# 相机标定\n\n" + PATH.read_text(encoding="utf-8")
    path.write_bytes(original.replace("\n", "\r\n").encode("utf-8"))
    calib = Calib.load(path)
    calib.camera.roi = [[x + 1, y + 2] for x, y in calib.camera.roi]
    calib.save(path)

    expected_points = [f"    - [{x}, {y}]" for x, y in calib.camera.roi]
    expected = original.splitlines()
    start = next(i for i, line in enumerate(expected) if line.startswith("  roi:")) + 1
    expected[start:start + 9] = expected_points
    saved = path.read_bytes()
    assert saved.decode("utf-8") == "\n".join(expected) + "\n"
    Calib.load(path).save(path)
    assert path.read_bytes() == saved
