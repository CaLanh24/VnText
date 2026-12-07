using System.Collections.Concurrent;
using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using System.Windows.Threading;
using VNText.Studio.App.Models;
using VNText.Studio.App.Services;


namespace VNText.Studio.App.ViewModels;

public sealed partial class MainViewModel
{
    /// <summary>What the person sees when the machine translation is done but waiting for their review: the state and the next step, not an error.</summary>
    internal static string HumanReviewWaitingText(int count) =>
        UiText.Msg("Máy đã dịch xong; {0} dòng đang chờ bạn duyệt. Mở Sửa bản dịch → Thao tác → Chọn cần xem lại, bấm từng dòng rồi chọn Chấp nhận đề xuất, Sửa bản dịch hoặc Bỏ qua dòng này trước khi tạo bản Việt hóa.", count.ToString("N0"));

    private static string FormatUserProgressStep(string? step, string? task)
    {
        var value = step?.Trim() ?? "";
        if (value.Length == 0)
            return "Đang xử lý";

        return value switch
        {
            "unity_enumerate" => "Đang quét danh sách dữ liệu của game",
            "unity_classify" when task == "extract" => "Đang phân loại dữ liệu của game để lấy text",
            "unity_classify" => "Đang phân loại dữ liệu của game",
            "unity_hash" => "Đang kiểm tra dữ liệu của game",
            "engine_detection" => "Đang nhận diện loại game",
            "asset_scan" => "Đang kiểm tra font và ảnh của game",
            "report_write" => "Đang ghi báo cáo",
            _ => PlainLanguage.StepLabel(value),
        };
    }

    private void OnWorkerEvent(object? sender, WorkerEvent evt)
    {
        // Never block the worker stdout reader on UI work. Progress can arrive much
        // faster than WPF can render it, so keep only the newest pending progress.
        var dispatcher = Application.Current?.Dispatcher;
        if (dispatcher is null)
        {
            HandleWorkerEvent(evt);
            return;
        }

        if (evt.Type == "progress")
        {
            Interlocked.Exchange(ref _pendingProgressEvent, evt);
            if (Interlocked.Exchange(ref _progressDispatchPosted, 1) == 0)
            {
                dispatcher.BeginInvoke(
                    DispatcherPriority.Background,
                    new Action(() => DrainPendingProgress(dispatcher)));
            }
            return;
        }

        if (evt.Type == "log")
        {
            _pendingLogEvents.Enqueue(evt);
            QueuePendingLogs(dispatcher);
            return;
        }

        dispatcher.BeginInvoke(DispatcherPriority.Normal, new Action(() => HandleWorkerEvent(evt)));
    }

    private void DrainPendingProgress(Dispatcher dispatcher)
    {
        try
        {
            var evt = Interlocked.Exchange(ref _pendingProgressEvent, null);
            if (evt is not null)
                HandleWorkerEvent(evt);
        }
        finally
        {
            Volatile.Write(ref _progressDispatchPosted, 0);
            if (Volatile.Read(ref _pendingProgressEvent) is not null)
            {
                Interlocked.Exchange(ref _progressDispatchPosted, 1);
                dispatcher.BeginInvoke(
                    DispatcherPriority.Background,
                    new Action(() => DrainPendingProgress(dispatcher)));
            }
        }
    }

    private void QueuePendingLogs(Dispatcher dispatcher)
    {
        if (Interlocked.Exchange(ref _logDispatchPosted, 1) != 0)
            return;

        dispatcher.BeginInvoke(
            DispatcherPriority.Background,
            new Action(() => DrainPendingLogs(dispatcher)));
    }

    private void DrainPendingLogs(Dispatcher dispatcher)
    {
        try
        {
            // Keep each UI turn bounded so a large Extract cannot monopolize WPF.
            for (var i = 0; i < 32 && _pendingLogEvents.TryDequeue(out var evt); i++)
                HandleWorkerEvent(evt);
        }
        finally
        {
            Volatile.Write(ref _logDispatchPosted, 0);
            if (!_pendingLogEvents.IsEmpty)
                QueuePendingLogs(dispatcher);
        }
    }

    // True only while the terminal event of an analysis for an input that has since changed is being handled: NO completion dialog or sound for it.
    private bool _completingSuperseded;

    private void HandleWorkerEvent(WorkerEvent evt)
    {
        try { HandleWorkerEventCore(evt); }
        finally { _completingSuperseded = false; }
    }

    private void HandleWorkerEventCore(WorkerEvent evt)
    {
        switch (evt.Type)
        {
            case "cancel_ack":
                if (Busy && string.Equals(evt.Id, _activeTaskId, StringComparison.Ordinal)
                    && evt.State == "accepted")
                {
                    AppendLog("Đã nhận yêu cầu hủy; đang chờ tác vụ dừng an toàn…");
                    SetTaskLifecycleStatus("Đã nhận yêu cầu hủy; đang chờ tác vụ dừng an toàn…");
                    ProgressSubtitle = "Đã nhận yêu cầu hủy; đang chờ tác vụ dừng an toàn…";
                    SetOwnedProgress(_runningTask, text: ProgressSubtitle);
                    AddTaskProgress(evt.Id, ProgressSubtitle);
                }
                break;
            case "log":
                if (!string.IsNullOrWhiteSpace(evt.Text))
                {
                    var level = KnownLogLevel(evt.Severity);
                    AppendLog(evt.Text, level);
                    AddTaskProgress(evt.Id, evt.Text, level: level); // retain the whole owned task log, not just errors
                }
                break;
            case "progress":
                if (!string.IsNullOrWhiteSpace(evt.Id) && _terminalTaskIds.Contains(evt.Id))
                    break;
                if (evt.Total > 0 || evt.Overall is not null)
                {
                    var pct = evt.Overall ?? (int)Math.Round(evt.Done * 100.0 / evt.Total);
                    var boundedPercent = Math.Clamp(pct, 0, 99);
                    var userStep = FormatUserProgressStep(evt.Step, _runningTask);
                    var parts = new List<string> { $"{boundedPercent}%" };
                    if (!string.IsNullOrWhiteSpace(evt.Step)) parts.Add(UiText.Msg("Bước: {0}", UiText.Key(userStep)));
                    if (!string.IsNullOrWhiteSpace(evt.Item)) parts.Add(UiText.Msg("Mục: {0}", evt.Item));
                    var eta = ProgressEtaFormatter.Format(evt.Eta);
                    if (!string.IsNullOrWhiteSpace(eta)) parts.Add(UiText.Msg("ETA: {0}", UiText.Key(eta)));
                    var eventSubtitle = UiText.Join(" • ", parts);
                    NoteExtractPhase(evt.Id, evt.Step, userStep);
                    AddTaskProgress(evt.Id, eventSubtitle);
                    // A queued event from an older run may update its own journal,
                    // but it cannot overwrite the active page or a terminal card.
                    if (!Busy || string.IsNullOrWhiteSpace(_runningTask)
                        || !string.Equals(evt.Id, _activeTaskId, StringComparison.Ordinal))
                        break;
                    if (OwnsTranslateProgressTask(_runningTask))
                    {
                        _translateProgressStep = userStep;
                        _translateProgressItem = evt.Item;
                        _translateProgressEta = eta;
                        Raise(nameof(TranslateProgressStep)); Raise(nameof(TranslateProgressItem)); Raise(nameof(TranslateProgressHasItem)); Raise(nameof(TranslateProgressEta)); Raise(nameof(TranslateProgressHasEta));
                    }
                    else if (_runningTask is "extract" or "analyze" or "image_inventory" or "image_extract")
                    {
                        _extractProgressStep = userStep;
                        _extractProgressItem = evt.Item ?? "";
                        _extractProgressEta = eta;
                        Raise(nameof(ExtractProgressStep)); Raise(nameof(ExtractProgressItem)); Raise(nameof(ExtractProgressHasItem)); Raise(nameof(ExtractProgressEta)); Raise(nameof(ExtractProgressHasEta));
                    }
                    else if (_runningTask is "patch" or "image_delivery" or "image_apply" or "image_rollback")
                    {
                        _patchProgressStep = userStep;
                        _patchProgressItem = evt.Item ?? "";
                        _patchProgressEta = eta;
                        Raise(nameof(PatchProgressStep)); Raise(nameof(PatchProgressItem)); Raise(nameof(PatchProgressEta)); Raise(nameof(PatchProgressHasEta));
                    }
                    ProgressPercent = boundedPercent;
                    ProgressSubtitle = eventSubtitle;
                    SetOwnedProgress(_runningTask, ProgressPercent, ProgressSubtitle);
                }
                break;
            case "complete":
                if (!TryClaimCompletion(evt))
                    break;
                MarkTaskTerminal(evt.Id);

                _cancelWatchdog?.Cancel();
                _cancelWatchdog?.Dispose();
                _cancelWatchdog = null;

                var completedTask = _runningTask;
                _completingSuperseded = completedTask == "analyze" && _analyzeRejectLate;
                var extractWarning = completedTask == "extract" && evt.ExtractStatus == "PARTIAL"
                    && evt.Severity == "warning" && evt.Error?.Contains("cancel", StringComparison.OrdinalIgnoreCase) != true;
                if (!string.IsNullOrWhiteSpace(evt.Error))
                    AddTaskProgress(evt.Id, completedTask == "extract" && evt.Error.IndexOf("cancel", StringComparison.OrdinalIgnoreCase) < 0
                        ? (evt.Severity == "warning" ? "[cảnh báo] " : "[lỗi] ") + evt.Error
                        : (evt.Severity == "warning" ? "[warning] " : evt.Ok || evt.Error.Contains("cancel", StringComparison.OrdinalIgnoreCase) ? "" : "[error] ") + evt.Error, completedTask);
                if (!evt.Ok && !extractWarning && !string.IsNullOrWhiteSpace(evt.Error) && !evt.Error.Contains("cancelled", StringComparison.OrdinalIgnoreCase))
                {
                    // A translation that is waiting for the person's review is not a failure (real-UI finding, 0.1.39): a warning with the next step, not a red error.
                    if (evt.HumanReviewRequiredCount > 0 && evt.Error.StartsWith("Cần duyệt thủ công", StringComparison.Ordinal))
                        RecordPersistent(completedTask, HumanReviewWaitingText(evt.HumanReviewRequiredCount), "", warning: true);
                    else
                        RecordPersistentError(completedTask, evt.Error);
                }
                AddTaskProgress(evt.Id, evt.Ok && evt.Complete != false ? "Hoàn tất"
                    : extractWarning ? "Lấy text một phần — xem cảnh báo" : "Đã dừng — xem Nhật ký", completedTask);
                if (completedTask != "analyze")      // the analysis run stays open until its result (or the stale-input verdict) has been written
                    EndExtractRun(evt.Id, evt.Ok && evt.Complete != false ? "Hoàn tất"
                        : extractWarning ? "Lấy text một phần"
                        : evt.Error?.Contains("cancel", StringComparison.OrdinalIgnoreCase) == true ? "Đã hủy" : "Lỗi");
                if (completedTask == "cloud_export")
                    CloudRepairPackageReady = evt.Ok && (evt.Complete ?? evt.Ok) && File.Exists(CloudRepairPackagePath);
                if (completedTask == "cloud_import" && evt.Ok && evt.Complete != false
                    && !TryActivateCloudRepairImport(out var cloudImportError))
                {
                    evt.Ok = false;
                    evt.Complete = false;
                    evt.Error = cloudImportError;
                }
                if (completedTask == "external_translation_import" && evt.Ok
                    && !TryActivateExternalTranslationImport(out var externalImportError))
                {
                    evt.Ok = false;
                    evt.Complete = false;
                    evt.Error = externalImportError;
                }
                if (completedTask == "cloud_import")
                    _pendingCloudRepairImportOutputPath = "";
                if (completedTask == "external_translation_import")
                    _pendingExternalTranslationImportTargetPath = "";
                Busy = false;
                CaptureExtractStatus(completedTask, evt.Error?.Contains("cancel", StringComparison.OrdinalIgnoreCase) == true
                    ? "Đã hủy" : !evt.Ok && !extractWarning ? "Lỗi"
                    : completedTask == "analyze" ? "Đã phân tích"
                    : extractWarning ? "Lấy text một phần" : "Hoàn tất");
                _runningTask = null; RefreshResourcesActive();
                if (completedTask == "bug_report")
                {
                    StatusText = evt.Ok ? "Đã tạo gói báo lỗi" : "Chưa tạo được gói báo lỗi";
                    AppendLog(evt.Ok ? evt.Summary ?? "Đã tạo gói báo lỗi." : evt.Error ?? "Chưa tạo được gói báo lỗi.");
                    if (evt.Ok) RememberBugReportZip(evt.Summary);
                    if (evt.Ok && !string.IsNullOrWhiteSpace(_bugReportFolder))
                    {
                        _pathPicker.OpenPath(_bugReportFolder);
                        RequestCompletion("VNText Studio — Gói báo lỗi", evt.Summary ?? "Đã tạo gói báo lỗi.", "info");
                    }
                    else if (!evt.Ok) ShowToast(evt.Error ?? "Chưa tạo được gói báo lỗi.", "error");
                    FinishCancelAndExit();
                    break;
                }
                if (completedTask == "resources")
                {
                    CompleteResources(evt);
                    SettleResourcesStatus(evt);
                    AddTaskProgress(evt.Id, evt.Ok ? "Tài nguyên sẵn sàng" : evt.Error ?? "Tài nguyên chưa sẵn sàng", completedTask);
                    break;
                }
                if (completedTask is "image_batch" or "image_inventory" or "image_extract" or "image_render" or "image_delivery" or "image_apply" or "image_rollback")
                {
                    if (!evt.Ok && evt.Error?.Contains("cancelled", StringComparison.OrdinalIgnoreCase) != true)
                        RecordPersistentError(completedTask, evt.Error ?? "Xử lý ảnh chưa hoàn tất.");
                    var imageCancelled = !evt.Ok && evt.Error?.Contains("cancelled", StringComparison.OrdinalIgnoreCase) == true;
                    SetOwnedProgress(completedTask, evt.Ok ? 100 : null, evt.Ok ? "Hoàn tất" : imageCancelled ? "Đã hủy" : "Đã dừng — xem Nhật ký");
                    CompleteImageTask(completedTask, evt);
                    if (!imageCancelled)
                        if (evt.Ok) ShowToast(ImageStatus, "info", playSound: false); else RequestCompletion("VNText Studio — Dịch ảnh", ImageStatus, "error");
                    FinishCancelAndExit();
                    break;
                }
                ApplyDiagnostic(evt);
                if (completedTask == "translate" && evt.ImagePending > 0 && !string.IsNullOrWhiteSpace(evt.ImageSummary))
                    RecordPersistentNotice("image_batch", evt.ImageSummary);
                if (completedTask == "extract" && evt.Error?.Contains("cancelled", StringComparison.OrdinalIgnoreCase) != true
                    && !CsvEditorDirty && SameCsvPath(CsvEditorPath, Path.Combine(OutputPath, "translation.csv"))
                    && File.Exists(CsvEditorPath))
                    LoadCsvEditor(CsvEditorPath, reload: true);
                var isAnalyze = completedTask == "analyze";
                var retranslateOwnsEditorReload = _csvEditorRetranslatePending;
                var cancelled = evt.Error?.Contains("cancelled", StringComparison.OrdinalIgnoreCase) == true;
                if (completedTask == "translate" && cancelled)
                {
                    _translateProgressStep = "Đã hủy";
                    _translateProgressItem = "";
                    _translateProgressEta = "";
                    Raise(nameof(TranslateProgressStep));
                    Raise(nameof(TranslateProgressItem)); Raise(nameof(TranslateProgressHasItem));
                    Raise(nameof(TranslateProgressEta));
                    Raise(nameof(TranslateProgressHasEta));
                }
                if (completedTask == "extract" && evt.TranslationBackup.Length > 0)
                    RecordPersistentNotice("extract", UiText.Msg("Bản dịch cũ đã được sao lưu tại: {0}", evt.TranslationBackup));
                var renpySdkIncomplete = completedTask == "extract" && evt.RenpySdkMissing;
                if (completedTask == "extract")
                {
                    RenpySdkAction = RenpySdkRecovery.ResolveAction(
                        RenpySdkAction, evt.RenpySdkMissing, evt.Ok, cancelled);
                    RenpySdkError = RenpySdkAction is "missing" or "error" ? evt.Error ?? evt.Summary ?? "" : "";
                    if (evt.RenpySdkMissing)
                        ExposeRenpySdkRecoveryOptions();
                }
                var extractionIncomplete = completedTask == "extract"
                    && (evt.ExtractStatus is "PARTIAL" or "EMPTY" || (evt.Ok && evt.Complete == false));
                if (completedTask == "patch" && (cancelled || !evt.Ok || evt.Complete == false))
                {
                    PatchResultsAvailable = true;
                    PatchResultsExpanded = true;
                }
                if (completedTask == "patch")
                {
                    // The failure stays on the Patch screen, explained, next to the bug-report buttons (it used to live only in the log file).
                    if (!cancelled && !evt.Ok) RecordPatchFailure(evt.Error ?? evt.Summary);
                    else ClearPatchFailure();
                }
                var needsHumanReview = evt.HumanReviewRequiredCount > 0;
                var isExternalTranslationImport = completedTask == "external_translation_import";
                var externalRemaining = Math.Max(evt.Pending, evt.ReviewOnly);
                // A count is only real when the worker wrote a package (it then reports its extract status); an SDK recovery
                // failure (download, chosen SDK) carries no evidence count and must not invent one.
                var manualReviewText = renpySdkIncomplete
                    ? !string.IsNullOrWhiteSpace(evt.ExtractStatus)
                        ? $"Lấy text chưa đầy đủ do thiếu công cụ Ren'Py; đã xuất {evt.ReviewOnly} dòng chỉ để xem lại (không dịch, không tạo bản Việt hóa)."
                        : "Lấy text chưa đầy đủ do thiếu công cụ Ren'Py; chưa tạo gói. Chọn công cụ đã cài hoặc thử tải lại."
                    : extractionIncomplete
                    ? evt.ExtractStatus == "EMPTY"
                        ? "Không có text sử dụng được — xem report, kiểm input hoặc mức quét."
                        : evt.PatchScope == "VERIFIED_MAIN_SUBSET" && !string.IsNullOrWhiteSpace(evt.Error)
                        ? evt.Error
                        : $"Lấy text một phần — {evt.ReviewOnly} dòng cần xem lại; mở bản dịch và báo cáo, xử lý lỗi trước khi dịch."
                    : isExternalTranslationImport
                    ? UiText.Msg("Đã nhập {0} dòng an toàn; còn {1} dòng cần sửa trong bản dịch", evt.Applied, externalRemaining)
                    : needsHumanReview
                    ? HumanReviewWaitingText(evt.HumanReviewRequiredCount)
                    : UiText.Compose("Dịch một phần — ", PlainLanguage.CountsPhrase(evt.Pending, evt.ReviewOnly, evt.Blocked));
                // "Dịch đã chọn" always says what happened to the checked rows (Owner report 0.1.35: "hoàn tất" while nothing changed).
                if (completedTask == "translate" && evt.OperationScope == "selected_rows")
                    manualReviewText = SelectedTranslateText(evt);
                var fullyComplete = isAnalyze
                    ? evt.Ok && !cancelled
                    : evt.Ok && (evt.Complete ?? evt.Ok)
                    && evt.Pending == 0
                    && evt.ReviewOnly == 0
                    && evt.Blocked == 0;
                var partialOk = !isAnalyze && !fullyComplete && !cancelled && (evt.Ok || needsHumanReview || renpySdkIncomplete || extractionIncomplete);
                if (fullyComplete)
                    ProgressPercent = 100;
                ProgressSubtitle = cancelled ? "Đã hủy"
                    : fullyComplete ? "Hoàn tất"
                    : partialOk ? manualReviewText
                    : "Lỗi";
                SetOwnedProgress(completedTask, fullyComplete ? 100 : null, ProgressSubtitle);
                StatusText = cancelled ? "Đã hủy"
                    : isAnalyze ? (fullyComplete ? "Đã phân tích" : "Phân tích lỗi")
                    : fullyComplete ? "Hoàn tất"
                    : partialOk ? (renpySdkIncomplete ? "Lấy text chưa đầy đủ" : extractionIncomplete ? (evt.ExtractStatus == "EMPTY" ? "Không có text" : "Lấy text một phần") : isExternalTranslationImport ? "Cần sửa bản dịch" : "Dịch một phần")
                    : "Lỗi";
                StepStatusLine = cancelled
                    ? "Đã hủy tác vụ"
                    : isAnalyze
                        ? fullyComplete
                            ? "Phân tích game hoàn tất — xem coverage trước khi Lấy text"
                            : $"Phân tích game lỗi — {evt.Error ?? "danh sách tệp chưa đầy đủ"}"
                    : fullyComplete
                        ? "Hoàn tất bước — cập nhật quy trình"
                        : partialOk
                            ? renpySdkIncomplete || extractionIncomplete
                                ? manualReviewText
                                : needsHumanReview
                                ? manualReviewText
                                : isExternalTranslationImport
                                    ? manualReviewText
                                    : UiText.Compose("Dịch một phần — ", PlainLanguage.CountsPhrase(evt.Pending, evt.ReviewOnly, evt.Blocked, evt.Translated))
                            : UiText.Msg("Lỗi — {0}", evt.Error ?? "tác vụ báo lỗi");
                if (!string.IsNullOrWhiteSpace(evt.Summary)) AppendLog(evt.Summary);
                if (!string.IsNullOrWhiteSpace(evt.Error))
                    AppendLog(cancelled
                        ? CancelledTerminalText(completedTask, evt)
                        : needsHumanReview || renpySdkIncomplete || extractionIncomplete ? evt.Error : $"Lỗi: {evt.Error}");

                if (cancelled)
                {
                    if (completedTask == "analyze")
                    {
                        AnalyzeStatusText = "Đã hủy phân tích game";
                        AnalyzeScanErrorText = "Không có inventory hoàn tất để sử dụng.";
                        var reportPath = ResolveAnalyzeReportPath();
                        AnalyzeHasReport = File.Exists(reportPath);
                        AnalyzeReportPath = AnalyzeHasReport ? reportPath : "";
                        AnalyzeResultsExpanded = true;
                    }
                    RequestCompletion("VNText Studio — Đã hủy", "Đã hủy tác vụ.", "info");
                }
                else if (!evt.Ok && !partialOk)
                {
                    var errMsg = completedTask == "patch" ? PatchErrorText
                        : completedTask == "translate" && evt.OperationScope == "selected_rows" ? SelectedTranslateText(evt)
                        : string.IsNullOrWhiteSpace(evt.Error) ? "Tác vụ thất bại" : evt.Error!;
                    RequestCompletion("VNText Studio — Lỗi", errMsg, "error");
                    RecordPersistentError(completedTask, errMsg, RenpySdkAction is "missing" or "error"
                        ? "Mở Cài đặt › Dữ liệu để chuẩn bị hoặc chọn công cụ Ren’Py, rồi lấy text lại."
                        : "");      // the toast is transient; this stays until acknowledged
                    LogExpanded = true;
                }
                else if (fullyComplete)
                {
                    ResolvePersistentErrorIfSameTask(completedTask);
                    var doneMsg = completedTask switch
                    {
                        "extract" => "Lấy text hoàn tất",
                        "translate" when evt.OperationScope == "selected_rows" => SelectedTranslateText(evt),
                        "translate" => "Dịch tự động hoàn tất",
                        "cloud_export" => "Đã tạo gói Cloud Repair — tải ZIP lên dịch vụ bên ngoài.",
                        "cloud_import" => "Đã nhập Cloud Repair — Bản dịch mới đã được kiểm tra.",
                        "external_translation_import" => "Đã nhập bản dịch cũ — có thể tạo bản Việt hóa.",
                        "patch" when string.Equals(evt.PatchEngine, "renpy", StringComparison.OrdinalIgnoreCase)
                            => "Đã tạo bản Việt hóa cho game Ren'Py",
                        "patch" => "Tạo bản Việt hóa hoàn tất",
                        "analyze" => "Phân tích game hoàn tất",
                        _ => string.IsNullOrWhiteSpace(evt.Summary) ? "Hoàn tất" : evt.Summary!,
                    };
                    if (!(completedTask == "analyze" && _analyzeRejectLate))
                    {
                        // Detection success is a quiet notification (it runs automatically and again for each source/output choice); only the
                        // user-started long tasks keep the completion dialog.  Warnings, failures and the pre-extract guard are unchanged.
                        // 0.1.44: a finished step that needs no decision is announced on the screen (toast + the page's own status), not in a dialog
                        // that covers the next screen; the person still gets the automatic page change and the filled CSV.
                        if (completedTask == "analyze") ShowToast(doneMsg, "success", playSound: false);
                        else if (completedTask == "patch") ShowToast(UiText.Translate("Đã tạo gói bản Việt hóa; chưa cài vào game. Chọn “Cài trong VNText” để cài."), "success");
                        else ShowToast(doneMsg, "success");
                        LogExpanded = true;
                    }
                }
                else if (partialOk)
                {
                    // A partial extract keeps ONE persistent, readable banner: a neutral review warning for expected limits,
                    // the red error banner only when the worker reports a genuine discovery/extract failure alongside the package.
                    var genuineExtractFailure = completedTask == "extract" && evt.Severity == "error";
                    RequestCompletion(
                        genuineExtractFailure ? "VNText Studio — Lỗi lấy text"
                        : renpySdkIncomplete ? "VNText Studio — Lấy text chưa đầy đủ" : "VNText Studio — Chưa hoàn tất",
                        manualReviewText,
                        genuineExtractFailure ? "error" : "warning");
                    if (completedTask == "extract")
                    {
                        var persistentText = string.IsNullOrWhiteSpace(evt.Error) ? manualReviewText : evt.Error!;
                        if (genuineExtractFailure) RecordPersistentError("extract", persistentText);
                        else RecordPersistentNotice("extract", persistentText);
                    }
                    LogExpanded = true;
                }

                if (completedTask == "analyze" && (cancelled || _analyzeRejectLate)) _extractAfterAnalyze = false;
                var analyzeRunId = evt.Id;
                var analyzeRunStatus = "Lỗi";
                if (!cancelled && completedTask == "analyze" && _analyzeRejectLate)
                {
                    // The inputs changed while this analysis ran: its report describes the OLD input.
                    StatusText = "Đầu vào đã đổi";
                    StepStatusLine = "Kết quả phân tích của đầu vào cũ đã bị bỏ — hãy phân tích lại";
                    AddExtractRunLine(analyzeRunId, "Đầu vào đã đổi trong lúc phân tích: bỏ kết quả của đầu vào cũ.");
                    analyzeRunStatus = "Đã bỏ kết quả cũ";
                    AppendLog("Bỏ kết quả phân tích cũ vì đầu vào đã đổi trong lúc chạy.");
                }
                else if (!cancelled && completedTask == "analyze")
                {
                    ApplyAnalyzeResult(evt);
                    WriteAnalyzeResultToRun(analyzeRunId);
                    analyzeRunStatus = evt.Ok ? "Phân tích xong" : "Lỗi";
                    if (!_analyzeAuto)
                    {
                        SelectedTab = WorkflowTabs.Extract;
                        AppendLog(evt.Ok
                            ? "Phân tích game xong — xem coverage rồi quyết định Lấy text."
                            : "Phân tích game chưa đủ inventory — xem lỗi quét trước khi Lấy text.");
                    }
                    AfterAnalyzeTerminal(!evt.Ok);
                }
                else if (!cancelled && evt.Ok && completedTask is not null)
                {
                    _lastCompletedTask = completedTask;
                    if (completedTask == "extract" && fullyComplete)
                    {
                        var extractedCsv = Path.Combine(WorkflowStatus.ResolvePackageDir(OutputPath), "translation.csv");
                        TranslationCsvPath = extractedCsv;
                        SelectedTab = WorkflowTabs.Translate;
                        AppendLog("Extract xong — chuyển sang tab Dịch tự động.");
                    }
                    else if (completedTask == "cloud_import" && fullyComplete)
                    {
                        SelectedTab = WorkflowTabs.Patch;
                        AppendLog("Cloud Repair xong — chuyển sang tab Tạo bản Việt hóa.");
                    }
                    else if (completedTask == "external_translation_import")
                    {
                        SelectedTab = fullyComplete ? WorkflowTabs.Patch : WorkflowTabs.EditCsv;
                        AppendLog(fullyComplete
                            ? "Đã nhập đủ bản dịch cũ — chuyển sang tab Tạo bản Việt hóa."
                            : "Còn dòng chưa nhập được — chuyển sang tab Sửa bản dịch.");
                    }
                    else if (completedTask == "translate" && fullyComplete)
                    {
                        if (_csvEditorRetranslatePending)
                        {
                            OnCsvEditorRetranslateComplete(true);
                            AppendLog("Dịch lại dòng lỗi xong — đã tải lại bản dịch editor.");
                        }
                        else
                        {
                            SelectedTab = WorkflowTabs.Patch;
                            AppendLog("Dịch xong — chuyển sang tab Tạo bản Việt hóa.");
                        }
                    }
                    else if (completedTask == "translate" && _csvEditorRetranslatePending)
                    {
                        // partial: persisted rows may exist; reconcile the owned path safely instead of skipping the reload
                        _ = ReconcileCsvEditorAfterIncompleteRetranslateAsync();
                    }
                }
                else if ((cancelled || !evt.Ok) && _csvEditorRetranslatePending)
                {
                    _ = ReconcileCsvEditorAfterIncompleteRetranslateAsync();
                }

                if (completedTask == "analyze")
                {
                    if (cancelled)
                    {
                        _analyzeOutcome = AnalyzeOutcome.Cancelled;
                        AddExtractRunLine(analyzeRunId, "Đã hủy phân tích game; không có kết quả nào được giữ.");
                        analyzeRunStatus = "Đã hủy";
                    }
                    EndExtractRun(analyzeRunId, analyzeRunStatus);
                    RaiseAnalyzeSummary();
                }
                if (completedTask == "patch" && evt.Ok && !cancelled)
                {
                    _patchArtifactBehindCsv = false;          // a Build of the CURRENT CSV revision succeeded: its artifact is fresh again
                    RaisePatchBadge();
                }
                if (completedTask == "translate")
                {
                    InvalidatePatchSourceState(csvRevisionChanged: true, keepCsvValidation: true);
                    if (!retranslateOwnsEditorReload)
                        _ = RefreshCsvEditorAfterTranslateAsync(TranslationCsvPath);
                    PatchResultsAvailable = true;
                    PatchResultsExpanded = true;
                    PatchPreflightEvaluated = false;
                    // A cancelled terminal carries sentinel counts, not measurements; the
                    // on-disk readiness refresh below supplies the truthful safe count.
                    CsvValidationMessage = cancelled
                        ? "Đã hủy — đang đọc lại số dòng đã dịch an toàn…"
                        : PlainLanguage.CountsPhrase(evt.Pending, evt.ReviewOnly, evt.Blocked, evt.Translated, sentenceStart: true);
                    _translateLastRunCancelled = cancelled;
                    Raise(nameof(TranslateReadinessText));
                    PatchPreflightOk = false;
                    PatchEligibleCount = 0;
                    PatchBlockedCount = 0;
                    PatchPreflightMessage = fullyComplete
                        ? "Bản dịch đã đổi sau dịch — kiểm tra lại trước khi tạo bản Việt hóa."
                        : "Dịch chưa hoàn tất — chưa thể tạo bản Việt hóa.";
                }
                RefreshWorkflow();
                if (completedTask == "translate" && cancelled)
                    RefreshTranslateReadiness(cancelledSummary: true);
                // The selected CSV can already point at this same path from a
                // previous readiness check. Revalidate after Extract has closed
                // and written its package so a stale "file missing" result cannot
                // survive the automatic navigation to Translate.
                if (completedTask == "extract" && fullyComplete)
                {
                    TranslationCsvPath = Path.Combine(WorkflowStatus.ResolvePackageDir(OutputPath), "translation.csv");
                    RefreshTranslateReadiness(syncCsvValidation: true);
                }
                else if (completedTask == "extract" && !cancelled)
                {
                    // A text-less package (EMPTY/PARTIAL) can still hold OCR'd images: refresh the
                    // Translate card so it says so instead of keeping a stale readiness line.
                    RefreshTranslateReadiness();
                }
                // Worker event counts may be ahead of on-disk translate_status; re-apply UI after refresh.
                if (cancelled)
                {
                    ProgressSubtitle = "Đã hủy";
                    StatusText = "Đã hủy";
                    StepStatusLine = "Đã hủy tác vụ";
                }
                else if (!evt.Ok && !partialOk)
                {
                    ProgressSubtitle = "Lỗi";
                    StatusText = "Lỗi";
                    StepStatusLine = UiText.Msg("Lỗi — {0}", evt.Error ?? "tác vụ báo lỗi");
                }
                else if (fullyComplete)
                {
                    ProgressPercent = 100;
                    if (completedTask == "translate")
                    {
                        // 0.1.45: the third and last phase of the translate progress — what was saved, N of N.
                        var savedLines = evt.Translated + evt.Pending + evt.ReviewOnly + evt.Blocked;
                        _translateProgressStep = savedLines > 0 ? UiText.Msg("Đã lưu {0}/{0} câu", savedLines.ToString("N0")) : "Đã lưu bản dịch";
                        _translateProgressItem = ""; _translateProgressEta = "";
                        Raise(nameof(TranslateProgressStep)); Raise(nameof(TranslateProgressItem)); Raise(nameof(TranslateProgressHasItem)); Raise(nameof(TranslateProgressEta)); Raise(nameof(TranslateProgressHasEta));
                    }
                    var lateAnalyze = isAnalyze && _analyzeRejectLate;
                    ProgressSubtitle = lateAnalyze ? "Đầu vào đã đổi" : isAnalyze ? "Phân tích hoàn tất" : "Hoàn tất";
                    StatusText = lateAnalyze ? "Đầu vào đã đổi" : isAnalyze ? "Đã phân tích" : "Hoàn tất";
                    StepStatusLine = lateAnalyze
                        ? "Kết quả phân tích của đầu vào cũ đã bị bỏ — hãy phân tích lại"
                        : isAnalyze
                        ? "Phân tích game hoàn tất — xem coverage trước khi Lấy text"
                        : "Hoàn tất bước — cập nhật quy trình";
                }
                else if (partialOk)
                {
                    ProgressSubtitle = manualReviewText;
                    StatusText = renpySdkIncomplete
                        ? "Lấy text chưa đầy đủ"
                        : extractionIncomplete ? (evt.ExtractStatus == "EMPTY" ? "Không có text" : "Lấy text một phần")
                        : isExternalTranslationImport ? "Cần sửa bản dịch" : "Dịch một phần";
                    StepStatusLine =
                        (renpySdkIncomplete || extractionIncomplete
                            ? manualReviewText
                            : needsHumanReview
                            ? manualReviewText
                            : isExternalTranslationImport
                                ? manualReviewText
                                : UiText.Compose("Dịch một phần — ", PlainLanguage.CountsPhrase(evt.Pending, evt.ReviewOnly, evt.Blocked, evt.Translated)));
                }
                if (!string.IsNullOrWhiteSpace(DiagnosticStatusLine))
                    StepStatusLine = $"{StepStatusLine} — {DiagnosticStatusLine}";
                if (completedTask == "patch" && fullyComplete)
                    ApplyPatchDelivery(evt);
                CaptureExtractStatus(completedTask, StatusText);
                if (completedTask == "extract" && evt.ImageScanPending && !cancelled && !_exitAfterTask
                    && File.Exists(Path.Combine(OutputPath, "translation.csv")))
                    StartBackgroundImageScan();
                FinishCancelAndExit();
                break;
            case "error":
                AppendLog($"Lỗi: {evt.Error}");
                AddExtractRunLine(evt.Id, "[error] " + evt.Error);
                if (!string.IsNullOrWhiteSpace(evt.Id) && _terminalTaskIds.Contains(evt.Id))
                    break;
                if (Busy && !string.IsNullOrWhiteSpace(evt.Id)
                    && !string.Equals(evt.Id, _activeTaskId, StringComparison.Ordinal))
                    break;
                if (Busy && (string.IsNullOrWhiteSpace(evt.Id)
                    || string.Equals(evt.Id, _activeTaskId, StringComparison.Ordinal)))
                {
                    StatusText = "Lỗi bộ xử lý nền";
                    ProgressSubtitle = "Tác vụ báo lỗi; đang chờ kết quả cuối để dừng an toàn…";
                    SetOwnedProgress(_runningTask, text: ProgressSubtitle);
                    AddTaskProgress(_activeTaskId, ProgressSubtitle);
                }
                break;
        }
    }

    private void ClearDiagnostic()
    {
        DiagnosticStatusLine = "";
        DiagnosticPath = "";
        DiagnosticStage = "";
        DiagnosticRootCause = "";
        DiagnosticAffectedCount = null;
        DiagnosticAction = "";
        DiagnosticStatus = "";
    }

    private bool TryActivateCloudRepairImport(out string error)
    {
        error = "";
        var path = _pendingCloudRepairImportOutputPath;
        if (string.IsNullOrWhiteSpace(path) || !File.Exists(path))
        {
            error = "Cloud Repair đã báo thành công nhưng không tìm thấy bản dịch kết quả đã kiểm tra.";
            return false;
        }

        var validation = CsvPackageValidator.Validate(path);
        if (!validation.Ok)
        {
            error = $"Bản dịch Cloud Repair sau khi nhập không hợp lệ: {validation.Message}";
            return false;
        }

        TranslationCsvPath = path;
        CsvValidationOk = true;
        CsvValidationMessage = validation.Message;
        ReadyForPatch = true;
        PatchPreflightOk = false;
        PatchPreflightEvaluated = false;
        PatchResultsAvailable = true;
        PatchResultsExpanded = true;
        PatchEligibleCount = 0;
        PatchBlockedCount = 0;
        PatchPreflightMessage = "Cloud Repair đã nhập; kiểm tra trước khi tạo bản Việt hóa.";
        return true;
    }

    private bool TryActivateExternalTranslationImport(out string error)
    {
        error = "";
        var path = _pendingExternalTranslationImportTargetPath;
        if (string.IsNullOrWhiteSpace(path) || !File.Exists(path))
        {
            error = "Không tìm thấy translation.csv hiện tại sau khi nhập bản dịch cũ.";
            return false;
        }

        var validation = CsvPackageValidator.Validate(path);
        if (!validation.Ok)
        {
            error = $"translation.csv sau khi nhập không hợp lệ: {validation.Message}";
            return false;
        }

        TranslationCsvPath = path;
        CsvValidationOk = true;
        CsvValidationMessage = validation.Message;
        ReadyForPatch = true;
        PatchPreflightOk = false;
        PatchPreflightEvaluated = false;
        PatchResultsAvailable = true;
        PatchResultsExpanded = true;
        PatchEligibleCount = 0;
        PatchBlockedCount = 0;
        PatchPreflightMessage = "Đã nhập bản dịch cũ; kiểm tra trước khi tạo bản Việt hóa.";
        return true;
    }

    private void ApplyDiagnostic(WorkerEvent evt)
    {
        var hasDiagnostic =
            !string.IsNullOrWhiteSpace(evt.DiagnosticStage)
            || !string.IsNullOrWhiteSpace(evt.DiagnosticRootCause)
            || !string.IsNullOrWhiteSpace(evt.DiagnosticAction)
            || !string.IsNullOrWhiteSpace(evt.DiagnosticPath);
        if (!hasDiagnostic)
            return;

        DiagnosticPath = evt.DiagnosticPath ?? "";
        DiagnosticStage = evt.DiagnosticStage ?? "WORKFLOW";
        DiagnosticRootCause = evt.DiagnosticRootCause ?? "UNKNOWN";
        DiagnosticAffectedCount = evt.DiagnosticAffectedCount;
        DiagnosticAction = evt.DiagnosticAction ?? "Mở diagnostic evidence và xử lý nguyên nhân trước khi chạy lại bước này.";
        DiagnosticStatus = evt.DiagnosticStatus ?? "FAILED";
        var affected = evt.DiagnosticAffectedCount is int count ? $" ({count} dòng)" : "";
        DiagnosticStatusLine = $"Chẩn đoán {DiagnosticStage}/{DiagnosticRootCause}{affected}: {DiagnosticAction}";
        AppendLog(DiagnosticStatusLine);
        if (!string.IsNullOrWhiteSpace(DiagnosticPath))
            AppendLog($"Diagnostic evidence: {DiagnosticPath}");
    }

    /// <summary>
    /// The cancelled-terminal line is task specific: the "keep the safe part, run again to continue translating" copy
    /// belongs to translation only.  A cancelled Patch states what happened to its output directory (the worker keeps it untouched
    /// and says it may be partial) and tells the user to choose a new empty output directory.
    /// </summary>
    internal static string CancelledTerminalText(string? task, WorkerEvent evt)
    {
        if (string.Equals(task, "patch", StringComparison.Ordinal))
            return !string.IsNullOrWhiteSpace(evt.PatchInstallInstructions)
                ? evt.PatchInstallInstructions!
                : "Đã hủy tạo bản Việt hóa — nơi lưu bản dịch chưa được xác nhận là bản Việt hóa hoàn chỉnh; kiểm tra hoặc chọn nơi lưu bản dịch trống rồi tạo lại. Game gốc không bị thay đổi.";
        return "Đã hủy tác vụ — phần đã hoàn tất an toàn được giữ nguyên; chạy lại để dịch tiếp.";
    }

    /// <summary>The result of "Dịch đã chọn": the counts, then each distinct per-row outcome with how many rows it covers.</summary>
    internal static string SelectedTranslateText(WorkerEvent evt)
    {
        var lines = new List<string> { string.IsNullOrWhiteSpace(evt.Summary) ? UiText.Translate("Đã chạy dịch các dòng đã chọn.") : UiText.TranslateDynamic(evt.Summary) };
        foreach (var group in evt.SelectedMessages.Where(m => !string.IsNullOrWhiteSpace(m)).GroupBy(m => m).OrderByDescending(g => g.Count()).Take(6))
            lines.Add(UiText.Msg("• {0} dòng: {1}", group.Count(), UiText.TranslateDynamic(group.Key)));
        if (!string.IsNullOrWhiteSpace(evt.Error) && !evt.Ok)
            lines.Add(UiText.Msg("Lỗi: {0}", UiText.TranslateDynamic(evt.Error)));
        return UiText.Lines(lines.ToArray());
    }

    /// <summary>The delivery heading names the file the current build actually produced; no fixed stub name is assumed.</summary>
    internal static string PatchDeliveryLabelFor(string? payloadPath, string? instructions = null)
    {
        var name = string.IsNullOrWhiteSpace(payloadPath) ? "" : Path.GetFileName(payloadPath.TrimEnd('\\', '/'));
        if (!name.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))      // folder payload: the installer the worker itself names in its instructions
            name = !string.IsNullOrEmpty(instructions) && instructions.Contains("VNTextPatchInstaller.exe", StringComparison.Ordinal) ? "VNTextPatchInstaller.exe" : "";
        return name.Length > 0 ? UiText.Msg("Gói bản Việt hóa có installer — {0}", name) : "Gói bản Việt hóa có installer";
    }

    private void ApplyPatchDelivery(WorkerEvent evt)
    {
        if (string.Equals(evt.PatchDelivery, "renpy_native_overlay", StringComparison.OrdinalIgnoreCase))
        {
            PatchDeliveryLabel = "Ren'Py — chép thư mục này vào thư mục game";
            PatchInstallInstructions = evt.PatchInstallInstructions ?? "";
            PatchDeliveryReady = true;
            StepStatusLine = "Bản Việt hóa Ren'Py đã sẵn sàng — chép nội dung thư mục COPY_TO_GAME_ROOT vào thư mục game.";
        }
        else if (string.Equals(evt.PatchDelivery, "unity_installer", StringComparison.OrdinalIgnoreCase)
            || string.Equals(evt.PatchDelivery, "renpy_installer", StringComparison.OrdinalIgnoreCase))
        {
            // The installer route also delivers plain text and other supported formats: name the delivery, not an engine.
            PatchDeliveryLabel = PatchDeliveryLabelFor(evt.PatchPayloadPath, evt.PatchInstallInstructions);
            PatchInstallInstructions = evt.PatchInstallInstructions ?? "";
            PatchDeliveryReady = true;
        }
        if (!string.IsNullOrWhiteSpace(evt.PatchPayloadPath))
        {
            BindDeliveredPatch(evt.PatchPayloadPath);
            AppendLog($"Gói cài đặt: {evt.PatchPayloadPath}");
        }
        if (!string.IsNullOrWhiteSpace(evt.PatchInstallInstructions))
            AppendLog(evt.PatchInstallInstructions);
    }

}
