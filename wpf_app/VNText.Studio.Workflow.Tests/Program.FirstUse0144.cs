using VNText.Studio.App.Services;
using VNText.Studio.App.ViewModels;

namespace VNText.Studio.Workflow.Tests;

/// <summary>0.1.44: the first Vietnamese-ization flow.  Synthetic state only.</summary>
internal static partial class Program
{
    private static void FirstUse0144_MainButtonOpensThePickerWhenThereIsNoGame()
    {
        var picker = new FakePathPicker();
        using var worker = new PythonWorkerHost();
        using var vm = new MainViewModel(picker, worker, startWorker: false);
        AssertEqual("Chọn thư mục game", vm.ExtractRunLabel);
        AssertEqual(false, vm.RenpyToolNoticeVisible);                       // nothing chosen, nothing to warn about
        vm.RunExtractCommand.Execute(null);
        AssertEqual(1, picker.InputPicks);                                   // the main button opened the picker itself
    }
}
