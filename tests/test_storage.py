"""Windows sharing collisions must not lose the old canonical document."""
import pytest

from artificial_life import storage


@pytest.mark.parametrize("writer,value,expected", [
    (storage.atomic_write_json, {"new": True}, '{\n  "new": true\n}\n'),
    (storage.atomic_write_text, "new text", "new text"),
])
def test_transient_windows_reader_collision_is_retried(tmp_path, monkeypatch, writer, value, expected):
    target = tmp_path / "state"
    target.write_text("original", encoding="utf-8")
    real_replace = storage.os.replace
    attempts = []
    def replace(source, destination):
        attempts.append(1)
        if len(attempts) <= 2:
            assert target.read_text(encoding="utf-8") == "original"
            exc = PermissionError("reader denies delete sharing")
            exc.winerror = 32
            raise exc
        real_replace(source, destination)
    monkeypatch.setattr(storage.os, "replace", replace)
    monkeypatch.setattr(storage.time, "sleep", lambda delay: None)
    writer(target, value)
    assert target.read_text(encoding="utf-8") == expected
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("windows_error", [5, 32, 33, None])
def test_permanent_replace_failure_preserves_old_file(tmp_path, monkeypatch, windows_error):
    target = tmp_path / "state"
    target.write_text("original", encoding="utf-8")
    attempts = []
    def replace(*args):
        attempts.append(1)
        exc = PermissionError("permission denied")
        if windows_error is not None:
            exc.winerror = windows_error
        raise exc
    monkeypatch.setattr(storage.os, "replace", replace)
    monkeypatch.setattr(storage.time, "sleep", lambda delay: None)
    with pytest.raises(PermissionError):
        storage.atomic_write_json(target, {"new": True})
    assert target.read_text(encoding="utf-8") == "original"
    assert list(tmp_path.iterdir()) == [target]
    assert len(attempts) <= 8
    if windows_error is None:
        assert len(attempts) == 1
