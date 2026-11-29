namespace VNText.Studio.App.ViewModels;

/// <summary>0.1.44 first-use flow: the main button names what it will do, and a missing Ren'Py tool is announced right after the game is recognised.</summary>
public sealed partial class MainViewModel
{
    private bool _renpyToolReady;

    /// <summary>"Chọn thư mục game" until a source exists, then "Lấy text".</summary>
    public string ExtractRunLabel => string.IsNullOrWhiteSpace(InputPath) ? "Chọn thư mục game" : RenpyToolNoticeVisible ? "Chỉ xuất để xem" : "Lấy text";

    /// <summary>0.1.45: the missing tool changes the label, the status line and the analysis sentence together, so nothing says "ready" beside the warning.</summary>
    private void RaiseRenpyToolNotice()
    {
        Raise(nameof(RenpyToolNoticeVisible)); Raise(nameof(RenpyToolNoticeText));
        Raise(nameof(ExtractRunLabel)); Raise(nameof(ExtractStatusText)); Raise(nameof(AnalyzeNextActionText));
    }

    /// <summary>A Ren'Py game was recognised but the Ren'Py tool is not on this machine (and the person has not chosen to go on without it).</summary>
    public bool RenpyToolNoticeVisible =>
        !string.IsNullOrWhiteSpace(InputPath) && RenpySdkOptionsVisible && !_renpyToolReady && RenpySdkAction is "auto" or "missing" or "error";

    public string RenpyToolNoticeText =>
        "Game này dùng Ren'Py nhưng máy chưa có công cụ Ren'Py. Nếu lấy text ngay, chỉ xuất được các dòng để xem (chưa dịch được). Cài hoặc chọn công cụ trước để lấy đủ text.";
}
