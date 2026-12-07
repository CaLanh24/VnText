using VNText.Studio.App.Services;

namespace VNText.Studio.App.ViewModels;

/// <summary>
/// 0.1.37 step guidance (external UX review: a newcomer could not tell the order of the four steps or what to press after one finished).
/// The sidebar lists the steps in order (Lấy text → Dịch → Sửa bản dịch → Tạo bản Việt hóa) without numbers and shows a check after a step that is done, and a
/// "Tiếp: …→" button on the page header jumps to the next step.  Presentation only: no state of the workflow itself changes here.
/// </summary>
public sealed partial class MainViewModel
{
    public RelayCommand NextStepCommand { get; private set; } = null!;

    /// <summary>0.1.48: the package on disk was extracted from the source that is selected now.</summary>
    private bool _extractSourceMatches;

    private void InitGuide()
    {
        NextStepCommand = new RelayCommand(_ => { var target = NextStepTarget(); if (target is not null) NavigateTab(target); }, _ => !Busy && NextStepTarget() is not null);
        PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is nameof(ExtractStepState) or nameof(TranslateStepState) or nameof(PatchStepState) or nameof(SelectedTab)
                or nameof(Busy) or nameof(ReadyForPatch) or nameof(CsvEditorDirty) or nameof(RenpyToolNoticeVisible) or nameof(RenpyToolChecking) or nameof(TranslationCsvPath) or nameof(OutputPath))
                RaiseGuide();
        };
    }

    private void RaiseGuide()
    {
        Raise(nameof(StepMark1)); Raise(nameof(StepMark2)); Raise(nameof(StepMark3)); Raise(nameof(StepMark4));
        Raise(nameof(NextStepLabel)); Raise(nameof(HasNextStep));
        Raise(nameof(ExtractRunPrimaryVisible)); Raise(nameof(ExtractRerunVisible)); Raise(nameof(TranslateRerunVisible)); Raise(nameof(TranslateStartPrimaryVisible));
        NextStepCommand?.RaiseCanExecuteChanged();
    }

    private static string Mark(string state) => state == WorkflowStepState.Done ? "✓" : "";   // no step numbers on the sidebar (Owner 2026-11-27): only a check once a step is done
    public string StepMark1 => Mark(ExtractStepState);
    public string StepMark2 => Mark(TranslateStepState);
    /// <summary>Editing the translation is optional and has no state of its own: it counts as done once the whole chain reached the last step.</summary>
    public string StepMark3 => Mark(PatchStepState);
    public string StepMark4 => Mark(PatchStepState);

    /// <summary>The tab the person should visit next, or null when the current page is not a finished step.</summary>
    internal string? NextStepTarget()
    {
        // 0.1.48: a result of another game or output (or none) offers no next step; while the page asks for the Ren'Py tool that is the only main action.
        if (!_extractSourceMatches) return null;
        if (SelectedTab == WorkflowTabs.Extract && (RenpyToolNoticeVisible || RenpyToolChecking)) return null;
        // Translate / edit: a picked CSV that is not this package's translation.csv is a different result.
        if (SelectedTab is WorkflowTabs.Translate or WorkflowTabs.EditCsv && !string.IsNullOrWhiteSpace(TranslationCsvPath)
            && !SameCsvPath(TranslationCsvPath, System.IO.Path.Combine(WorkflowStatus.ResolvePackageDir(_csvValidationOk ? System.IO.Path.GetDirectoryName(TranslationCsvPath)! : OutputPath), "translation.csv"))) return null;
        if (SelectedTab == WorkflowTabs.Extract && ExtractStepState == WorkflowStepState.Done) return WorkflowTabs.Translate;
        if (SelectedTab == WorkflowTabs.Translate && TranslateStepState == WorkflowStepState.Done) return WorkflowTabs.EditCsv;
        if (SelectedTab == WorkflowTabs.EditCsv && ReadyForPatch && !CsvEditorDirty) return WorkflowTabs.Patch;
        return null;
    }

    internal void TestSetSteps(string tab, string extract, string translate, string patch, bool readyForPatch)
    {
        _extractSourceMatches = true;
        SelectedTab = tab; ExtractStepState = extract; TranslateStepState = translate; PatchStepState = patch; ReadyForPatch = readyForPatch;
        RaiseGuide();
    }

    public bool HasNextStep => NextStepTarget() is not null;

    /// <summary>When the header offers the next step it is the page's one main action; running this step again becomes secondary.</summary>
    public bool ExtractRerunVisible => !RenpyToolNoticeVisible && HasNextStep;
    public bool TranslateRerunVisible => HasNextStep;
    public bool TranslateStartPrimaryVisible => !TranslateRerunVisible;

    public string NextStepLabel => NextStepTarget() switch
    {
        WorkflowTabs.Translate => UiText.Translate("Tiếp: Dịch →"),
        WorkflowTabs.EditCsv => UiText.Translate("Tiếp: Sửa bản dịch →"),
        WorkflowTabs.Patch => UiText.Translate("Tiếp: Tạo bản Việt hóa →"),
        _ => "",
    };
}
