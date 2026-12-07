using System.Text.Json;
using VNText.Studio.App.Services;

namespace VNText.Studio.App.ViewModels;

/// <summary>0.1.44 first-use flow: the main button names what it will do, and a missing Ren'Py tool is announced right after the game is recognised.</summary>
public sealed partial class MainViewModel
{
    private bool _renpyToolReady;
    private bool _renpyToolProbing;
    private Task? _renpyToolProbe;

    /// <summary>0.1.47: asks the machine whether the Ren'Py tool is usable (separate read-only process).  Tests replace it.</summary>
    internal Func<Task<(bool Ready, string Path)>>? RenpyToolProbeOverride;

    /// <summary>Until 0.1.46 only the Settings resource check set the flag, so a machine that already had the tool was told it was missing.</summary>
    internal Task ProbeRenpyToolAsync()
    {
        if (_renpyToolReady || _disposed != 0) return Task.CompletedTask;
        if (_renpyToolProbe is { IsCompleted: false }) return _renpyToolProbe;
        return _renpyToolProbe = RunRenpyToolProbeAsync();
    }

    private async Task RunRenpyToolProbeAsync()
    {
        _renpyToolProbing = true;
        RaiseRenpyToolNotice();
        var ready = false;
        var path = "";
        try
        {
            if (RenpyToolProbeOverride is { } probe) (ready, path) = await probe();
            else
            {
                var result = await BugReportProcess.RunAsync(new { }, TimeSpan.FromSeconds(60), "vntext.renpy_status_cli");
                ready = result.Ok && result.Json is { } json && json.TryGetProperty("ready", out var value) && value.ValueKind == JsonValueKind.True;
                path = result.Path;
            }
        }
        catch (Exception exc) when (exc is System.IO.IOException or InvalidOperationException or System.ComponentModel.Win32Exception or UnauthorizedAccessException)
        {
            AppendLog("Chưa kiểm tra được công cụ Ren'Py: " + exc.Message);
        }
        _renpyToolProbing = false;
        if (ready)
        {
            _renpyToolReady = true;
            if (RenpySdkAction is "auto" or "missing" or "error")
            {
                RenpySdkPath = path;
                RenpySdkAction = "existing";
                RenpySdkError = "";
            }
        }
        RaiseRenpyToolNotice();
    }

    /// <summary>True while the answer is not known yet for a recognised Ren'Py game: neither "ready" nor "missing" may be claimed.</summary>
    public bool RenpyToolChecking => !string.IsNullOrWhiteSpace(InputPath) && RenpySdkOptionsVisible && !_renpyToolReady && _renpyToolProbing;

    /// <summary>"Chọn thư mục game" until a source exists, then "Lấy text".</summary>
    public string ExtractRunLabel => string.IsNullOrWhiteSpace(InputPath) ? "Chọn thư mục game" : RenpyToolChecking ? "Đang kiểm tra công cụ…" : "Lấy text";

    /// <summary>A Ren'Py game was recognised but the Ren'Py tool is not on this machine (and the person has not chosen to go on without it).</summary>
    public bool RenpyToolNoticeVisible =>
        !string.IsNullOrWhiteSpace(InputPath) && RenpySdkOptionsVisible && !_renpyToolReady && !_renpyToolProbing && RenpySdkAction is "auto" or "missing" or "error";

    /// <summary>The normal primary button (hidden while the footer offers the tool instead).</summary>
    public bool ExtractRunPrimaryVisible => !RenpyToolNoticeVisible && !HasNextStep;

    public string RenpyToolNoticeText =>
        "Game này dùng Ren'Py nhưng máy chưa có công cụ Ren'Py. Chuẩn bị công cụ (tải một lần, được kiểm tra) hoặc chọn công cụ đã có để lấy đủ text.";

    /// <summary>0.1.45: the missing tool changes the label, the status line and the analysis sentence together, so nothing says "ready" beside the warning.</summary>
    private void RaiseRenpyToolNotice()
    {
        Raise(nameof(RenpyToolNoticeVisible)); Raise(nameof(RenpyToolNoticeText)); Raise(nameof(RenpyToolChecking)); Raise(nameof(ExtractRunPrimaryVisible));
        Raise(nameof(ExtractRunLabel)); Raise(nameof(ExtractStatusText)); Raise(nameof(AnalyzeNextActionText));
        RunExtractCommand?.RaiseCanExecuteChanged();
    }
}
