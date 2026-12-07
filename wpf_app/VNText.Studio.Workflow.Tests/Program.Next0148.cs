using System.IO;
using System.Reflection;
using VNText.Studio.App.Services;
using VNText.Studio.App.ViewModels;

namespace VNText.Studio.Workflow.Tests;

/// <summary>0.1.48: "Tiếp" is offered only for the result of the game and output selected now, and never beside the missing-tool action.  Synthetic folders.</summary>
internal static partial class Program
{
    private static void Next0148_OnlyTheCurrentGamesResultOffersTheNextStep()
    {
        var root = Path.Combine(Path.GetTempPath(), "vntext-next0148-" + Guid.NewGuid().ToString("N"));
        string Game(string name) { var path = Path.Combine(root, name); Directory.CreateDirectory(path); return path; }
        string Package(string name, string? source, int main = 3)
        {
            var path = Path.Combine(root, name);
            Directory.CreateDirectory(path);
            File.WriteAllText(Path.Combine(path, "translation.csv"), "key,source_text,translation\na,Hello,\n");
            File.WriteAllText(Path.Combine(path, "manifest.json"), "{\"entries\":[]}");
            var recorded = source is null ? "" : ",\"source_path\":\"" + source.Replace("\\", "\\\\") + "\"";
            File.WriteAllText(Path.Combine(path, "extract_status.json"),
                "{\"complete\":" + (main > 0 ? "true" : "false") + ",\"status\":\"" + (main > 0 ? "COMPLETE" : "PARTIAL") + "\",\"main\":" + main + ",\"review\":0,\"errors\":0" + recorded + "}");
            return path;
        }
        try
        {
            var gameA = Game("gameA"); var gameB = Game("gameB");
            var packageA = Package("outA", gameA); var legacy = Package("legacy", null); var viewOnly = Package("viewonly", gameA, main: 0);
            var empty = Game("emptyOut");
            using var worker = new PythonWorkerHost();
            using var vm = new MainViewModel(new FakePathPicker(), worker, startWorker: false);
            void Select(string game, string output) { vm.SelectedTab = WorkflowTabs.Extract; vm.InputPath = game; vm.OutputPath = output; }

            Select(gameA, packageA);
            AssertTrue(vm.HasNextStep); AssertTrue(vm.ExtractRerunVisible); AssertTrue(!vm.ExtractRunPrimaryVisible);      // one main action: "Tiếp"
            Select(gameB, packageA);                                                   // another game, same output folder
            AssertTrue(!vm.HasNextStep); AssertTrue(vm.ExtractRunPrimaryVisible); AssertTrue(!vm.ExtractRerunVisible);
            Select(gameA, empty);                                                      // another output
            AssertTrue(!vm.HasNextStep);
            Select(gameA, viewOnly);                                                   // after "Xuất danh sách câu để xem"
            AssertTrue(!vm.HasNextStep);
            Select(gameA, legacy);                                                     // a package that does not say where it came from
            AssertTrue(!vm.HasNextStep);
            vm.SelectedTab = WorkflowTabs.Translate; AssertTrue(!vm.HasNextStep); AssertTrue(vm.TranslateStartPrimaryVisible);

            Select(gameA, packageA);
            vm.RenpyToolProbeOverride = () => Task.FromResult((false, ""));
            vm.ProbeRenpyToolAsync().GetAwaiter().GetResult();
            typeof(MainViewModel).GetProperty("RenpySdkOptionsVisible")!.GetSetMethod(true)!.Invoke(vm, new object[] { true });
            AssertTrue(vm.RenpyToolNoticeVisible);
            AssertTrue(!vm.HasNextStep);                                               // "Chuẩn bị công cụ Ren'Py" is the only main action
        }
        finally { try { Directory.Delete(root, true); } catch (IOException) { } }
    }

    private static void ReExtract0149_ATranslatedOutputIsNotReplacedWithoutYes()
    {
        var root = Path.Combine(Path.GetTempPath(), "vntext-reextract0149-" + Guid.NewGuid().ToString("N"));
        var game = Path.Combine(root, "game"); var output = Path.Combine(root, "out");
        Directory.CreateDirectory(game); Directory.CreateDirectory(output);
        var csv = Path.Combine(output, "translation.csv");
        File.WriteAllText(csv, "key,source_text,translation\na,Hello,Xin chao\n");
        var before = File.ReadAllText(csv);
        try
        {
            using var worker = new PythonWorkerHost();
            using var vm = new MainViewModel(new FakePathPicker(), worker, startWorker: false);
            vm.InputPath = game; vm.OutputPath = output;
            var asked = 0;
            vm.ConfirmReExtractOverride = question => { asked++; Require(question.Contains("ban_sao_ban_dich", StringComparison.Ordinal), "the question says where the copy goes"); return false; };
            vm.RunExtractCommand.Execute(null);
            for (var i = 0; i < 200 && asked == 0; i++) PumpFixture(20);
            AssertEqual(1, asked);
            AssertTrue(!vm.Busy);                                   // "no": nothing was started
            AssertEqual(before, File.ReadAllText(csv));
        }
        finally { try { Directory.Delete(root, true); } catch (IOException) { } }
    }
}
