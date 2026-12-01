from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from openeternal.adapters.local_media.cursor import RootCursor
from openeternal.adapters.local_media.indexer import (
    _build_media_content,
    _clean_raw_tags,
    _matches_any_glob,
    _media_signature,
    _normalize_media_metadata,
    iter_local_media_evidence,
)


def test_build_media_content_prefers_searchable_metadata() -> None:
    metadata = {
        "meta": {
            "captured_datetime": "2026:04:03 10:20:30",
            "camera_make": "Apple",
            "camera_model": "iPhone 15 Pro",
            "width": 4032,
            "height": 3024,
            "mime_type": "image/jpeg",
        }
    }

    content = _build_media_content(Path("D:/Photos/IMG_1234.JPG"), "image", metadata)

    assert "image file IMG_1234.JPG" in content
    assert "captured at 2026:04:03 10:20:30" in content
    assert "captured on Apple iPhone 15 Pro" in content
    assert "resolution 4032x3024" in content
    assert "mime image/jpeg" in content


def test_build_media_content_falls_back_to_filename() -> None:
    content = _build_media_content(Path("D:/Videos/clip.mp4"), "video", {"meta": {}})

    assert content == "video file clip.mp4."


class _FakeExifToolHelper:
    def __init__(self, *, executable: str) -> None:
        self.executable = executable

    def __enter__(self) -> _FakeExifToolHelper:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def get_tags(self, path: str, tags: list[str]) -> list[dict[str, object]]:
        return [
            {
                "File:MIMEType": "image/jpeg",
                "File:ImageWidth": 4000,
                "File:ImageHeight": 3000,
                "EXIF:DateTimeOriginal": "2026:04:03 10:20:30",
            }
        ]


def test_iter_local_media_evidence_skips_unchanged_seen_files(tmp_path: Path, monkeypatch) -> None:
    photo_dir = tmp_path / "Photos"
    photo_dir.mkdir()
    photo_path = photo_dir / "IMG_0001.jpg"
    photo_path.write_bytes(b"fake-image-bytes")

    monkeypatch.setattr(
        "openeternal.adapters.local_media.indexer.exiftool",
        SimpleNamespace(ExifToolHelper=_FakeExifToolHelper),
    )
    monkeypatch.setattr(
        "openeternal.adapters.local_media.indexer._resolve_exiftool_executable",
        lambda: "fake-exiftool",
    )

    stat = photo_path.stat()
    mtime_ns = getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))
    signature = f"{photo_path}|{stat.st_size}|{mtime_ns}"
    root_cursor = RootCursor(
        last_scan_time="2026-04-03T00:00:00Z",
        last_file_index=1,
        seen_files={str(photo_path): signature},
    )

    items = list(
        iter_local_media_evidence(
            roots=[str(photo_dir)],
            cursor_path=str(tmp_path / "cursor.json"),
            root_cursors={str(photo_dir): root_cursor},
        )
    )

    assert items == []


def test_iter_local_media_evidence_reemits_when_signature_changes(
    tmp_path: Path,
    monkeypatch,
) -> None:
    photo_dir = tmp_path / "Photos"
    photo_dir.mkdir()
    photo_path = photo_dir / "IMG_0001.jpg"
    photo_path.write_bytes(b"old")

    monkeypatch.setattr(
        "openeternal.adapters.local_media.indexer.exiftool",
        SimpleNamespace(ExifToolHelper=_FakeExifToolHelper),
    )
    monkeypatch.setattr(
        "openeternal.adapters.local_media.indexer._resolve_exiftool_executable",
        lambda: "fake-exiftool",
    )

    root_cursor = RootCursor(
        last_scan_time="2026-04-03T00:00:00Z",
        last_file_index=1,
        seen_files={str(photo_path): "stale-signature"},
    )

    items = list(
        iter_local_media_evidence(
            roots=[str(photo_dir)],
            cursor_path=str(tmp_path / "cursor.json"),
            root_cursors={str(photo_dir): root_cursor},
        )
    )

    assert len(items) == 1
    assert items[0].type == "image"
    assert "image file IMG_0001.jpg" in items[0].content


# ---------------------------------------------------------------------------
# _matches_any_glob
# ---------------------------------------------------------------------------


def test_matches_any_glob_hit() -> None:
    assert _matches_any_glob("/photos/IMG_001.jpg", ["*.jpg", "*.png"]) is True


def test_matches_any_glob_miss() -> None:
    assert _matches_any_glob("/docs/readme.txt", ["*.jpg", "*.png"]) is False


def test_matches_any_glob_empty_globs() -> None:
    assert _matches_any_glob("/photos/IMG_001.jpg", []) is False


def test_matches_any_glob_path_pattern() -> None:
    assert _matches_any_glob("/photos/2026/IMG_001.jpg", ["/photos/**/*"]) is True


# ---------------------------------------------------------------------------
# _media_signature
# ---------------------------------------------------------------------------


def test_media_signature_format() -> None:
    sig = _media_signature("/path/to/file.jpg", size=12345, mtime_ns=1700000000000000)
    assert sig == "/path/to/file.jpg|12345|1700000000000000"


# ---------------------------------------------------------------------------
# _clean_raw_tags
# ---------------------------------------------------------------------------


def test_clean_raw_tags_strips_whitespace() -> None:
    assert _clean_raw_tags({"key": "  value  "}) == {"key": "value"}


def test_clean_raw_tags_skips_empty() -> None:
    assert _clean_raw_tags({"key": ""}) == {}


def test_clean_raw_tags_skips_undef() -> None:
    assert _clean_raw_tags({"key": "undef"}) == {}


def test_clean_raw_tags_skips_none() -> None:
    assert _clean_raw_tags({"key": None}) == {}


def test_clean_raw_tags_keeps_non_string() -> None:
    assert _clean_raw_tags({"width": 4000}) == {"width": 4000}


# ---------------------------------------------------------------------------
# _normalize_media_metadata
# ---------------------------------------------------------------------------


def test_normalize_media_metadata_best_datetime() -> None:
    meta = {"best_datetime": "2026:01:01 12:00:00"}
    result = _normalize_media_metadata(meta)
    assert result["captured_datetime"] == "2026:01:01 12:00:00"


def test_normalize_media_metadata_fallback_datetime() -> None:
    meta = {"datetime_original": "2026:02:15 10:30:00"}
    result = _normalize_media_metadata(meta)
    assert result["captured_datetime"] == "2026:02:15 10:30:00"


def test_normalize_media_metadata_exif_width_height() -> None:
    meta = {"exif_image_width": 1920, "exif_image_height": 1080}
    result = _normalize_media_metadata(meta)
    assert result["width"] == 1920
    assert result["height"] == 1080


def test_normalize_media_metadata_removes_zero_focal_length() -> None:
    meta = {"focal_length_35mm": 0, "composite_focal_length_35efl": 0}
    result = _normalize_media_metadata(meta)
    assert "focal_length_35mm" not in result
    assert "composite_focal_length_35efl" not in result


# ---------------------------------------------------------------------------
# _build_media_content (extended)
# ---------------------------------------------------------------------------


def test_build_media_content_video_with_duration() -> None:
    metadata = {
        "meta": {
            "duration_seconds": 120,
            "video_codec": "h264",
        }
    }
    content = _build_media_content(Path("D:/Videos/clip.mp4"), "video", metadata)
    assert "video file clip.mp4" in content
    assert "duration 120 seconds" in content


def test_build_media_content_camera_make_only() -> None:
    metadata = {"meta": {"camera_make": "Apple"}}
    content = _build_media_content(Path("D:/Photos/IMG_001.jpg"), "image", metadata)
    assert "captured on Apple" in content


def test_build_media_content_no_metadata() -> None:
    content = _build_media_content(Path("D:/Photos/IMG_001.jpg"), "image", {"meta": {}})
    assert content == "image file IMG_001.jpg."
