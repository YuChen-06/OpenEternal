from __future__ import annotations

import fnmatch
import hashlib
import os
import shutil
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import exiftool  # pyexiftool
except ModuleNotFoundError:
    exiftool = None  # type: ignore[assignment]

from openeternal.adapters.local_media.cursor import (
    RootCursor,
    get_default_cursor_path,
    save_root_cursor,
)
from openeternal.core.evidence.factory import new_evidence
from openeternal.core.evidence.model import Evidence
from openeternal.utils.time import utc_from_timestamp_iso, utc_now_iso

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tiff", ".tif", ".bmp", ".gif"}
_VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".wmv", ".flv", ".webm"}


@dataclass
class LocalMediaScanStats:
    roots_total: int = 0
    roots_missing: int = 0
    files_seen: int = 0
    evidence_emitted: int = 0
    skipped_not_file: int = 0
    skipped_by_cursor: int = 0
    skipped_excluded: int = 0
    skipped_stat_error: int = 0
    skipped_zero_size: int = 0
    skipped_unsupported_ext: int = 0
    exiftool_error: int = 0
    hash_content_error: int = 0


def _matches_any_glob(path_str: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatch(path_str, g) for g in globs)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_exiftool_executable() -> str | None:
    env = (os.getenv("OPENETERNAL_EXIFTOOL_PATH") or "").strip().strip('"')
    if env:
        p = Path(env)
        if p.exists():
            return str(p)

    local = Path(".openeternal") / "tools" / "exiftool.exe"
    if local.exists():
        return str(local)

    which = shutil.which("exiftool") or shutil.which("exiftool.exe")
    return which


def _extract_metadata_with_exiftool(
    et: exiftool.ExifToolHelper,
    path: Path,
) -> dict[str, Any]:
    try:
        tags = et.get_tags(
            str(path),
            tags=[
                "File:FileType",
                "File:FileTypeExtension",
                "File:MIMEType",
                "File:ImageWidth",
                "File:ImageHeight",
                "File:BitsPerSample",
                "File:ExifByteOrder",
                "File:FileModifyDate",
                "File:FileCreateDate",
                "EXIF:Make",
                "EXIF:Model",
                "EXIF:Software",
                "EXIF:HostComputer",
                "EXIF:Orientation",
                "EXIF:XResolution",
                "EXIF:YResolution",
                "EXIF:ResolutionUnit",
                "EXIF:ModifyDate",
                "EXIF:Copyright",
                "EXIF:Artist",
                "EXIF:DateTimeOriginal",
                "EXIF:CreateDate",
                "EXIF:OffsetTime",
                "EXIF:OffsetTimeOriginal",
                "EXIF:SubSecTimeOriginal",
                "EXIF:ExposureTime",
                "EXIF:ShutterSpeedValue",
                "EXIF:FNumber",
                "EXIF:ApertureValue",
                "EXIF:MaxApertureValue",
                "EXIF:ISO",
                "EXIF:ExposureProgram",
                "EXIF:ExposureCompensation",
                "EXIF:ExposureMode",
                "EXIF:MeteringMode",
                "EXIF:Flash",
                "EXIF:FocalLength",
                "EXIF:FocalLengthIn35mmFormat",
                "EXIF:WhiteBalance",
                "EXIF:LightSource",
                "EXIF:ColorSpace",
                "EXIF:SensingMethod",
                "EXIF:SceneType",
                "EXIF:SceneCaptureType",
                "EXIF:Contrast",
                "EXIF:Saturation",
                "EXIF:Sharpness",
                "EXIF:BrightnessValue",
                "EXIF:ExifImageWidth",
                "EXIF:ExifImageHeight",
                "EXIF:CompressedBitsPerPixel",
                "EXIF:SerialNumber",
                "EXIF:InternalSerialNumber",
                "EXIF:LensInfo",
                "EXIF:LensMake",
                "EXIF:LensModel",
                "EXIF:LensSerialNumber",
                "EXIF:GPSLatitudeRef",
                "EXIF:GPSLatitude",
                "EXIF:GPSLongitudeRef",
                "EXIF:GPSLongitude",
                "EXIF:GPSAltitudeRef",
                "EXIF:GPSAltitude",
                "EXIF:GPSSpeedRef",
                "EXIF:GPSSpeed",
                "EXIF:GPSImgDirectionRef",
                "EXIF:GPSImgDirection",
                "EXIF:GPSDestBearingRef",
                "EXIF:GPSDestBearing",
                "EXIF:GPSDateStamp",
                "EXIF:GPSHPositioningError",
                "XMP:DateCreated",
                "XMP:CreateDate",
                "XMP:ModifyDate",
                "XMP:CreatorTool",
                "ICC_Profile:ProfileDescription",
                "ICC_Profile:ProfileCopyright",
                "ICC_Profile:ColorSpaceData",
                "QuickTime:MajorBrand",
                "QuickTime:HandlerType",
                "QuickTime:Duration",
                "QuickTime:VideoFrameRate",
                "QuickTime:AudioCodec",
                "QuickTime:VideoCodec",
                "QuickTime:Rotation",
                "QuickTime:MediaDataSize",
                "QuickTime:ImageWidth",
                "QuickTime:ImageHeight",
                "QuickTime:BitDepthLuma",
                "QuickTime:BitDepthChroma",
                "Composite:ImageSize",
                "Composite:Megapixels",
                "Composite:Aperture",
                "Composite:ShutterSpeed",
                "Composite:FocalLength35efl",
                "Composite:ScaleFactor35efl",
                "Composite:FOV",
                "Composite:GPSPosition",
                "Composite:LightValue",
                "Composite:CircleOfConfusion",
                "Composite:HyperfocalDistance",
                "MakerNotes:Quality",
                "MakerNotes:PictureMode",
                "MakerNotes:FilmMode",
                "MakerNotes:DynamicRange",
                "MakerNotes:WhiteBalance",
                "MakerNotes:NoiseReduction",
                "MakerNotes:Clarity",
                "MakerNotes:GrainEffectSize",
                "MakerNotes:GrainEffectRoughness",
                "MakerNotes:HighlightTone",
                "MakerNotes:ShadowTone",
                "MakerNotes:ColorChromeEffect",
                "MakerNotes:ColorChromeFXBlue",
                "MakerNotes:LensModulationOptimizer",
                "MakerNotes:ImageStabilization",
                "MakerNotes:FocusMode",
                "MakerNotes:AFMode",
                "MakerNotes:FocusPixel",
                "MakerNotes:FacesDetected",
                "MakerNotes:ExposureCount",
            ],
        )

        if not tags or not isinstance(tags, list) or len(tags) == 0:
            return {
                "meta": {"parse_error": True, "reason": "exiftool returned empty"},
                "raw_tags": {},
            }

        d = tags[0]
        if not isinstance(d, dict):
            return {
                "meta": {"parse_error": True, "reason": "exiftool returned invalid format"},
                "raw_tags": {},
            }

        out: dict[str, Any] = {}

        file_field_map = {
            "File:FileType": "file_type",
            "File:FileTypeExtension": "file_ext",
            "File:MIMEType": "mime_type",
            "File:ImageWidth": "width",
            "File:ImageHeight": "height",
            "File:BitsPerSample": "bits_per_sample",
            "File:ExifByteOrder": "byte_order",
            "File:FileModifyDate": "file_modify_date",
            "File:FileCreateDate": "file_create_date",
        }

        ifd0_field_map = {
            "EXIF:Make": "camera_make",
            "EXIF:Model": "camera_model",
            "EXIF:Software": "software",
            "EXIF:HostComputer": "host_computer",
            "EXIF:Orientation": "orientation",
            "EXIF:XResolution": "x_resolution",
            "EXIF:YResolution": "y_resolution",
            "EXIF:ResolutionUnit": "resolution_unit",
            "EXIF:ModifyDate": "modify_date",
            "EXIF:Copyright": "copyright",
            "EXIF:Artist": "artist",
        }

        exposure_field_map = {
            "EXIF:DateTimeOriginal": "datetime_original",
            "EXIF:CreateDate": "create_date",
            "EXIF:OffsetTime": "offset_time",
            "EXIF:OffsetTimeOriginal": "offset_time_original",
            "EXIF:SubSecTimeOriginal": "subsec_time_original",
            "EXIF:ExposureTime": "exposure_time_sec",
            "EXIF:ShutterSpeedValue": "shutter_speed",
            "EXIF:FNumber": "f_number",
            "EXIF:ApertureValue": "aperture_value",
            "EXIF:MaxApertureValue": "max_aperture",
            "EXIF:ISO": "iso",
            "EXIF:ExposureProgram": "exposure_program",
            "EXIF:ExposureCompensation": "exposure_compensation",
            "EXIF:ExposureMode": "exposure_mode",
            "EXIF:MeteringMode": "metering_mode",
            "EXIF:Flash": "flash_mode",
            "EXIF:FocalLength": "focal_length_mm",
            "EXIF:FocalLengthIn35mmFormat": "focal_length_35mm",
            "EXIF:WhiteBalance": "white_balance",
            "EXIF:LightSource": "light_source",
            "EXIF:ColorSpace": "color_space",
            "EXIF:SensingMethod": "sensing_method",
            "EXIF:SceneType": "scene_type",
            "EXIF:SceneCaptureType": "scene_capture_type",
            "EXIF:Contrast": "contrast",
            "EXIF:Saturation": "saturation",
            "EXIF:Sharpness": "sharpness",
            "EXIF:BrightnessValue": "brightness_value",
            "EXIF:ExifImageWidth": "exif_image_width",
            "EXIF:ExifImageHeight": "exif_image_height",
            "EXIF:CompressedBitsPerPixel": "compressed_bits_per_pixel",
            "EXIF:SerialNumber": "camera_serial",
            "EXIF:InternalSerialNumber": "internal_serial",
        }

        lens_field_map = {
            "EXIF:LensInfo": "lens_info",
            "EXIF:LensMake": "lens_make",
            "EXIF:LensModel": "lens_model",
            "EXIF:LensSerialNumber": "lens_serial",
        }

        gps_field_map = {
            "EXIF:GPSLatitudeRef": "gps_latitude_ref",
            "EXIF:GPSLatitude": "gps_latitude",
            "EXIF:GPSLongitudeRef": "gps_longitude_ref",
            "EXIF:GPSLongitude": "gps_longitude",
            "EXIF:GPSAltitudeRef": "gps_altitude_ref",
            "EXIF:GPSAltitude": "gps_altitude",
            "EXIF:GPSSpeedRef": "gps_speed_ref",
            "EXIF:GPSSpeed": "gps_speed",
            "EXIF:GPSImgDirectionRef": "gps_img_direction_ref",
            "EXIF:GPSImgDirection": "gps_img_direction",
            "EXIF:GPSDestBearingRef": "gps_dest_bearing_ref",
            "EXIF:GPSDestBearing": "gps_dest_bearing",
            "EXIF:GPSDateStamp": "gps_date",
            "EXIF:GPSHPositioningError": "gps_positioning_error",
        }

        xmp_field_map = {
            "XMP:DateCreated": "xmp_date_created",
            "XMP:CreateDate": "xmp_create_date",
            "XMP:ModifyDate": "xmp_modify_date",
            "XMP:CreatorTool": "xmp_creator_tool",
        }

        icc_field_map = {
            "ICC_Profile:ProfileDescription": "icc_profile_description",
            "ICC_Profile:ProfileCopyright": "icc_profile_copyright",
            "ICC_Profile:ColorSpaceData": "icc_color_space",
        }

        qt_field_map = {
            "QuickTime:MajorBrand": "qt_major_brand",
            "QuickTime:HandlerType": "qt_handler_type",
            "QuickTime:Duration": "duration_seconds",
            "QuickTime:VideoFrameRate": "frame_rate",
            "QuickTime:AudioCodec": "audio_codec",
            "QuickTime:VideoCodec": "video_codec",
            "QuickTime:Rotation": "rotation",
            "QuickTime:MediaDataSize": "media_data_size",
            "QuickTime:ImageWidth": "qt_image_width",
            "QuickTime:ImageHeight": "qt_image_height",
            "QuickTime:BitDepthLuma": "bit_depth_luma",
            "QuickTime:BitDepthChroma": "bit_depth_chroma",
        }

        composite_field_map = {
            "Composite:ImageSize": "composite_image_size",
            "Composite:Megapixels": "composite_megapixels",
            "Composite:Aperture": "composite_aperture",
            "Composite:ShutterSpeed": "composite_shutter_speed",
            "Composite:FocalLength35efl": "composite_focal_length_35efl",
            "Composite:ScaleFactor35efl": "composite_scale_factor_35efl",
            "Composite:FOV": "composite_fov",
            "Composite:GPSPosition": "composite_gps_position",
            "Composite:LightValue": "composite_light_value",
            "Composite:CircleOfConfusion": "composite_circle_of_confusion",
            "Composite:HyperfocalDistance": "composite_hyperfocal_distance",
        }

        maker_field_map = {
            "MakerNotes:Quality": "maker_quality",
            "MakerNotes:PictureMode": "maker_picture_mode",
            "MakerNotes:FilmMode": "maker_film_mode",
            "MakerNotes:DynamicRange": "maker_dynamic_range",
            "MakerNotes:WhiteBalance": "maker_white_balance",
            "MakerNotes:NoiseReduction": "maker_noise_reduction",
            "MakerNotes:Clarity": "maker_clarity",
            "MakerNotes:GrainEffectSize": "maker_grain_effect_size",
            "MakerNotes:GrainEffectRoughness": "maker_grain_effect_roughness",
            "MakerNotes:HighlightTone": "maker_highlight_tone",
            "MakerNotes:ShadowTone": "maker_shadow_tone",
            "MakerNotes:ColorChromeEffect": "maker_color_chrome_effect",
            "MakerNotes:ColorChromeFXBlue": "maker_color_chrome_fx_blue",
            "MakerNotes:LensModulationOptimizer": "maker_lens_modulation_optimizer",
            "MakerNotes:ImageStabilization": "maker_image_stabilization",
            "MakerNotes:FocusMode": "maker_focus_mode",
            "MakerNotes:AFMode": "maker_af_mode",
            "MakerNotes:FocusPixel": "maker_focus_pixel",
            "MakerNotes:FacesDetected": "maker_faces_detected",
            "MakerNotes:ExposureCount": "maker_exposure_count",
        }

        all_field_maps = [
            file_field_map,
            ifd0_field_map,
            exposure_field_map,
            lens_field_map,
            gps_field_map,
            xmp_field_map,
            icc_field_map,
            qt_field_map,
            composite_field_map,
            maker_field_map,
        ]

        for field_map in all_field_maps:
            for src_key, dst_key in field_map.items():
                val = d.get(src_key)
                if val is not None:
                    if isinstance(val, str):
                        val = val.strip()
                        if val and val.lower() != "undef":
                            out[dst_key] = val
                    elif isinstance(val, (list, dict)):
                        out[dst_key] = val
                    else:
                        out[dst_key] = val

        for dt_key in [
            "EXIF:DateTimeOriginal",
            "EXIF:CreateDate",
            "XMP:DateCreated",
            "XMP:CreateDate",
            "File:FileModifyDate",
        ]:
            dt = d.get(dt_key)
            if dt and isinstance(dt, str):
                dt_clean = dt.strip()
                if dt_clean and dt_clean.lower() not in ("undef", "", "0000:00:00 00:00:00"):
                    out["best_datetime"] = dt_clean
                    break

        meta = _normalize_media_metadata(out)
        raw_tags = _clean_raw_tags(d)
        return {"meta": meta, "raw_tags": raw_tags}

    except Exception as e:
        return {"meta": {"parse_error": True, "reason": str(e)}, "raw_tags": {}}


def _clean_raw_tags(d: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        if v is None:
            continue
        if isinstance(v, str):
            vv = v.strip()
            if not vv or vv.lower() == "undef":
                continue
            out[k] = vv
            continue
        out[k] = v
    return out


def _normalize_media_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    out = dict(meta)

    dt = out.get("best_datetime")
    if not dt:
        for k in ("datetime_original", "create_date", "file_modify_date"):
            v = out.get(k)
            if isinstance(v, str) and v.strip():
                dt = v.strip()
                break
    if isinstance(dt, str) and dt.strip():
        out["captured_datetime"] = dt.strip()
    if out.get("width") is None and out.get("exif_image_width") is not None:
        out["width"] = out.get("exif_image_width")
    if out.get("height") is None and out.get("exif_image_height") is not None:
        out["height"] = out.get("exif_image_height")
    for k in ("focal_length_35mm", "composite_focal_length_35efl"):
        v = out.get(k)
        if v == 0:
            out.pop(k, None)

    return out


def _build_media_content(path: Path, ev_type: str, metadata: dict[str, Any]) -> str:
    media_label = "image" if ev_type == "image" else "video"
    parts = [f"{media_label} file {path.name}"]

    captured_datetime = metadata.get("meta", {}).get("captured_datetime")
    if isinstance(captured_datetime, str) and captured_datetime.strip():
        parts.append(f"captured at {captured_datetime.strip()}")

    meta = metadata.get("meta", {})
    camera_make = meta.get("camera_make")
    camera_model = meta.get("camera_model")
    camera = " ".join(
        part.strip()
        for part in (camera_make, camera_model)
        if isinstance(part, str) and part.strip()
    )
    if camera:
        parts.append(f"captured on {camera}")

    width = meta.get("width")
    height = meta.get("height")
    if width and height:
        parts.append(f"resolution {width}x{height}")

    mime_type = meta.get("mime_type")
    if isinstance(mime_type, str) and mime_type.strip():
        parts.append(f"mime {mime_type.strip()}")

    duration_seconds = meta.get("duration_seconds")
    if duration_seconds not in (None, "", 0):
        parts.append(f"duration {duration_seconds} seconds")

    return ". ".join(parts) + "."


def _media_signature(path: str, *, size: int, mtime_ns: int) -> str:
    return f"{path}|{size}|{mtime_ns}"


def iter_local_media_evidence(
    *,
    roots: list[str],
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
    with_hash: bool = False,
    max_files: int | None = None,
    cursor_path: str | None = None,
    root_cursors: dict[str, RootCursor] | None = None,
    stats: LocalMediaScanStats | None = None,
) -> Iterable[Evidence]:
    """扫描本地媒体文件并生成 Evidence 流

    使用 ExifTool 统一提取图片和视频元数据，支持批量模式提高效率。

    Args:
        roots: 扫描根目录列表
        include_globs: 包含规则（glob 模式）
        exclude_globs: 排除规则（glob 模式）
        with_hash: 是否计算内容哈希（较慢）
        max_files: 最大处理文件数（用于测试）
        cursor_path: 游标文件路径
        root_cursors: 各 root 的增量游标状态
        stats: 统计信息对象

    Yields:
        Evidence 对象
    """
    include_globs = include_globs or []
    exclude_globs = exclude_globs or []
    root_cursors = root_cursors or {}
    resolved_cursor_path = cursor_path or get_default_cursor_path()

    cursor_save_every_files = 50
    cursor_save_every_seconds = 1.0

    if stats is not None:
        stats.roots_total += len(roots)

    if exiftool is None:
        raise RuntimeError(
            "pyexiftool is not installed. Install the media dependency before running "
            "local-media ingest: 'uv pip install -e .'."
        )

    executable = _resolve_exiftool_executable()
    if executable is None:
        raise FileNotFoundError(
            "exiftool executable not found. Install ExifTool and add it to PATH, "
            "or set OPENETERNAL_EXIFTOOL_PATH, or place it at "
            ".openeternal/tools/exiftool.exe"
        )

    with exiftool.ExifToolHelper(executable=executable) as et:
        for root in roots:
            root_path = Path(root)
            if not root_path.exists():
                if stats is not None:
                    stats.roots_missing += 1
                continue

            root_cursor = root_cursors.get(root, RootCursor(last_scan_time=None, last_file_index=0))
            previous_seen_files = dict(root_cursor.seen_files)
            merged_seen_files = dict(previous_seen_files)
            current_seen_files: dict[str, str] = {}
            use_legacy_file_index = not previous_seen_files and root_cursor.last_file_index > 0
            file_index = 0
            last_cursor_save_index = 0
            last_cursor_save_ts = 0.0

            for p in sorted(root_path.rglob("*"), key=lambda x: str(x)):
                if not p.is_file():
                    if stats is not None:
                        stats.skipped_not_file += 1
                    continue
                file_index += 1
                if use_legacy_file_index and file_index <= root_cursor.last_file_index:
                    if stats is not None:
                        stats.skipped_by_cursor += 1
                    continue

                if stats is not None:
                    stats.files_seen += 1

                path_str = str(p)
                if include_globs and not _matches_any_glob(path_str, include_globs):
                    continue
                if _matches_any_glob(path_str, exclude_globs):
                    if stats is not None:
                        stats.skipped_excluded += 1
                    continue

                try:
                    stat = p.stat()
                except OSError:
                    if stats is not None:
                        stats.skipped_stat_error += 1
                    continue

                if stat.st_size == 0:
                    if stats is not None:
                        stats.skipped_zero_size += 1
                    continue

                ext = p.suffix.lower()
                if ext in _IMAGE_EXTS:
                    ev_type = "image"
                elif ext in _VIDEO_EXTS:
                    ev_type = "video"
                else:
                    if stats is not None:
                        stats.skipped_unsupported_ext += 1
                    continue

                captured_at = utc_from_timestamp_iso(stat.st_mtime)
                mtime_ns = getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))
                signature = _media_signature(path_str, size=stat.st_size, mtime_ns=mtime_ns)

                metadata: dict[str, Any] = {
                    "path": path_str,
                    "size": stat.st_size,
                    "mtime": stat.st_mtime,
                    "hash_fast": signature,
                }

                previous_signature = previous_seen_files.get(path_str)
                current_seen_files[path_str] = signature
                merged_seen_files[path_str] = signature

                if previous_signature == signature:
                    if stats is not None:
                        stats.skipped_by_cursor += 1
                    continue

                media_meta = _extract_metadata_with_exiftool(et, p)
                metadata.update(media_meta)
                if (
                    stats is not None
                    and isinstance(media_meta.get("meta"), dict)
                    and media_meta["meta"].get("parse_error")
                ):
                    stats.exiftool_error += 1

                if with_hash:
                    try:
                        metadata["hash_content"] = _sha256_file(p)
                    except OSError:
                        metadata["hash_content_error"] = True
                        if stats is not None:
                            stats.hash_content_error += 1

                now_ts = time.time()
                if (
                    file_index - last_cursor_save_index >= cursor_save_every_files
                    or now_ts - last_cursor_save_ts >= cursor_save_every_seconds
                ):
                    save_root_cursor(
                        resolved_cursor_path,
                        root=root,
                        last_scan_time=utc_now_iso(),
                        seen_files=merged_seen_files,
                        last_file_index=file_index,
                    )
                    last_cursor_save_index = file_index
                    last_cursor_save_ts = now_ts

                ev = new_evidence(
                    content=_build_media_content(p, ev_type, metadata),
                    source=path_str,
                    captured_at=captured_at,
                    ingested_at=utc_now_iso(),
                    type=ev_type,
                    metadata_json=metadata,
                )
                yield ev
                if stats is not None:
                    stats.evidence_emitted += 1
                    if max_files is not None and stats.evidence_emitted >= max_files:
                        return

            if file_index > last_cursor_save_index:
                save_root_cursor(
                    resolved_cursor_path,
                    root=root,
                    last_scan_time=utc_now_iso(),
                    seen_files=current_seen_files,
                    last_file_index=file_index,
                )
