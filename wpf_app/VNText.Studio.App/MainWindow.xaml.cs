using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using VNText.Studio.App.ViewModels;
using VNText.Studio.App.Services;

namespace VNText.Studio.App;

public partial class MainWindow : Window
{
    private bool _layoutInitialized;
    private AppTray? _tray;
    private bool _explicitExit;
    private bool _allowDirtyExitOnce;
    private bool _closeDecisionPending;
    private bool _pendingUpdateOffer;

    // Journals: the wheel chains to the page at the log's first/last line; the Extract journal follows the live run only until the user
    // scrolls away, and following scrolls the log itself, never the page (see NestedScrollRouter).
    private void HookExtractLogFollow(MainViewModel vm)
    {
        var router = NestedScrollRouter.Attach(ExtractLogList);
        NestedScrollRouter.Attach(TranslateLogScrollViewer);
        NestedScrollRouter.Attach(PatchLogScrollViewer);
        vm.ExtractLogLines.CollectionChanged += (_, e) =>
        {
            if (ReferenceEquals(vm.ExtractLogShown, vm.ExtractLogLines)) router.NotifyAppended();
        };
        vm.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(MainViewModel.ExtractLogShown)) router.Reset();
        };
    }

    public MainWindow() : this(null) { }

    public IUpdatePresentation UpdatePresentation { get; }
    private UpdateWindow? _updateDialog;
    private readonly bool _presentationFixture;

    internal MainWindow(MainViewModel? viewModel, IUpdatePresentation? presentation = null)
    {
        var currentVm = viewModel ?? new MainViewModel();
        DataContext = currentVm;
        UpdatePresentation = presentation ?? new ViewModelUpdatePresentation(currentVm);
        _presentationFixture = presentation?.IsTestFixture == true;
        UiText.Install(); UiText.SetLanguage(currentVm.Language);
        InitializeComponent();
        HookCsvLayoutBudget();
        if (DataContext is MainViewModel vm)
        {
            vm.CompletionRequested += OnCompletionRequested;
            vm.ExitAfterTaskRequested += OnExitAfterTaskRequested;
            vm.JournalRequested += () => new JournalWindow(this,vm).ShowDialog();
            HookExtractLogFollow(vm);
            vm.InputChoiceRequested += ShowInputChoiceMenu;
            vm.CsvEditFocusedRequested += row =>
            {
                // "Sửa bản dịch": put the caret in the translation cell of the focused row.
                var column = CsvEditorGrid.Columns.OfType<DataGridBoundColumn>()
                    .FirstOrDefault(c => (c.Binding as System.Windows.Data.Binding)?.Path?.Path == "Translation");
                if (column is null) return;
                CsvEditorGrid.CurrentCell = new DataGridCellInfo(row, column);
                CsvEditorGrid.Focus();
                CsvEditorGrid.BeginEdit();
            };
            vm.ImageWorkspaceRequested += () =>
            {
                vm.NavigateTab(WorkflowTabs.Images);
            };
            vm.RestoreWindow(this);
            StateChanged += (_, _) => { if (WindowState == WindowState.Normal) vm.RefitWindow(this); };
            WindowState = !_presentationFixture && vm.StartMinimized ? WindowState.Minimized : WindowState.Maximized;
            UpdatePresentation.OfferRequested += OpenUpdateDialog;
            vm.ReleaseNotesRequested += OpenReleaseNotes;
            vm.UpdateSuccessRequested += version => ShowUpdateDialog(false, version);
            if (!_presentationFixture) Loaded += async (_, _) => await vm.CheckUpdatesOnStartupAsync();
            void ApplyScale()
            {
                UiAppearance.Scale = vm.UiScale;
                if (Content is FrameworkElement content)
                    content.LayoutTransform = new ScaleTransform(vm.UiScale, vm.UiScale);
            }
            var applyingPreferences = false;
            void ApplyPreferences()
            {
                if (applyingPreferences) return;
                applyingPreferences = true;
                try { UiText.SetLanguage(vm.Language); UiAppearance.Apply(vm.Theme, vm.BackgroundStrength); UiText.Apply(this); vm.RefreshLocalizedOptions(); }
                finally { applyingPreferences = false; }
            }
            ApplyScale(); ApplyPreferences();
            Activated += (_, _) =>
            {
                if (_pendingUpdateOffer && WindowState != WindowState.Minimized)
                { _pendingUpdateOffer=false; Dispatcher.BeginInvoke(new Action(OpenUpdateDialog)); }
            };
            Loaded += (_, _) =>
            {
                ApplyPreferences();
                Dispatcher.BeginInvoke(new Action(() => UiText.Apply(this)), System.Windows.Threading.DispatcherPriority.ContextIdle);
                if (!_presentationFixture && vm.StartMinimized && vm.CloseAction == "tray") HideToTray();
            };
            void HideToTray()
            {
                try { _tray ??= new AppTray(this, () => { _explicitExit=true; Close(); }); if (!_tray.Hide()) { Show(); WindowState=WindowState.Minimized; } }
                catch { Show(); WindowState=WindowState.Minimized; }
            }
            vm.PropertyChanged += (_, e) =>
            {
                if (e.PropertyName == nameof(vm.UiScale)) ApplyScale();
                // 0.1.44: a finished package must not wait below the fold: bring the install/open buttons into view and put the keyboard on "Cài trong VNText".
                if (e.PropertyName == nameof(vm.PatchDeliveryReady) && vm.PatchDeliveryReady)
                    Dispatcher.BeginInvoke(new Action(() => { PatchDeliveryInstructionsPanel.BringIntoView(); PatchInstallButton.Focus(); }), System.Windows.Threading.DispatcherPriority.Loaded);
                if (e.PropertyName is nameof(vm.Language) or nameof(vm.Theme) or nameof(vm.BackgroundStrength)) ApplyPreferences();
                if (e.PropertyName == nameof(vm.SelectedTab)) { PageScrollViewer.ScrollToTop(); Dispatcher.BeginInvoke(new Action(() => UiText.Apply(this)), System.Windows.Threading.DispatcherPriority.ContextIdle); }
            };
            Closing += async (_, e) =>
            {
                if (_closeDecisionPending)
                {
                    e.Cancel = true;
                    return;
                }
                if (!_presentationFixture && !_explicitExit && vm.CloseAction == "tray")
                {
                    e.Cancel=true; HideToTray(); return;
                }
                if (vm.Busy && !_forceCloseWorker)
                {
                    e.Cancel = true;
                    if (vm.CancelRequestedPending)
                    {
                        // Cancel already requested and not yet honored: the second close is a forced exit, never another wait.
                        vm.ForceExitNow();
                        return;
                    }
                    var cancelAndExit = AppDialogService.Show(
                        $"Tác vụ đang chạy. Chọn Có để hủy an toàn rồi thoát; nếu tác vụ không phản hồi trong {MainViewModel.ExitHardLimitSeconds} giây, ứng dụng sẽ dừng cưỡng bức worker và thoát. Dữ liệu đã lưu được giữ nguyên.",
                        "Tác vụ chưa hoàn tất", MessageBoxButton.YesNo, MessageBoxImage.Question, this);
                    if (cancelAndExit == MessageBoxResult.Yes)
                    {
                        // The task may have finished while the question was open: then there is nothing to cancel and the exit must still happen.
                        if (vm.Busy) vm.CancelAndExitCommand.Execute(null);
                        else _ = Dispatcher.BeginInvoke(new Action(() => { _explicitExit = true; Close(); }));
                    }
                    return;
                }
                if (vm.CsvEditorSaving)
                {
                    e.Cancel = true;
                    _closeDecisionPending = true;
                    try { await vm.WaitForCsvEditorSaveAsync(); }
                    finally { _closeDecisionPending = false; }
                    _ = Dispatcher.BeginInvoke(new Action(Close));
                    return;
                }
                if (vm.CsvEditorDirty && !_allowDirtyExitOnce)
                {
                    e.Cancel = true;
                    var decision = AppDialogService.Show(
                        "Bản dịch có thay đổi chưa lưu. Chọn Lưu để kiểm tra và lưu trước khi thoát, Bỏ thay đổi để thoát và bỏ phần đang sửa, hoặc Hủy để tiếp tục làm việc.",
                        "Bản dịch chưa lưu", MessageBoxButton.YesNoCancel, MessageBoxImage.Warning, this);
                    if (decision == MessageBoxResult.Yes)
                    {
                        _closeDecisionPending = true;
                        try
                        {
                            if (await vm.TrySaveCsvEditorForExitAsync()) CloseAfterCsvDecision();
                        }
                        finally { _closeDecisionPending = false; }
                    }
                    else if (decision == MessageBoxResult.No)
                    {
                        vm.DiscardCsvEditorChanges();
                        CloseAfterCsvDecision();
                    }
                    return;
                }
                _allowDirtyExitOnce = false;
                if (!_presentationFixture) vm.SaveWindow(this);
            };
        }

        Closed += (_, _) =>
        {
            UpdatePresentation.OfferRequested -= OpenUpdateDialog;
            currentVm.ReleaseNotesRequested -= OpenReleaseNotes;
            _tray?.Dispose();
            UpdatePresentation.Dispose();
            if (DataContext is MainViewModel closingVm)
            {
                closingVm.ExitAfterTaskRequested -= OnExitAfterTaskRequested;
                closingVm.CompletionRequested -= OnCompletionRequested;
            }
            if (DataContext is IDisposable disposable)
                disposable.Dispose();
        };
    }

    private void OpenUpdateDialog() { if (IsVisible && WindowState != WindowState.Minimized) ShowUpdateDialog(false); else _pendingUpdateOffer=true; }
    private void OpenReleaseNotes() => ShowUpdateDialog(true);

    private void CloseAfterCsvDecision()
    {
        _allowDirtyExitOnce = true;
        Dispatcher.BeginInvoke(new Action(Close));
    }

    private void OnExitAfterTaskRequested(object? sender, EventArgs e)
    {
        _explicitExit = true;
        _forceCloseWorker = true;
        Close();
    }
    private bool _forceCloseWorker;
    internal void ShowUpdateDialog(bool notes, string? successVersion = null)
    {
        if (_updateDialog is not null) { _updateDialog.Activate(); return; }
        _updateDialog = new UpdateWindow(this, UpdatePresentation, notes, successVersion);
        try { _updateDialog.ShowDialog(); }
        finally { _updateDialog = null; }
    }
    private async void CheckUpdates_Click(object sender, RoutedEventArgs e) => await UpdatePresentation.CheckAsync();
    private void SidebarUpdate_Click(object sender, RoutedEventArgs e)
    {
        if (UpdatePresentation.Available) ShowUpdateDialog(false);
    }

    private void OnCompletionRequested(object? sender, CompletionNotification notification)
    {
        void Show()
        {
            if (_completionDialogs.Count == 0 || _completionDialogOpen) return;
            if (!IsVisible)
            {
                // Hidden to the tray: a finished task must still be announced.  Restore the window once (bounded), then show the persistent dialog with its sound.
                try { if (_tray is not null) _tray.Restore(); else Show(); } catch (InvalidOperationException) { }
                if (!IsVisible)
                {
                    var hidden = _completionDialogs.Dequeue();                       // cannot be shown (closing): still play the completion sound, never drop it silently
                    if (DataContext is MainViewModel quiet) quiet.ShowCompletionToast(hidden);
                    if (_completionDialogs.Count > 0) Dispatcher.BeginInvoke(Show, System.Windows.Threading.DispatcherPriority.ContextIdle);
                    return;
                }
            }
            _completionDialogOpen = true;
            try
            {
                var next = _completionDialogs.Dequeue();
                if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
                if (DataContext is MainViewModel vm) vm.ShowCompletionToast(next);
                Window owner = this;
                while (owner.OwnedWindows.Cast<Window>().LastOrDefault(w => w.IsVisible) is { } child) owner = child;
                var body = new TextBlock { Text = UiText.TranslateDynamic(next.Message), TextWrapping = TextWrapping.Wrap };
                var dialog = new AppDialogWindow(owner, UiText.TranslateDynamic(next.Title), body, 600);
                dialog.AddButton(UiText.Translate("Đóng"), () => { });
                dialog.ShowDialog();
            }
            finally
            {
                _completionDialogOpen = false;
                if (_completionDialogs.Count > 0) Dispatcher.BeginInvoke(Show, System.Windows.Threading.DispatcherPriority.ContextIdle);
            }
        }
        // Never enter a modal dispatcher frame inside the worker's terminal event: finish its state update first.
        Dispatcher.BeginInvoke(() => { _completionDialogs.Enqueue(notification); Show(); }, System.Windows.Threading.DispatcherPriority.ContextIdle);
    }

    private readonly Queue<CompletionNotification> _completionDialogs = new();
    private bool _completionDialogOpen;

    private void MainWindow_SizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (ActualWidth <= 0)
            return;

        // Effective height after the interface scale: under ~900 DIP the CSV table would keep fewer than three rows with the tools open.
        if (DataContext is MainViewModel sizeVm) sizeVm.SetCsvLowHeight(ActualHeight / Math.Max(1, UiAppearance.Scale) < 900);

        if (_layoutInitialized)
            return;
        _layoutInitialized = true;
        SetResponsiveLayout(TranslatePage, TranslateConfigCard, TranslateLogCard);
        SetResponsiveLayout(PatchPage, PatchConfigCard, PatchCheckCard, PatchLogCard);
    }

    private static void SetResponsiveLayout(Grid page, FrameworkElement primary, FrameworkElement secondary, FrameworkElement? third = null)
    {
        page.ColumnDefinitions.Clear();
        page.RowDefinitions.Clear();

            page.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            Grid.SetColumn(primary, 0);
            Grid.SetRow(primary, 0);
            Grid.SetColumn(secondary, 0);
            Grid.SetRow(secondary, 1);
            primary.Margin = new Thickness(0, 0, 0, 24);
            secondary.Margin = new Thickness(0,0,0,third is null ? 0 : 24);
            if (third is not null)
            {
                page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
                Grid.SetColumn(third,0); Grid.SetRow(third,2); third.Margin = new Thickness(0);
            }
            page.VerticalAlignment = VerticalAlignment.Top;
    }

    private void CsvEditorGrid_BeginningEdit(object sender, DataGridBeginningEditEventArgs e)
    {
        if (!e.Cancel && DataContext is MainViewModel vm)
            vm.BeginCsvCellEdit(e.Row.Item as VNText.Studio.App.Models.CsvEditorRow);
    }

    private void CsvEditorGrid_CellEditEnding(object sender, DataGridCellEditEndingEventArgs e)
    {
        if (DataContext is MainViewModel vm)
            vm.EndCsvCellEdit(e.Row.Item as VNText.Studio.App.Models.CsvEditorRow, e.EditAction == DataGridEditAction.Cancel);
    }

    /// <summary>"Thao tác" opens the bulk-action menu under the button (a ContextMenu is not opened by a left click on its own).</summary>
    private void CsvActionsButton_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { ContextMenu: { } menu } button) return;
        menu.PlacementTarget = button;
        menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom;
        menu.IsOpen = true;
    }

    private void CsvEditorGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (sender is DataGrid grid && DataContext is MainViewModel vm)
            vm.UpdateCsvEditorSelection(grid.SelectedItems);
    }

    private readonly Dictionary<UIElement, System.Windows.Media.Effects.Effect?> _glossaryBlurred = new();

    /// <summary>The glossary overlay uses the shared modal backdrop: dim colour (XAML) plus the same blur radius as AppDialogWindow.</summary>
    private void SetGlossaryBackdrop(bool on)
    {
        if (Content is not Panel root) return;
        if (on) ModalBackdrop.BlurBackground(root, GlossaryOverlay, _glossaryBlurred);
        else ModalBackdrop.Restore(_glossaryBlurred);
    }

    private void GlossaryEditButton_Click(object sender, RoutedEventArgs e)
    {
        SetGlossaryBackdrop(true);
        GlossaryOverlay.Visibility = Visibility.Visible;
        Dispatcher.BeginInvoke(new Action(() => GlossaryTermTextBox.Focus()));
    }

    private void GlossaryCloseButton_Click(object sender, RoutedEventArgs e) => CloseGlossaryOverlay();

    // Home/End read the top/bottom of the focused detail viewer (a ScrollViewer maps them to the horizontal extent); the selected pair never changes.
    private void GlossaryDetailScroll_PreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (sender is not ScrollViewer viewer || Keyboard.Modifiers != ModifierKeys.None) return;
        if (e.Key == Key.End) { viewer.ScrollToBottom(); e.Handled = true; }
        else if (e.Key == Key.Home) { viewer.ScrollToTop(); e.Handled = true; }
    }

    private void GlossaryItem_GotKeyboardFocus(object sender, KeyboardFocusChangedEventArgs e)
    {
        if (sender is ListBoxItem item && !item.IsSelected) item.IsSelected = true;
    }

    // The empty-state action only moves focus into the existing add form (no second Add button).
    private void GlossaryEmptyFocusButton_Click(object sender, RoutedEventArgs e) => GlossaryTermTextBox.Focus();

    private void GlossaryOverlay_PreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key != Key.Escape)
            return;
        CloseGlossaryOverlay();
        e.Handled = true;
    }

    private void GlossaryOverlay_PreviewMouseDown(object sender, MouseButtonEventArgs e)
    {
        if (ReferenceEquals(e.OriginalSource, GlossaryOverlay))
            CloseGlossaryOverlay();
    }

    private void CloseGlossaryOverlay()
    {
        SetGlossaryBackdrop(false);
        GlossaryOverlay.Visibility = Visibility.Collapsed;
        GlossaryEditButton.Focus();
    }

    private void InputPathDrop(object sender, DragEventArgs e)
    {
        if (DataContext is not MainViewModel vm)
            return;
        if (!e.Data.GetDataPresent(DataFormats.FileDrop))
            return;
        var files = e.Data.GetData(DataFormats.FileDrop) as string[];
        if (files is { Length: > 0 })
            vm.SetInputPathFromDrop(files[0]);
        e.Handled = true;
    }
}
