"""Bridge vntext.app_tasks to worker NDJSON protocol."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from vntext.app_tasks import (
    resolve_package_with_csv,
    resolve_package_with_manifest,
    run_cloud_repair_export_task,
    run_cloud_repair_import_task,
    run_external_translation_import_task,
    run_extract_task,
    run_patch_task,
    run_translate_ct2_task,
    run_translate_keys_ct2_task,
)
from vntext.app_workflow import has_translations
from vntext_worker.protocol import emit_complete, emit_error, emit_log, emit_progress


class WorkerCancelled(Exception):
    """Raised when host requests cancel during a long task."""

    # Lets the app layer classify host cancellation without importing the worker.
    is_task_cancellation = True


def _check_cancel(is_cancelled: Callable[[], bool]) -> None:
    if is_cancelled():
        raise WorkerCancelled()


def _make_callbacks(
    task_id: str,
    is_cancelled: Callable[[], bool],
):
    def progress(info: dict) -> None:
        _check_cancel(is_cancelled)
        eta = info.get("eta")
        emit_progress(
            task_id,
            done=int(info.get("done") or 0),
            total=int(info.get("total") or 0),
            step=str(info.get("step") or ""),
            item=str(info.get("item") or ""),
            eta=str(eta).strip() or None if eta is not None else None,
            overall=info.get("overall"),
        )

    def log(text: str, severity: str | None = None) -> None:
        emit_log(task_id, text, severity)

    def complete(payload: dict) -> None:
        extra: dict[str, Any] = {}
        for key in ("image_summary", "image_pending", "image_scan_pending", "operation_scope", "selected_total", "selected_done", "package_counts"):
            if key in payload:
                extra[key] = payload[key]
        if "complete" in payload:
            extra["complete"] = bool(payload.get("complete"))
            extra["pending"] = int(payload.get("pending") or 0)
            extra["review_only"] = int(payload.get("review_only") or 0)
            extra["blocked"] = int(payload.get("blocked") or 0)
            extra["translated"] = int(payload.get("translated") or 0)
        if "applied" in payload:
            extra["applied"] = int(payload.get("applied") or 0)
        if "copied_vi" in payload:
            extra["copied_vi"] = int(payload.get("copied_vi") or 0)
        if "human_review_required_count" in payload:
            value = payload.get("human_review_required_count")
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("human_review_required_count must be a non-negative integer")
            extra["human_review_required_count"] = value
        if "renpy_sdk_missing" in payload:
            extra["renpy_sdk_missing"] = bool(payload.get("renpy_sdk_missing"))
        if "pipeline_liveness" in payload:
            extra["pipeline_liveness"] = bool(payload.get("pipeline_liveness"))
        for key in (
            "diagnostic_path",
            "diagnostic_stage",
            "diagnostic_root_cause",
            "diagnostic_action",
            "diagnostic_status",
            "extract_status",
            "severity",
            "patch_scope",
            "patch_engine",
            "patch_delivery",
            "patch_payload_path",
            "patch_install_instructions",
            "translation_backup",
        ):
            if payload.get(key) not in (None, ""):
                extra[key] = str(payload[key])
        if payload.get("diagnostic_affected_count") is not None:
            value = payload.get("diagnostic_affected_count")
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("diagnostic_affected_count must be a non-negative integer")
            extra["diagnostic_affected_count"] = value
        emit_complete(
            task_id,
            ok=bool(payload.get("ok")),
            summary=str(payload.get("summary") or ""),
            error=str(payload.get("error") or ""),
            **extra,
        )

    return progress, log, complete


def _finish_cancelled(task_id: str) -> None:
    emit_log(task_id, "Đã hủy theo yêu cầu host.")
    emit_complete(task_id, ok=False, error="cancelled")


def run_analyze_worker(
    task_id: str,
    params: dict[str, Any],
    is_cancelled: Callable[[], bool],
) -> None:
    """Run the read-only Unity inventory through the stable worker boundary."""

    src = str(params.get("src") or "").strip()
    report_out = str(params.get("report_out") or params.get("out") or "").strip()
    if not src:
        emit_error(task_id, "Thiếu params.src (đường dẫn game)")
        emit_complete(task_id, ok=False, error="Thiếu params.src")
        return
    if is_cancelled():
        _finish_cancelled(task_id)
        return

    import json
    from vntext.renpy_adapter import find_nested_runtime
    try:
        nested = find_nested_runtime(src)
        if nested is not None:
            emit_complete(task_id, ok=False, error=f"Đây là thư mục chứa game. Hãy chọn thư mục game cụ thể, ví dụ: {nested}")
            return
    except OSError as exc:
        emit_complete(task_id, ok=False, error=f"Không thể kiểm tra thư mục game: {exc}")
        return

    from vntext.unity_analyzer import AnalyzerOptions, UnityAnalysisCancelled, analyze_unity_game

    import time as _time
    timings: dict[str, float] = {}
    clock = [_time.monotonic()]

    def lap(name: str) -> None:
        now = _time.monotonic()
        timings[name] = round(now - clock[0], 2)
        clock[0] = now

    # One honest percentage for the whole scan: inventory 0-80, engine 80-88, fonts/images 88-97, report 97-100.  The analyzer's own events keep
    # their step names and per-step done/total; "overall" carries the scan-wide percentage (the per-file hash phase alone made the bar run backwards).
    overall = [0]

    def stage(step: str, pct: int, item: str = "") -> None:
        overall[0] = max(overall[0], pct)
        emit_progress(task_id, done=pct, total=100, step=step, item=item, overall=overall[0])

    def analyzer_progress(info: dict[str, Any]) -> None:
        step = str(info.get("step") or "")
        total = int(info.get("total") or 0)
        done = int(info.get("done") or 0)
        if step == "unity_classify" and total > 0:
            overall[0] = max(overall[0], min(80, int(done * 80 / total)))
        emit_progress(task_id, done=done, total=total, step=step, item=str(info.get("item") or ""), overall=overall[0])

    try:
        options = AnalyzerOptions(
            include_sha256=bool(params.get("include_sha256", True)),
            probe_unity_objects=bool(params.get("probe_unity_objects", True)),
            max_unity_probe_bytes=int(params.get("max_unity_probe_bytes", 128 * 1024 * 1024)),
            sample_bytes=int(params.get("sample_bytes", 1024 * 1024)),
            candidate_limit=int(params.get("candidate_limit", 20)),
        )
        report = analyze_unity_game(
            src,
            options=options,
            progress_callback=analyzer_progress,
            is_cancelled=is_cancelled,
        )
        lap("inventory")
        if is_cancelled():
            _finish_cancelled(task_id)
            return
        # The engine is classified ONCE, here, and the app reads it from the report; it never re-walks the game folder on its own.
        stage("engine_detection", 82)
        from vntext.renpy_adapter import detect_engine
        detection = detect_engine(src)
        report["engine_detection"] = {"engine": detection.engine, "status": detection.status, "reason": detection.reason}
        lap("engine_detection")
        if is_cancelled():
            _finish_cancelled(task_id)
            return
        stage("asset_scan", 90)
        from vntext.renpy_asset_scan import scan_renpy_assets
        renpy_assets = scan_renpy_assets(src)     # Ren'Py game folders only: per-font / per-image status with reasons, shown by the Scan step
        if renpy_assets is not None:
            report["renpy_assets"] = renpy_assets
        lap("font_image_scan")
        stage("report_write", 97)
        report["timings_seconds"] = dict(timings)

        output_path = None
        if report_out:
            scan_root = Path(str(report.get("scan_root") or src)).resolve()
            output_path = Path(report_out).expanduser()
            if output_path.suffix.lower() != ".json":
                output_path = output_path / "unity_analysis.json"
            output_path = output_path.resolve()
            try:
                output_path.relative_to(scan_root)
            except ValueError:
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(
                    json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            else:
                raise ValueError("report_out phải nằm ngoài thư mục game đang phân tích")

        lap("write_report")
        emit_log(task_id, "Thời gian quét (giây): " + ", ".join(f"{key}={value}" for key, value in timings.items()))
        unity = report.get("unity") or {}
        summary = (
            f"Unity analyzer: {unity.get('status', 'NOT_DETECTED')}; "
            f"resources={report.get('summary', {}).get('resource_count', 0)}; "
            f"unknown={report.get('summary', {}).get('unknown_resources', 0)}; "
            f"scan_errors={report.get('summary', {}).get('scan_error_count', 0)}"
        )
        if output_path:
            summary += f"; report={output_path}"
        emit_log(task_id, summary)
        emit_complete(
            task_id,
            ok=bool(report.get("inventory_complete")),
            summary=summary,
            error="; ".join(str(item.get("error") or "") for item in report.get("scan_errors", [])),
        )
    except UnityAnalysisCancelled:
        _finish_cancelled(task_id)
    except Exception as exc:
        emit_error(task_id, str(exc))
        emit_complete(task_id, ok=False, error=str(exc))


def run_bug_report_worker(task_id: str, params: dict[str, Any], is_cancelled: Callable[[], bool]) -> None:
    """Anonymous bug-report bundle (structure, sizes, timings, sanitised log tail); see vntext/bug_report.py.  Nothing is uploaded."""
    src = str(params.get("src") or "").strip()
    out = str(params.get("out") or "").strip()
    if not src or not out or not Path(src).exists():
        emit_complete(task_id, ok=False, error="Hãy chọn game trước khi tạo gói báo lỗi.")
        return
    try:
        from vntext.bug_report import build_report
        emit_progress(task_id, done=0, total=1, step="Đang tạo gói báo lỗi ẩn danh")
        target = build_report(src, out, log_lines=[str(x) for x in (params.get("log_lines") or [])],
                              analysis_report=params.get("analysis_report") or None, extract_status=params.get("extract_status") or None,
                              app_version=str(params.get("app_version") or ""))
        from vntext.bug_report import describe_report
        emit_complete(task_id, ok=True, summary=f"Đã tạo gói báo lỗi ẩn danh: {target}\n{describe_report(target)}\nGói cũng được lưu tại {target} — bạn có thể đưa đường dẫn này cho người hỗ trợ.")
    except Exception as exc:  # noqa: BLE001 - report the cause, never crash the worker
        emit_complete(task_id, ok=False, error=f"Không tạo được gói báo lỗi: {exc}")


def run_extract_worker(
    task_id: str,
    params: dict[str, Any],
    is_cancelled: Callable[[], bool],
) -> None:
    src = str(params.get("src") or "").strip()
    out = str(params.get("out") or "").strip()
    mode = str(params.get("mode") or "deep").strip() or "deep"
    level = str(params.get("level") or "balanced").strip() or "balanced"
    # The desktop has one editable CSV. Review provenance remains in the manifest,
    # and patch/MT still enforce it rather than trusting editable CSV flags.
    separate_review = False
    renpy_sdk_path = str(params.get("renpy_sdk_path") or "").strip()
    renpy_sdk_action = str(params.get("renpy_sdk_action") or "auto").strip() or "auto"

    if not src:
        emit_error(task_id, "Thiếu params.src (đường dẫn game)")
        emit_complete(task_id, ok=False, error="Thiếu params.src")
        return
    if not out:
        emit_error(task_id, "Thiếu params.out (nơi lưu bản dịch)")
        emit_complete(task_id, ok=False, error="Thiếu params.out")
        return

    progress, log, complete = _make_callbacks(task_id, is_cancelled)
    log("Worker đã vào bước chuẩn bị tác vụ dịch.")
    try:
        run_extract_task(
            src,
            out,
            mode,
            level,
            separate_review,
            renpy_sdk_path=renpy_sdk_path,
            renpy_sdk_action=renpy_sdk_action,
            progress=progress,
            log=log,
            complete=complete,
            is_cancelled=is_cancelled,
        )
    except WorkerCancelled:
        _finish_cancelled(task_id)


def run_translate_worker(
    task_id: str,
    params: dict[str, Any],
    is_cancelled: Callable[[], bool],
) -> None:
    out = str(params.get("out") or "").strip()
    csv_raw = params.get("csv_path")
    model_dir = str(params.get("model_dir") or "").strip()
    model = str(params.get("model") or "ct2").strip().lower()
    overwrite = bool(params.get("overwrite", False))
    human_review_required = params.get("human_review_required") is True

    if model != "ct2":
        msg = f"Model dịch không được hỗ trợ: {model}; hiện chỉ có CT2/OPUS-MT."
        emit_error(task_id, msg)
        emit_complete(task_id, ok=False, error=msg)
        return

    if csv_raw:
        csv_path = Path(str(csv_raw))
        package_dir = csv_path.parent
    else:
        if not out:
            emit_error(task_id, "Thiếu params.out hoặc csv_path")
            emit_complete(task_id, ok=False, error="Thiếu params.out")
            return
        resolved = resolve_package_with_csv(out)
        if resolved is None:
            msg = "Không tìm thấy translation.csv trong nơi lưu bản dịch"
            emit_error(task_id, msg)
            emit_complete(task_id, ok=False, error=msg)
            return
        package_dir, csv_path = resolved

    progress, log, complete = _make_callbacks(task_id, is_cancelled)
    keys_raw = params.get("keys")
    keys = [str(k) for k in keys_raw if k] if isinstance(keys_raw, list) else []
    try:
        if keys:
            run_translate_keys_ct2_task(
                csv_path,
                package_dir,
                keys,
                model_dir=model_dir,
                selection_only=params.get("selection_only") is True,
                expected_csv_sha256=str(params.get("expected_csv_sha256") or "") or None,
                human_review_required=human_review_required,
                progress=progress,
                log=log,
                complete=complete,
                is_cancelled=is_cancelled,
            )
        else:
            log("Đang chuyển sang pipeline dịch và ghi trace tác vụ.")
            from vntext.image_batch import cached_image_report, translate_cached_images
            from vntext.package_io import read_csv_rows_file

            def with_images(payload: dict) -> dict:
                """Chain the cached OCR images (positive-only, no rescan) after the text step; the first honest failure wins."""
                if not ((payload.get('ok') or payload.get('pipeline_liveness')) and not is_cancelled()):
                    return payload
                try:
                    if cached_image_report(package_dir) is None:
                        return payload
                    images = translate_cached_images(package_dir, is_cancelled=is_cancelled, progress=progress)
                    detail = f"Ảnh: {images['translated']}/{images['total']} bản dịch nháp; {images['untranslated']} cần xem lại. {images['output']}"
                    log(detail)
                    payload['image_summary'] = detail
                    payload['image_pending'] = images['untranslated']
                    if images['cancelled']:
                        payload.update(ok=False, error='cancelled')
                except Exception as exc:
                    detail = 'Chưa dịch xong ảnh: ' + str(exc)
                    log(detail)
                    payload.update(image_summary=detail, image_pending=1)
                return payload

            try:
                text_rows = read_csv_rows_file(csv_path)[1]
            except Exception:
                text_rows = None
            if text_rows == [] and cached_image_report(package_dir) is not None:
                # An image-only package: there is no text for the text translator, so go straight to the images.
                log("Gói không có dòng text; dịch ảnh đã nhận diện.")
                complete(with_images({'ok': True, 'complete': True, 'summary': 'Không có text cần dịch.', 'pending': 0, 'review_only': 0, 'blocked': 0, 'translated': 0}))
                return
            terminal = []
            run_translate_ct2_task(
                csv_path,
                package_dir,
                overwrite,
                model_dir=model_dir,
                human_review_required=human_review_required,
                progress=progress,
                log=log,
                complete=terminal.append,
                is_cancelled=is_cancelled,
            )
            if terminal:
                complete(with_images(dict(terminal[-1])))
    except WorkerCancelled:
        _finish_cancelled(task_id)


def run_patch_worker(
    task_id: str,
    params: dict[str, Any],
    is_cancelled: Callable[[], bool],
) -> None:
    cloud_action = str(params.get("cloud_action") or "").strip().lower()
    if cloud_action in {"export", "import", "external_import"}:
        run_cloud_repair_worker(task_id, params, is_cancelled)
        return

    src = str(params.get("src") or "").strip()
    out = str(params.get("out") or "").strip()
    csv_raw = params.get("csv_path")
    manifest_raw = params.get("manifest_path")

    if not src:
        emit_error(task_id, "Thiếu params.src (đường dẫn game)")
        emit_complete(task_id, ok=False, error="Thiếu params.src")
        return
    if not out and not (csv_raw and manifest_raw):
        emit_error(task_id, "Thiếu params.out hoặc csv_path/manifest_path")
        emit_complete(task_id, ok=False, error="Thiếu params.out")
        return

    if csv_raw and manifest_raw:
        csv_path = Path(str(csv_raw))
        manifest_path = Path(str(manifest_raw))
        package_dir = csv_path.parent
        patch_out = out or str(package_dir / "Patch_Viet_Hoa")
        if Path(patch_out).resolve() == package_dir.resolve():
            patch_out = str(package_dir / "Patch_Viet_Hoa")
    else:
        resolved = resolve_package_with_manifest(out)
        if resolved is None:
            msg = "Không tìm thấy translation.csv + manifest.json trong nơi lưu bản dịch"
            emit_error(task_id, msg)
            emit_complete(task_id, ok=False, error=msg)
            return
        package_dir, csv_path, manifest_path = resolved
        patch_out = str(package_dir / "Patch_Viet_Hoa")

    if not has_translations(csv_path):
        msg = "translation.csv chưa có bản dịch — hãy dịch trước khi tạo bản Việt hóa"
        emit_error(task_id, msg)
        emit_complete(task_id, ok=False, error=msg)
        return

    progress, log, complete = _make_callbacks(task_id, is_cancelled)

    from vntext.patch_gate import audit_patch_package, format_preflight_log

    partial_override = params.get("partial_override") is True
    from vntext.patch_gate import partial_patch_override

    try:
        with partial_patch_override(partial_override):
            preflight = audit_patch_package(csv_path, manifest_path, game_root=src)
        # Rows omitted from the patch make the preflight a warning, decided here from the audit counts (not from the text).
        preflight_text = format_preflight_log(preflight)
        if int(preflight.get("blocked", 0) or 0) > 0:
            log(preflight_text, "warning")
        else:
            log(preflight_text)
        if preflight.get("eligible", 0) <= 0:
            msg = "Không có dòng đủ điều kiện để đưa vào bản Việt hóa sau kiểm tra chất lượng. Hãy dịch hoặc duyệt thêm dòng trong bản dịch rồi thử lại; không tạo bản Việt hóa rỗng."
            emit_error(task_id, msg)
            emit_complete(task_id, ok=False, error=msg)
            return
    except Exception as exc:
        msg = f"Kiểm tra bản Việt hóa thất bại: {exc}"
        emit_error(task_id, msg)
        emit_complete(task_id, ok=False, error=msg)
        return

    try:
        import uuid
        from vntext.image_text import _regular
        delivery_dir = _regular(patch_out)
        stage_root = Path(package_dir) / '.patch-build'
        build_dir = _regular(stage_root / uuid.uuid4().hex)
        def deliver(payload):
            if payload.get('ok') and not (build_dir / 'patch_manifest.json').is_file():
                # An engine without an installer manifest keeps the loose COPY_TO_GAME_ROOT delivery: hand the staged files over unchanged.
                import shutil
                try:
                    shutil.copytree(build_dir, delivery_dir, dirs_exist_ok=True)
                except OSError as exc:
                    payload = dict(payload)
                    payload.update(ok=False, complete=False, error=f'Chưa bàn giao được bản Việt hóa: {exc}')
                complete(payload)
                return
            if payload.get('ok'):
                try:
                    from vntext.patch_bundle import bundle_patch, verify_bundle
                    stub = build_dir / 'VNTextPatchInstaller.exe'
                    if not stub.is_file():
                        raise ValueError('Thiếu bộ cài tự chứa của bản Việt hóa; chưa thể bàn giao.')
                    executable = bundle_patch(stub, build_dir, delivery_dir / 'VNText-VietHoa.exe')
                    verify_bundle(executable)
                except Exception as exc:       # a failed hand-off is an error, never a half-written success
                    payload = dict(payload)
                    payload.update(ok=False, complete=False, error=f'Chưa tạo được installer Việt hóa: {exc}')
                    complete(payload)
                    return
                payload = dict(payload)
                payload.update(patch_payload_path=str(executable),
                    patch_install_instructions='Bấm “Cài trong VNText” để cài vào game. Muốn cài ở máy khác thì chép VNText-VietHoa.exe sang đó rồi mở.',
                    summary=f'Đã tạo installer Việt hóa: {executable}. Mở tệp này để cài hoặc gỡ bản Việt hóa.')
            complete(payload)
        run_patch_task(
            csv_path,
            manifest_path,
            src,
            patch_out,
            progress=progress,
            log=log,
            complete=deliver,
            # ``patch_out`` is already the worker's package-level
            # Patch_Viet_Hoa directory.  Pass it as an override so the
            # worker contract stays flat (COPY_TO_GAME_ROOT directly below
            # Patch_Viet_Hoa) instead of creating a versioned subdirectory
            # that callers and installers cannot find.
            replacement_font=str(params.get("replacement_font") or ""),
            font_scale=str(params.get("font_scale") or ""),
            image_overlay_spec=str(params.get("image_overlay_spec") or ""),
            patch_out_override=str(build_dir),
            enable_trace=True,
            partial_override=partial_override,
        )
    except WorkerCancelled:
        _finish_cancelled(task_id)
    finally:
        # The staged payload is consumed (bundled or abandoned); never leave a bulk copy behind.
        import shutil
        try:
            shutil.rmtree(build_dir, ignore_errors=True)
            if stage_root.is_dir() and not any(stage_root.iterdir()):
                stage_root.rmdir()
        except (OSError, NameError):
            pass


def run_cloud_repair_worker(
    task_id: str,
    params: dict[str, Any],
    is_cancelled: Callable[[], bool],
) -> None:
    """Run provider-neutral cloud repair through the additive v1 worker route."""

    action = str(params.get("cloud_action") or "").strip().lower()
    progress, log, complete = _make_callbacks(task_id, is_cancelled)
    if is_cancelled():
        _finish_cancelled(task_id)
        return

    if action == "export":
        package_dir = str(params.get("package_dir") or "").strip()
        output_zip = str(params.get("output_zip") or "").strip()
        if not package_dir or not output_zip:
            msg = "Thiếu package_dir hoặc output_zip cho Cloud Repair export"
            emit_error(task_id, msg)
            emit_complete(task_id, ok=False, error=msg)
            return
        try:
            run_cloud_repair_export_task(
                Path(package_dir),
                Path(output_zip),
                log=log,
                complete=complete,
            )
        except WorkerCancelled:
            _finish_cancelled(task_id)
        return

    if action == "import":
        package_zip = str(params.get("package_zip") or "").strip()
        result_csv = str(params.get("result_csv") or "").strip()
        output_csv = str(params.get("output_csv") or "").strip()
        if not package_zip or not result_csv or not output_csv:
            msg = "Thiếu package_zip, result_csv hoặc output_csv cho Cloud Repair import"
            emit_error(task_id, msg)
            emit_complete(task_id, ok=False, error=msg)
            return
        try:
            run_cloud_repair_import_task(
                Path(package_zip),
                Path(result_csv),
                Path(output_csv),
                log=log,
                complete=complete,
            )
        except WorkerCancelled:
            _finish_cancelled(task_id)
        return

    if action == "external_import":
        target_csv = str(params.get("target_csv") or "").strip()
        source_csv = str(params.get("source_csv") or "").strip()
        if not target_csv or not source_csv:
            msg = "Thiếu target_csv hoặc source_csv để nhập bản dịch cũ"
            emit_error(task_id, msg)
            emit_complete(task_id, ok=False, error=msg)
            return
        try:
            run_external_translation_import_task(
                Path(target_csv),
                Path(source_csv),
                log=log,
                complete=complete,
            )
        except WorkerCancelled:
            _finish_cancelled(task_id)
        return

    msg = f"Thao tác nhập bản dịch không được hỗ trợ: {action or 'trống'}"
    emit_error(task_id, msg)
    emit_complete(task_id, ok=False, error=msg)
