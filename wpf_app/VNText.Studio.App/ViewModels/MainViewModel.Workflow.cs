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
    internal void TestRefreshWorkflow() => RefreshWorkflow();

    private void RefreshWorkflow()
    {
        RefreshTranslateReadiness();
        var input = InputPath;
        var output = _csvValidationOk && !string.IsNullOrWhiteSpace(TranslationCsvPath)
            ? Path.GetDirectoryName(TranslationCsvPath)! : OutputPath;
        var patchArtifactCurrent = !_patchArtifactBehindCsv;      // an artifact older than the saved CSV does not make the workflow "finished"
        var epoch = Interlocked.Increment(ref _refreshEpoch);
        var dispatcher = Application.Current?.Dispatcher;

        void Apply(WorkflowSnapshot snap)
        {
            if (epoch != Volatile.Read(ref _refreshEpoch))
                return;
            ApplyWorkflowSnapshot(snap);
        }

        // Console / unit-test hosts have no dispatcher — keep sync.
        // Only offload when already on the UI thread (worker complete → refresh).
        if (dispatcher is null || !dispatcher.CheckAccess())
        {
            Apply(WorkflowStatus.Evaluate(input, output, patchArtifactCurrent));
            return;
        }

        // Large Unity translation.csv: HasTranslations / package checks must not block UI.
        Task.Run(() =>
        {
            try
            {
                var snap = WorkflowStatus.Evaluate(input, output, patchArtifactCurrent);
                dispatcher.BeginInvoke(() => Apply(snap));
            }
            catch
            {
                /* ignore evaluate I/O failures */
            }
        });
    }

    /// <summary>A text-less package whose only content is OCR-detected images: Translate still runs (the worker goes straight to the images).</summary>
    private bool IsImageOnlyPackage => !_translatePackageReady && _translatePackageMessage == CsvPackageValidator.NoDataRowsMessage
        && _translatePackageImages.OcrReady + _translatePackageImages.TranslatedDrafts > 0;

    private bool CanStartTranslate()
    {
        if (Busy || CsvEditorSaving || CsvEditorDirty || !_translationModelChecked || _translationModelUnavailable || !(_translatePackageReady || IsImageOnlyPackage))
            return false;
        try
        {
            return string.Equals(_translateReadinessPath, Path.GetFullPath(GetTranslateReadinessPath()), StringComparison.OrdinalIgnoreCase);
        }
        catch
        {
            return false;
        }
    }

    public string TranslateReadinessText
    {
        get
        {
            if (Busy && (_runningTask is "translate" or "image_batch" or "image_render"))
                return "Đang xử lý — xem bước, mục, thời gian và ETA bên dưới.";
            if (!_translationModelChecked)
                return "Đang kiểm tra mô hình dịch…";
            if (_translationModelUnavailable)
                return PlainLanguage.IsEngineMissing(_modelStatus) || string.IsNullOrWhiteSpace(_modelStatus)
                    ? PlainLanguage.EngineMissingText
                    : UiText.Msg("Dịch tự động đang bị khóa — {0}", UiText.Key(_modelStatus));
            if (_translatePackageChecking)
                return "Đang kiểm tra bản dịch…";
            if (!_translatePackageReady && _translatePackageMessage == CsvPackageValidator.NoDataRowsMessage)
            {
                // Text-less container (for example OCR-only images): the CSV is legitimately empty.
                // The image report is read by the async readiness refresh, never in this getter.
                var images = _translatePackageImages;
                if (images.OcrReady + images.TranslatedDrafts > 0)
                    return UiText.Compose(
                        UiText.Msg("Không có dòng chữ nào để dịch • {0} ảnh đã nhận dạng chữ", images.OcrReady.ToString("N0")),
                        images.TranslatedDrafts > 0 ? UiText.Msg(", {0} bản dịch nháp", images.TranslatedDrafts.ToString("N0")) : "",
                        " — bấm Dịch để dịch ảnh tự động; duyệt, dựng và cài ảnh ngay bên dưới nếu cần.");
            }
            if (!_translatePackageReady)
                return string.IsNullOrWhiteSpace(_translatePackageMessage)
                    ? "Chọn bản dịch hợp lệ do VNText tạo ở bước Lấy text."
                    : _translatePackageMessage;
            var count = _translatePackageRowCount == 1 ? UiText.Key("1 dòng") : (object)UiText.Msg("{0} dòng", _translatePackageRowCount.ToString("N0"));
            var ready = UiText.Msg("Sẵn sàng dịch · {0} · đã có bản dịch {1}", count, _translatePackageTranslatedCount.ToString("N0"));
            return _translateLastRunCancelled ? UiText.Msg("{0} · lần dịch trước đã hủy; chạy lại để dịch tiếp", ready) : ready;
        }
    }

    internal void TestSetTranslationModelReady(bool ready, string? message = null)
    {
        _translationModelChecked = true;
        _translationModelUnavailable = !ready;
        _modelStatus = ready ? "Mô hình dịch đã sẵn sàng." : message ?? "Chưa có mô hình dịch trên máy.";
        Raise(nameof(ModelStatus));
        Raise(nameof(TranslationEngineMissing));
        Raise(nameof(TranslateReadinessText));
        Raise(nameof(TranslateWorkflowStatusText));
        RunTranslateCommand?.RaiseCanExecuteChanged();
    }

    private string _translateRejectedCsvPath = "";

    internal string TestGetTranslateReadinessPath() => GetTranslateReadinessPath();

    private string GetTranslateReadinessPath()
    {
        if (!string.IsNullOrWhiteSpace(TranslationCsvPath))
            return TranslationCsvPath;
        var fallback = Path.Combine(WorkflowStatus.ResolvePackageDir(OutputPath), "translation.csv");
        // A chosen CSV that exists but failed its own validation (for example no manifest.json beside it) is reported with that
        // reason; it must not be replaced by the missing default file, which produced a second, contradicting message.
        if (!File.Exists(fallback))
        {
            if (!string.IsNullOrWhiteSpace(TranslationCsvPath) && File.Exists(TranslationCsvPath))
                return TranslationCsvPath;
            if (!string.IsNullOrWhiteSpace(_translateRejectedCsvPath) && File.Exists(_translateRejectedCsvPath))
                return _translateRejectedCsvPath;
        }
        return fallback;
    }

    private void RefreshTranslateReadiness(bool syncCsvValidation = false, bool cancelledSummary = false)
    {
        var epoch = Interlocked.Increment(ref _translateReadinessEpoch);
        var taskGeneration = Volatile.Read(ref _taskStartGeneration);
        string path;
        try { path = Path.GetFullPath(GetTranslateReadinessPath()); }
        catch
        {
            _translatePackageReady = false;
            _translatePackageChecking = false;
            _translatePackageMessage = "Không đọc được đường dẫn gói dịch.";
            _translateReadinessPath = "";
            Raise(nameof(TranslateReadinessText));
            Raise(nameof(TranslateWorkflowStatusText));
            RunTranslateCommand?.RaiseCanExecuteChanged();
            return;
        }
        _translatePackageReady = false;
        _translatePackageChecking = true;
        _translatePackageImages = default;
        _translatePackageMessage = "Đang kiểm tra bản dịch…";
        _translateReadinessPath = path;
        Raise(nameof(TranslateReadinessText));
        Raise(nameof(TranslateWorkflowStatusText));
        RunTranslateCommand?.RaiseCanExecuteChanged();

        var dispatcher = Application.Current?.Dispatcher;
        // The CSV validation and (only for a CSV with no data rows) the image report probe run together
        // on the background side, owned by the same readiness epoch.
        static (CsvValidationResult Result, ImagePackageProbe.Summary Images) Evaluate(string csvPath)
        {
            var validation = CsvPackageValidator.Validate(csvPath, requireTranslations: false);
            var images = !validation.Ok && validation.Message == CsvPackageValidator.NoDataRowsMessage
                ? ImagePackageProbe.Read(Path.GetDirectoryName(csvPath))
                : default;
            return (validation, images);
        }
        void Apply(CsvValidationResult result, ImagePackageProbe.Summary images)
        {
            if (epoch != Volatile.Read(ref _translateReadinessEpoch)) return;
            _translatePackageImages = images;
            if (!result.Ok && result.Message == CsvPackageValidator.MissingFileMessage && string.IsNullOrWhiteSpace(TranslationCsvPath))
                result = result with { Message = CsvPackageValidator.NoCsvChosenMessage };
            if (syncCsvValidation)
            {
                // Extract created this package, so replace any earlier missing-file
                // caption. Patch readiness remains governed by its stricter gate.
                CsvValidationOk = result.Ok;
                CsvValidationMessage = result.Message;
            }
            if (cancelledSummary && !Busy && taskGeneration == Volatile.Read(ref _taskStartGeneration))
            {
                // This refresh was started by the cancelled run's terminal and can complete after the user already started a retry
                // (`!Busy`) or even after that retry finished (generation): neither the running text nor the retry's terminal
                // may be overwritten by the finished run's history.  The readiness epoch alone is not relied on for this.
                // CsvValidationOk stays as it was: GetTranslateReadinessPath() falls back to
                // <output>/translation.csv when it is false, which is not the file the user picked.
                CsvValidationMessage = result.Ok
                    ? $"Đã hủy — đã dịch an toàn {result.TranslatedRows:N0}/{result.TotalRows:N0} dòng; chạy lại để dịch tiếp."
                    : result.Message;
            }
            _translatePackageReady = result.Ok;
            _translatePackageChecking = false;
            _translatePackageMessage = result.Message;
            _translatePackageRowCount = result.TotalRows;
            _translatePackageTranslatedCount = result.TranslatedRows;
            Raise(nameof(TranslateReadinessText));
            Raise(nameof(TranslateWorkflowStatusText));
            RunTranslateCommand?.RaiseCanExecuteChanged();
        }
        if (dispatcher is null || !dispatcher.CheckAccess())
        {
            var (syncResult, syncImages) = Evaluate(path);
            if (TestDeferReadinessApply is { } defer) defer(() => Apply(syncResult, syncImages));
            else Apply(syncResult, syncImages);
            return;
        }
        _ = Task.Run(() => Evaluate(path))
            .ContinueWith(task =>
            {
                var (result, images) = task.Status == TaskStatus.RanToCompletion
                    ? task.Result
                    : (new CsvValidationResult(false, "Bản dịch chưa sẵn sàng", 0, 0, path, null), default(ImagePackageProbe.Summary));
                if (!dispatcher.HasShutdownStarted && !dispatcher.HasShutdownFinished)
                    dispatcher.BeginInvoke(() => Apply(result, images));
            }, TaskScheduler.Default);
    }

    private void ApplyWorkflowSnapshot(WorkflowSnapshot snap)
    {
        CurrentWorkflowStep = snap.Current;
        StepStatusLine = snap.StepStatusLine;
        HasExtract = snap.HasExtract;
        ReadyForPatch = snap.ReadyForPatch || (PatchPreflightEvaluated && PatchPreflightOk && !_patchSourceStale && PatchEligibleCount > 0);
        _hasTranslations = snap.HasTranslations;
        _extractSourceMatches = snap.ExtractSourceMatches;

        if (string.IsNullOrEmpty(TranslationCsvPath) && snap.HasExtract)
            TranslationCsvPath = Path.Combine(WorkflowStatus.ResolvePackageDir(OutputPath), "translation.csv");

        // Do not run CsvPackageValidator / patch_gate here — both scan the full CSV (and
        // patch_gate starts Python) synchronously. That freezes the UI after extract/translate
        // on large Unity packages. Explicit validate / StartPatch still run those checks.

        if (Busy && !string.IsNullOrEmpty(_runningTask))
        {
            ApplyRunningNav(_runningTask);
        }
        else
        {
            ExtractStepState = snap.ExtractState;
            TranslateStepState = snap.TranslateState;
            PatchStepState = snap.PatchState;
        }

        TranslateButtonGreen = SelectedTab == WorkflowTabs.Translate
            && !snap.HasTranslations
            && _runningTask != "translate"
            && _lastCompletedTask != "translate";

        UpdateHeroForTab();
        RaiseGuide();      // the match can change while every step state stays the same (another game, another output)
    }

    private void UpdateHeroForTab()
    {
        switch (SelectedTab)
        {
            case WorkflowTabs.Images:
                HeroTitle = "Dịch ảnh";
                HeroIcon = "translate";
                HeroHint = "Dịch ảnh có chữ; chỉ sửa khi bạn muốn thay đổi kết quả.";
                break;
            case WorkflowTabs.Translate:
                HeroTitle = "Dịch tự động";
                HeroIcon = "translate";
                HeroHint = _hasTranslations
                    ? "Có thể dịch tiếp hoặc chuyển sang Tạo bản Việt hóa."
                    : "Dịch bằng mô hình local hoặc chọn bản dịch đã dịch.";
                break;
            case WorkflowTabs.Patch:
                HeroTitle = "Tạo bản Việt hóa";
                HeroIcon = "patch";
                HeroHint = PatchPreflightOk
                    ? UiText.Msg("Sẵn sàng đóng gói {0} dòng; {1} dòng bị chặn.", PatchEligibleCount, PatchBlockedCount)
                    : ReadyForPatch
                        ? "Kiểm tra bản dịch để xem dòng hợp lệ / bị chặn trước khi tạo bản Việt hóa."
                        : "Chọn game và bản dịch để kiểm tra rồi đóng gói bản Việt hóa.";
                break;
            case WorkflowTabs.EditCsv:
                HeroTitle = "Sửa bản dịch";
                HeroIcon = "copy";
                HeroHint = CsvEditorDirty
                    ? "Có thay đổi chưa lưu — bấm «Lưu bản dịch» trước khi tạo bản Việt hóa."
                    : "Chỉnh bản dịch trực tiếp; bản Việt hóa dùng tệp đã lưu.";
                break;
            case WorkflowTabs.Settings:
                HeroTitle = "Cài đặt";
                HeroIcon = "gear";
                HeroHint = "Thiết lập giao diện, dữ liệu và cập nhật.";
                break;
            case WorkflowTabs.Journal:
                HeroTitle = "Nhật ký";
                HeroIcon = "log";
                HeroHint = "";
                break;
            default:
                HeroTitle = "Lấy text";
                HeroIcon = "extract";
                HeroHint = string.IsNullOrWhiteSpace(InputPath)
                    ? "Chọn game, rồi bấm Lấy text."
                    : "Lấy text từ game đã chọn vào nơi lưu bản dịch.";
                break;
        }
    }

    private void ApplyRunningNav(string task)
    {
        // This method runs on the UI thread when a command starts. Do not evaluate
        // the package here: a large translation.csv must never be scanned synchronously.
        switch (task)
        {
            case "extract":
                ExtractStepState = WorkflowStepState.Running;
                break;
            case "analyze":
                SelectedTab = WorkflowTabs.Extract;
                break;
            case "translate":
                TranslateStepState = WorkflowStepState.Running;
                break;
            case "cloud_export":
            case "cloud_import":
            case "external_translation_import":
                TranslateStepState = WorkflowStepState.Running;
                SelectedTab = WorkflowTabs.Translate;
                break;
            case "patch":
                PatchStepState = WorkflowStepState.Running;
                break;
        }
        SelectedTab = task switch
        {
            "extract" => WorkflowTabs.Extract,
            "translate" => WorkflowTabs.Translate,
            "cloud_export" => WorkflowTabs.Translate,
            "cloud_import" => WorkflowTabs.Translate,
            "external_translation_import" => WorkflowTabs.Translate,
            "patch" => WorkflowTabs.Patch,
            _ => SelectedTab,
        };

        StepStatusLine = task switch
        {
            "analyze" => "Đang chạy: Phân tích game read-only…",
            "extract" => "Đang chạy: Lấy text (extract)…",
            "translate" => "Đang chạy: Dịch tự động…",
            "cloud_export" => "Đang chạy: Tạo gói Cloud Repair…",
            "cloud_import" => "Đang chạy: Kiểm tra Cloud Repair…",
            "external_translation_import" => "Đang chạy: Đối chiếu bản dịch cũ…",
            "patch" => "Đang chạy: Tạo bản Việt hóa…",
            _ => StepStatusLine,
        };
        TranslateButtonGreen = false;
    }

    private async void RunExtract()
    {
        RefreshGameFolderBoundary();
        if (!string.IsNullOrEmpty(_gameFolderBoundaryMessage)) return;
        if (Busy && _runningTask == "analyze") { DeferExtractUntilDetected(); return; }
        if (CsvEditorSaving && !await WaitForCsvEditorSaveAsync()) return;
        if (CsvEditorDirty && !await SaveCsvEditorAsync()) return;
        if (Busy) return;
        if (string.IsNullOrWhiteSpace(InputPath))
        {
            // 0.1.44: with no game chosen the main button IS "Chọn thư mục game": open the picker straight away (a data file stays reachable from the menu).
            StatusText = "Chưa chọn game";
            SelectedTab = WorkflowTabs.Extract;
            if (ChooseInputCommand.CanExecute(null)) ChooseInput();
            return;
        }
        if (string.IsNullOrWhiteSpace(OutputPath))
        {
            AppendLog("Chọn nơi lưu bản dịch trước khi lấy text.");
            StatusText = "Chưa chọn nơi lưu bản dịch";
            return;
        }
        if (DeferExtractUntilDetected()) return;
        if (!EnsureNoInterruptedInstall(InputPath)) return;
        // 0.1.49: replacing a translated CSV needs the person's yes (default: keep).  A view-only list (tool missing) is written apart and asks nothing.
        if (!RenpyToolNoticeVisible && !ConfirmReplacingTranslation()) { AppendLog("Giữ nguyên bản dịch đang có; chưa lấy text lại."); return; }
        InvalidatePatchSourceState(csvRevisionChanged: true);
        BeginTask("extract", new
        {
            src = InputPath,
            @out = OutputPath,
            mode = "deep",
            level = ExtractLevel,
            separate_review = true,   // always on, whatever an older preference stored
            renpy_sdk_path = RenpySdkPath,
            renpy_sdk_action = RenpySdkRecovery.WorkerAction(RenpySdkAction),
        }, RenpySdkAction == "download" ? "Đang tải công cụ Ren’Py rồi lấy text…" : "Đang lấy text…");
    }

    /// <summary>Test seam for the question below; the default dialog's safe button is "Giữ bản dịch".</summary>
    internal Func<string, bool>? ConfirmReExtractOverride;

    private bool ConfirmReplacingTranslation()
    {
        var csv = Path.Combine(WorkflowStatus.ResolvePackageDir(OutputPath), "translation.csv");
        if (!File.Exists(csv) || !WorkflowStatus.HasTranslations(csv)) return true;
        const string question = "Nơi lưu này đã có bản dịch. Lấy text lại sẽ thay tệp bản dịch bằng bản mới chưa dịch.\n\nTrước khi ghi, VNText sao lưu bản dịch cũ vào thư mục ban_sao_ban_dich trong nơi lưu. Bạn có muốn lấy text lại không?";
        if (ConfirmReExtractOverride is { } confirm) return confirm(question);
        if (Application.Current?.MainWindow is not MainWindow) return true;      // no product window (headless harness): the worker still makes the copy
        return AppDialogService.Risky("Lấy lại text", "Giữ bản dịch", () => AppDialogService.Show(UiText.Translate(question), UiText.Translate("Lấy text lại"), MessageBoxButton.YesNo, MessageBoxImage.Warning)) == MessageBoxResult.Yes;
    }

    private void RunRenpySdkAction(string action)
    {
        RenpySdkAction = action;
        RenpySdkError = "";
        RunExtract();
    }

    private async void RunTranslate()
    {
        if (CsvEditorSaving && !await WaitForCsvEditorSaveAsync()) return;
        if (CsvEditorDirty && !await SaveCsvEditorAsync()) return;
        if (Busy) return;
        SelectedTab = WorkflowTabs.Translate;
        var csv = ResolveActiveCsvPath();
        if (string.IsNullOrWhiteSpace(csv))
        {
            AppendLog("Chọn thư mục gói dịch trước khi dịch.");
            StatusText = "Chưa chọn nơi lưu bản dịch";
            return;
        }
        StatusText = "Đang kiểm tra gói dịch…";
        CsvValidationResult validation;
        try
        {
            validation = await Task.Run(() => CsvPackageValidator.Validate(csv, requireTranslations: false));
        }
        catch (Exception ex)
        {
            AppendLog($"Không kiểm tra được gói dịch: {ex.Message}");
            StatusText = "Lỗi kiểm tra gói";
            return;
        }
        var imageOnly = !validation.Ok && validation.Message == CsvPackageValidator.NoDataRowsMessage && IsImageOnlyPackage;
        if (!validation.Ok && !imageOnly)
        {
            AppendLog($"Chưa thể dịch {csv}: {validation.Message}");
            StatusText = "Bản dịch chưa sẵn sàng";
            return;
        }
        TranslateButtonGreen = false;
        BeginTask("translate", BuildTranslateParameters(csv), "Đang nạp bộ dịch…");
    }

    private void ExportCloudRepairPackage()
    {
        SelectedTab = WorkflowTabs.Translate;
        var csv = ResolveActiveCsvPath();
        var validation = CsvPackageValidator.Validate(csv);
        if (!validation.Ok)
        {
            AppendLog($"Cloud Repair: {validation.Message}");
            StatusText = "Chưa thể tạo gói Cloud Repair";
            ShowToast($"Không thể tạo gói Cloud Repair: {validation.Message}", "warning");
            return;
        }
        if (!string.Equals(Path.GetFileName(csv), "translation.csv", StringComparison.OrdinalIgnoreCase))
        {
            const string message = "Cloud Repair cần tệp translation.csv của gói hiện tại.";
            AppendLog(message);
            StatusText = "Chưa thể tạo gói Cloud Repair";
            ShowToast(message, "warning");
            return;
        }

        var packageDir = Path.GetDirectoryName(csv);
        if (string.IsNullOrWhiteSpace(packageDir))
        {
            const string message = "Không xác định được thư mục gói translation.csv.";
            AppendLog(message);
            StatusText = "Chưa thể tạo gói Cloud Repair";
            ShowToast(message, "warning");
            return;
        }

        var outputZip = PickCloudRepairPackagePath();
        if (string.IsNullOrWhiteSpace(outputZip))
            return;

        CloudRepairPackageReady = false;
        CloudRepairPackagePath = outputZip;
        BeginTask(
            "cloud_export",
            new
            {
                cloud_action = "export",
                package_dir = packageDir,
                output_zip = outputZip,
            },
            "Đang tạo gói Cloud Repair…",
            workerTask: "patch");
    }

    private void BeginCloudRepairImport(string resultCsv)
    {
        if (string.IsNullOrWhiteSpace(CloudRepairPackagePath) || !File.Exists(CloudRepairPackagePath))
        {
            const string message = "Hãy xuất gói dịch bên ngoài ở tab Dịch trước khi chọn bản dịch kết quả.";
            AppendLog(message);
            StatusText = "Chưa có gói Cloud Repair";
            ShowToast(message, "warning");
            return;
        }

        var activeCsv = ResolveActiveCsvPath();
        var packageDir = Path.GetDirectoryName(activeCsv);
        if (string.IsNullOrWhiteSpace(packageDir) || !File.Exists(Path.Combine(packageDir, "manifest.json")))
        {
            const string message = "Thiếu manifest.json của gói hiện tại; không thể nhận kết quả Cloud Repair.";
            AppendLog(message);
            StatusText = "Thiếu manifest gói";
            ShowToast(message, "warning");
            return;
        }

        var outputCsv = Path.Combine(packageDir, "translation.cloud_repair.csv");
        _pendingCloudRepairImportOutputPath = outputCsv;
        BeginTask(
            "cloud_import",
            new
            {
                cloud_action = "import",
                package_zip = CloudRepairPackagePath,
                result_csv = resultCsv,
                output_csv = outputCsv,
            },
            "Đang kiểm tra kết quả Cloud Repair…",
            workerTask: "patch");
    }

    internal string TestPendingExternalImportTarget => _pendingExternalTranslationImportTargetPath;
    internal void TestImportExistingTranslation() => ImportExistingTranslation();

    private async void ImportExistingTranslation()
    {
        if (CsvEditorSaving && !await WaitForCsvEditorSaveAsync()) return;
        if (CsvEditorDirty && !await SaveCsvEditorAsync()) return;
        if (Busy) return;
        SelectedTab = WorkflowTabs.Translate;
        // The target is the package the person is working on: the same CSV Translate/Export/Patch use (the selected, validated one), and only
        // without such a selection the package derived from the output folder.  The file's own manifest.json is still required beside it.
        var targetCsv = ResolveActiveCsvPath();
        var packageDir = Path.GetDirectoryName(targetCsv) ?? WorkflowStatus.ResolvePackageDir(OutputPath);
        if (!File.Exists(targetCsv) || !File.Exists(Path.Combine(packageDir, "manifest.json")))
        {
            const string message = "Hãy extract gói hiện tại trước khi nhập bản dịch cũ.";
            AppendLog(message);
            StatusText = "Chưa có gói hiện tại";
            ShowToast(message, "warning");
            return;
        }

        var sourceCsv = _pathPicker.PickTranslationCsvFile(ImportTranslatedCsvPickerTitle);
        if (string.IsNullOrWhiteSpace(sourceCsv))
            return;
        if (string.Equals(Path.GetFullPath(targetCsv), Path.GetFullPath(sourceCsv), StringComparison.OrdinalIgnoreCase))
        {
            const string message = "Hãy chọn translation.csv từ gói cũ, không phải gói hiện tại.";
            AppendLog(message);
            StatusText = "Chưa chọn bản dịch cũ";
            ShowToast(message, "warning");
            return;
        }

        _pendingExternalTranslationImportTargetPath = targetCsv;
        AppendLog($"Nhập bản dịch cũ vào gói: {targetCsv}");      // the target is shown, never implied
        BeginTask(
            "external_translation_import",
            new
            {
                cloud_action = "external_import",
                target_csv = targetCsv,
                source_csv = sourceCsv,
            },
            "Đang đối chiếu bản dịch cũ…",
            workerTask: "patch");
    }

    private async void RunPatch()
    {
        if (CsvEditorSaving && !await WaitForCsvEditorSaveAsync()) return;
        if (CsvEditorDirty && !await SaveCsvEditorAsync()) return;
        if (Busy) return;
        if (!ReadyForPatch && CanPatchSafeSubset)
        {
            RunPatchSafeSubset();
            return;
        }
        SelectedTab = WorkflowTabs.Patch;
        if (string.IsNullOrWhiteSpace(InputPath))
        {
            AppendLog("Chọn thư mục game trước khi tạo bản Việt hóa.");
            StatusText = "Chưa chọn game";
            return;
        }
        if (!EnsureNoInterruptedInstall(InputPath)) return;
        if (!ValidateTranslationCsv(silent: false))
        {
            StatusText = "Bản dịch chưa hợp lệ";
            AppDialogService.Show(UiText.Msg("Chưa thể tạo bản Việt hóa: tệp bản dịch chưa hợp lệ. {0} Cách xử lý: mở «Sửa bản dịch», sửa các dòng báo lỗi rồi bấm Tạo bản Việt hóa lại.", CsvValidationMessage),
                "Tạo bản Việt hóa", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        if (!RunPatchPreflight(silent: false))
        {
            StatusText = "Không có dòng hợp lệ để tạo bản Việt hóa";
            AppDialogService.Show(UiText.Msg("Chưa thể tạo bản Việt hóa: không có dòng nào đủ điều kiện. {0} Cách xử lý: dịch hoặc duyệt thêm dòng trong bản dịch rồi bấm Tạo bản Việt hóa lại.", PatchPreflightMessage),
                "Tạo bản Việt hóa", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        while (PatchBlockedCount > 0)
        {
            var choice = PatchIssueText.ConfirmPatch(PatchConfirmMessage());
            if (choice == 1) break;
            if (choice != 2) return;
            var list = PatchSkippedListText();
            if (PatchIssueText.ShowList(list)) { OpenCsvPatchSkipped(); return; }
        }
        ClearPatchFailure();
        var csv = ResolveActiveCsvPath();
        var manifest = Path.Combine(Path.GetDirectoryName(csv)!, "manifest.json");
        BeginTask("patch", new
        {
            src = InputPath,
            @out = OutputPath,
            csv_path = csv,
            manifest_path = manifest,
            partial_override = true,
            replacement_font = _replacementFont,
            image_overlay_spec = _imageOverlaySpec,
            font_scale = PatchFontScaleParameter,
        }, "Đang tạo bản Việt hóa…");
    }

    /// <summary>
    /// The explicit Owner-confirmed action for a PARTIAL extraction / pending rows: offered only while the normal Patch is not ready, there is a CSV with
    /// translated rows and nothing is running.  It never replaces the normal Patch; the Python gate keeps every per-row check.
    /// </summary>
    public bool CanPatchSafeSubset => !Busy && !CsvEditorSaving && !CsvEditorDirty && !ReadyForPatch && _hasTranslations && !string.IsNullOrWhiteSpace(InputPath);
    public bool ShowSafeSubsetPatch => !ReadyForPatch && _hasTranslations && !string.IsNullOrWhiteSpace(InputPath);
    private void RaiseSafeSubsetPatch()
    {
        RunPatchSafeSubsetCommand?.RaiseCanExecuteChanged();
        Raise(nameof(CanPatchSafeSubset)); Raise(nameof(ShowSafeSubsetPatch));
    }

    private void RunPatchSafeSubset()
    {
        if (!CanPatchSafeSubset) return;
        SelectedTab = WorkflowTabs.Patch;
        if (!ValidateTranslationCsv(silent: false))
        {
            StatusText = "Bản dịch chưa hợp lệ";
            return;
        }
        var csv = ResolveActiveCsvPath();
        var manifest = Path.Combine(Path.GetDirectoryName(csv)!, "manifest.json");
        var preflight = PatchPreflightService.Run(csv, manifest, partialOverride: true);
        RecordPatchPreflight(preflight);
        PatchEligibleCount = preflight.Eligible; PatchBlockedCount = preflight.Blocked;
        PatchPreflightMessage = preflight.DetailMessage;
        if (!preflight.Ok || preflight.Eligible <= 0)
        {
            StatusText = "Chưa có dòng đủ điều kiện";
            AppendLog(UiText.Msg("Không có dòng nào đủ điều kiện để đưa vào bản Việt hóa an toàn. Hãy dịch hoặc duyệt thêm dòng trong bản dịch; sẽ không tạo bản Việt hóa rỗng. {0}", preflight.Error ?? preflight.Summary), "WARN");
            AppDialogService.Show(UiText.Msg("Không có dòng nào đủ điều kiện để đưa vào bản Việt hóa an toàn. Hãy dịch hoặc duyệt thêm dòng trong bản dịch; sẽ không tạo bản Việt hóa rỗng."),
                "Bản Việt hóa phần an toàn", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        if (AppDialogService.Show(
                UiText.Msg("Chỉ đưa vào bản Việt hóa {0} dòng đủ điều kiện (đã dịch và qua mọi kiểm tra). {1} dòng còn lại bị bỏ qua và game giữ nguyên các dòng đó; đây KHÔNG phải bản Việt hóa đầy đủ.", preflight.Eligible, preflight.Blocked),
                "Bản Việt hóa phần an toàn", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes)
            return;
        BeginTask("patch", new
        {
            src = InputPath,
            @out = OutputPath,
            csv_path = csv,
            manifest_path = manifest,
            partial_override = true,
            replacement_font = _replacementFont,
            image_overlay_spec = _imageOverlaySpec,
            font_scale = PatchFontScaleParameter,
        }, "Đang tạo bản Việt hóa phần an toàn…");
    }

    private string ResolveActiveCsvPath()
    {
        // Selection is independent of Patch validation. CSV-editor loading clears that
        // result; falling back here silently acts on another package. Each action still
        // validates the selected file and its manifest before reading or writing it.
        if (!string.IsNullOrWhiteSpace(TranslationCsvPath))
            return TranslationCsvPath;
        return Path.Combine(WorkflowStatus.ResolvePackageDir(OutputPath), "translation.csv");
    }

    private object BuildTranslateParameters(string csvPath) => new
    {
        @out = OutputPath,
        csv_path = csvPath,
        overwrite = OverwriteTranslation,
        human_review_required = HumanReviewRequired,
        model = "ct2",
        model_dir = TranslationModelDir,
    };

    /// <summary>
    /// The line under the CSV describes the CURRENT run while a translate task is running.  The terminal text of the previous
    /// (cancelled) run is history: its safe-row count stays visible as a fact about the file, but never as the current status.
    /// </summary>
    internal void ShowTranslateRunningState()
    {
        CsvValidationMessage = _translatePackageRowCount > 0
            ? UiText.Msg("Đang dịch — {0}/{1} dòng đã có bản dịch an toàn từ trước; kết quả mới hiện khi tác vụ xong.", _translatePackageTranslatedCount.ToString("N0"), _translatePackageRowCount.ToString("N0"))
            : "Đang dịch…";
    }

    internal void TestShowTranslateRunningState(int translated, int rows) { _translatePackageTranslatedCount = translated; _translatePackageRowCount = rows; ShowTranslateRunningState(); }
    internal void TestRefreshTranslateReadiness(bool cancelledSummary) => RefreshTranslateReadiness(cancelledSummary: cancelledSummary);

    private void BeginTask(string task, object parameters, string statusLabel, string? workerTask = null)
    {
        if (Busy) return;
        _cancelWatchdog?.Cancel();
        _cancelWatchdog?.Dispose();
        _cancelWatchdog = null;
        _activeTaskId = $"task-{Guid.NewGuid():N}";
        Interlocked.Increment(ref _taskStartGeneration);
        _completionHandledKey = null;
        _translateLastRunCancelled = false;
        _runningTask = task;
        RefreshResourcesActive();
        BeginTaskLog(_activeTaskId, task, statusLabel);
        _lastCompletedTask = null;
        ClearDiagnostic();
        if (task == "patch")
        {
            PatchDeliveryReady = false;
            PatchDeliveryLabel = "";
            PatchInstallInstructions = "";
        }
        Busy = true;
        RaiseImageWorkspaceTaskState();
        StatusText = statusLabel;
        ApplyRunningNav(task);
        ProgressSubtitle = "Đang bắt đầu…";
        ProgressPercent = 0;
        if (task is "extract" or "analyze")
        {
            _extractProgressStep = statusLabel; _extractProgressItem = ""; _extractProgressEta = "";
            Raise(nameof(ExtractProgressStep)); Raise(nameof(ExtractProgressItem)); Raise(nameof(ExtractProgressHasItem)); Raise(nameof(ExtractProgressEta)); Raise(nameof(ExtractProgressHasEta));
            _extractTaskStopwatch.Restart(); Raise(nameof(ExtractProgressElapsed));
            StartWorkflowElapsedTimer();
        }
        else if (task == "patch")
        {
            _patchProgressStep = statusLabel; _patchProgressItem = ""; _patchProgressEta = "";
            Raise(nameof(PatchProgressStep)); Raise(nameof(PatchProgressItem)); Raise(nameof(PatchProgressEta)); Raise(nameof(PatchProgressHasEta));
            _patchTaskStopwatch.Restart(); Raise(nameof(PatchProgressElapsed));
            StartWorkflowElapsedTimer();
        }
        if (OwnsTranslateProgressTask(task))
        {
            _translateProgressStep = statusLabel;
            _translateProgressItem = "";
            _translateProgressEta = "";
            Raise(nameof(TranslateProgressStep)); Raise(nameof(TranslateProgressItem)); Raise(nameof(TranslateProgressHasItem)); Raise(nameof(TranslateProgressEta)); Raise(nameof(TranslateProgressHasEta));
            _translateTaskStopwatch.Restart();
            _translateElapsedTimer ??= new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
            _translateElapsedTimer.Tick -= OnTranslateElapsedTick;
            _translateElapsedTimer.Tick += OnTranslateElapsedTick;
            _translateElapsedTimer.Start();
            _translateProgressRunning = true;
            Raise(nameof(TranslateProgressElapsed));
        }
        SetOwnedProgress(task, 0, statusLabel);
        AppendLog($"Gửi lệnh: {task}");
        try
        {
            _worker.RunTask(_activeTaskId, workerTask ?? task, parameters);
            if (task == "translate") ShowTranslateRunningState();
        }
        catch (Exception ex)
        {
            Busy = false;
            _runningTask = null; RefreshResourcesActive();
            AppendLog($"Lỗi gửi task: {ex.Message}");
            if (!_worker.IsAlive) { _ = InitializeWorkerAsync(); AppendLog("Worker đang được khởi động lại; hãy thử lại sau vài giây."); }
            StatusText = "Lỗi";
            StepStatusLine = UiText.Msg("Lỗi — {0}", ex.Message);
            RefreshWorkflow();
        }
    }

    private void OnTranslateElapsedTick(object? sender, EventArgs e) => Raise(nameof(TranslateProgressElapsed));

    private void StartWorkflowElapsedTimer()
    {
        _workflowElapsedTimer ??= new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _workflowElapsedTimer.Tick -= OnWorkflowElapsedTick;
        _workflowElapsedTimer.Tick += OnWorkflowElapsedTick;
        _workflowElapsedTimer.Start();
    }

    private void OnWorkflowElapsedTick(object? sender, EventArgs e)
    {
        if (_extractTaskStopwatch.IsRunning) Raise(nameof(ExtractProgressElapsed));
        if (_patchTaskStopwatch.IsRunning) Raise(nameof(PatchProgressElapsed));
    }

    private static bool OwnsTranslateProgressTask(string? task) => task is
        "translate" or "image_batch" or "image_render" or "cloud_export" or "cloud_import" or "external_translation_import";

    private void CancelTask()
    {
        if (!Busy) return;
        AppendLog("Yêu cầu hủy tác vụ…");
        SetTaskLifecycleStatus("Đang hủy…");
        ProgressSubtitle = "Đã yêu cầu hủy; đang chờ tác vụ xác nhận…";
        var taskId = _activeTaskId;
        SetOwnedProgress(_runningTask, text: ProgressSubtitle);
        try
        {
            _worker.Cancel(taskId);
            _cancelWatchdog?.Cancel();
            _cancelWatchdog?.Dispose();
            _cancelWatchdog = new CancellationTokenSource();
            _ = WatchCancelTimeoutAsync(taskId, _cancelWatchdog.Token);
        }
        catch (Exception ex)
        {
            SetTaskLifecycleStatus("Chưa gửi được yêu cầu hủy");
            AppendLog($"Không gửi được yêu cầu hủy: {ex.Message}");
        }
    }

    internal const int CancelGraceSeconds = 10;
    internal const int ExitHardLimitSeconds = 15;

    private void CancelAndExit()
    {
        if (!Busy) return;
        _exitAfterTask = true;
        CancelTask();
        // Exit must finish even if the cancel request is never honored: force-stop the worker, then leave regardless.
        _ = ForceExitAfterLimitAsync();
    }

    private async Task ForceExitAfterLimitAsync()
    {
        try { await Task.Delay(TimeSpan.FromSeconds(ExitHardLimitSeconds)).ConfigureAwait(false); } catch { return; }
        var dispatcher = Application.Current?.Dispatcher;
        void Leave()
        {
            if (!_exitAfterTask) return;
            AppendLog("Thoát: worker không dừng đúng hạn; dừng cưỡng bức.");
            _worker.ForceStopWorker();
            _exitAfterTask = false;
            ExitAfterTaskRequested?.Invoke(this, EventArgs.Empty);
        }
        if (dispatcher is null) Leave();
        else if (!dispatcher.HasShutdownStarted) _ = dispatcher.BeginInvoke(new Action(Leave));
    }

    /// <summary>Immediate exit path for a second click on X while a cancel is already pending or the worker is hung.</summary>
    internal void ForceExitNow()
    {
        AppendLog("Thoát ngay theo yêu cầu: dừng cưỡng bức worker.");
        _exitAfterTask = false;
        _worker.ForceStopWorker();
        ExitAfterTaskRequested?.Invoke(this, EventArgs.Empty);
    }

    private async Task RestartWorkerAfterForcedStopAsync()
    {
        await Task.Delay(TimeSpan.FromSeconds(1)).ConfigureAwait(true);
        if (_exitAfterTask || _worker.IsAlive) return;
        await InitializeWorkerAsync().ConfigureAwait(true);
    }

    internal bool CancelRequestedPending => _cancelWatchdog is not null;

    private void FinishCancelAndExit()
    {
        if (!_exitAfterTask) return;
        _exitAfterTask = false;
        ExitAfterTaskRequested?.Invoke(this, EventArgs.Empty);
    }

    private void MarkTaskTerminal(string taskId)
    {
        if (string.IsNullOrWhiteSpace(taskId) || !_terminalTaskIds.Add(taskId)) return;
        _terminalTaskIdOrder.Enqueue(taskId);
        while (_terminalTaskIdOrder.Count > 512)
            _terminalTaskIds.Remove(_terminalTaskIdOrder.Dequeue());
    }

    private async Task WatchCancelTimeoutAsync(string taskId, CancellationToken token)
    {
        try { await Task.Delay(TimeSpan.FromSeconds(CancelGraceSeconds), token).ConfigureAwait(false); }
        catch (OperationCanceledException) { return; }
        var dispatcher = Application.Current?.Dispatcher;
        if (dispatcher is null)
        {
            ReportCancelTimeout(taskId, token);
            return;
        }
        if (dispatcher.HasShutdownStarted || dispatcher.HasShutdownFinished) return;
        _ = dispatcher.BeginInvoke(new Action(() =>
        {
            ReportCancelTimeout(taskId, token);
        }));
    }

    private void ReportCancelTimeout(string taskId, CancellationToken token)
    {
        if (!token.IsCancellationRequested && Busy
            && string.Equals(taskId, _activeTaskId, StringComparison.Ordinal))
        {
            SetTaskLifecycleStatus("Tác vụ không phản hồi yêu cầu hủy; đang dừng cưỡng bức");
            ProgressSubtitle = $"Chưa có kết quả sau {CancelGraceSeconds} giây; dừng tác vụ. Dữ liệu đã lưu trước đó được giữ nguyên.";
            SetOwnedProgress(_runningTask, text: ProgressSubtitle);
            AddTaskProgress(taskId, ProgressSubtitle);
            if (_worker.ForceStopWorker())      // the exit handler publishes the terminal "cancelled" event, releasing the task
                _ = RestartWorkerAfterForcedStopAsync();
        }
    }

}
