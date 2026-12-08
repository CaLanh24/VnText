using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.IO;
using VNText.Studio.App.Services;

namespace VNText.Studio.Workflow.Tests;

internal static partial class Program
{
    private static int RunAppDialogFixture(string[] args)
    {
        var exitCode = 1;
        var fixtureIndex = Array.IndexOf(args, "--app-dialog-fixture");
        var outDir = fixtureIndex >= 0 && fixtureIndex + 1 < args.Length
            ? args[fixtureIndex + 1]
            : "";
        if (!string.IsNullOrWhiteSpace(outDir))
            Directory.CreateDirectory(outDir);
        var thread = new Thread(() =>
        {
            try
            {
                var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
                foreach (var dictionary in new[] { "DesignTokens", "IconGeometries", "ControlStyles" })
                    app.Resources.MergedDictionaries.Add(new ResourceDictionary
                    {
                        Source = new Uri($"pack://application:,,,/VNText.Studio.App;component/Themes/{dictionary}.xaml"),
                    });

                var owner = new Window { Title = "Dialog fixture owner", Width = 640, Height = 400 };
                owner.Loaded += (_, _) => owner.Dispatcher.BeginInvoke(new Action(() =>
                {
                    try
                    {
                        app.Resources["SurfaceBrush"] = new SolidColorBrush(Color.FromRgb(30, 35, 46));
                        app.Resources["InkBrush"] = new SolidColorBrush(Color.FromRgb(245, 246, 250));
                        var longMessage = string.Join("\n", Enumerable.Range(1, 48).Select(i => $"Fixture detail {i}: a long error message remains readable and scrollable."));
                        var confirmed = ShowDialogAndInspect(app, owner, "Dark long-message confirmation", longMessage,
                            MessageBoxButton.YesNo, MessageBoxResult.Yes,
                            string.IsNullOrWhiteSpace(outDir) ? null : Path.Combine(outDir, "dialog_dark_long_confirmation.png"), useDefaultOwner: true);
                        AssertEqual(MessageBoxResult.Yes, confirmed);

                        var safeDefault = ShowDialogAndInspect(app, owner, "Safe confirmation keyboard default",
                            "Enter should choose No for this confirmation.", MessageBoxButton.YesNo, MessageBoxResult.No,
                            null, useDefaultOwner: true);
                        AssertEqual(MessageBoxResult.No, safeDefault);

                        // 0.1.50: a question that overwrites or deletes: named outcomes, the keeping one is highlighted and answers Enter, Esc and X.
                        foreach (var way in new[] { "enter", "escape", "close" })
                            AssertEqual(MessageBoxResult.No, AnswerRiskyDialog(app, owner, way, null));
                        AssertEqual(MessageBoxResult.Yes, AnswerRiskyDialog(app, owner, "action",
                            string.IsNullOrWhiteSpace(outDir) ? null : Path.Combine(outDir, "dialog_risky.png")));
                        AssertTrue(AppDialogService.PendingRisk is null);
                        if (!string.IsNullOrWhiteSpace(outDir))
                        {
                            // The two shipped palettes, for review of which button reads as the main one.
                            app.Resources.Remove("SurfaceBrush");   // this fixture's own overrides would hide the theme
                            app.Resources.Remove("InkBrush");
                            foreach (var theme in new[] { "light", "dark" })
                            {
                                UiAppearance.Apply(theme, 100);
                                AssertEqual(MessageBoxResult.No, AnswerRiskyDialog(app, owner, "close", Path.Combine(outDir, $"dialog_risky_{theme}.png")));
                            }
                            UiAppearance.Apply("light", 100);
                        }
                        AssertEqual("Không|Có", string.Join("|", AppDialogService.ButtonSpecs(MessageBoxButton.YesNo).Select(spec => spec.Label)));

                        app.Resources["SurfaceBrush"] = new SolidColorBrush(Color.FromRgb(250, 250, 252));
                        app.Resources["InkBrush"] = new SolidColorBrush(Color.FromRgb(22, 26, 34));
                        var cancelled = ShowDialogAndInspect(app, owner, "Light keyboard-cancel confirmation",
                            "Pressing Escape must cancel this confirmation.", MessageBoxButton.YesNoCancel, MessageBoxResult.Cancel,
                            string.IsNullOrWhiteSpace(outDir) ? null : Path.Combine(outDir, "dialog_light_cancel_confirmation.png"));
                        AssertEqual(MessageBoxResult.Cancel, cancelled);

                        // The custom X is a safe dismiss: confirmation resolves to No, owner focus returns.
                        owner.Focus();
                        var closedByX = ShowDialogAndInspect(app, owner, "Safe close-button dismiss",
                            "The X must not confirm.", MessageBoxButton.YesNo, MessageBoxResult.None, null);
                        AssertEqual(MessageBoxResult.No, closedByX);
                        AssertTrue(owner.IsActive || owner.IsVisible);

                        // Nested popup over another shell: the owner card is dimmed and restored afterwards.
                        var outer = new AppDialogWindow(owner, "Nested outer", new TextBlock { Text = "outer" });
                        outer.AddButton("Đóng", () => { }, true, true);
                        outer.Show();
                        outer.UpdateLayout();
                        var outerCard = outer.Content;
                        AssertTrue(outerCard is Border);
                        var nestedTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
                        Exception? nestedFailure = null;
                        nestedTimer.Tick += (_, _) =>
                        {
                            var inner = app.Windows.OfType<AppDialogWindow>().SingleOrDefault(w => w.Title == "Nested inner");
                            if (inner is null) return;
                            nestedTimer.Stop();
                            try
                            {
                                AssertTrue(ReferenceEquals(outer, inner.Owner));
                                var host = outer.Content as Grid ?? throw new InvalidOperationException("Outer shell not hosted for overlay");
                                AssertTrue(host.Children.OfType<Border>().Count(b => b.Background is SolidColorBrush { Color.A: > 0 } && !b.IsHitTestVisible) == 1);
                                var dim = host.Children.OfType<Border>().Single(b => !b.IsHitTestVisible);
                                // The dim layer follows the rounded owner card, not the transparent window rectangle.
                                AssertEqual(AppDialogWindow.CardRadius, dim.CornerRadius.TopLeft);
                                AssertEqual(AppDialogWindow.CardMargin, dim.Margin.Left);
                                var innerCard = (Border)inner.Content;
                                var footerBorder = FindVisualChildren<Border>(innerCard).Single(b => b.CornerRadius.BottomLeft == AppDialogWindow.CardRadius && b.CornerRadius.TopLeft == 0);
                                AssertEqual(AppDialogWindow.CardRadius, footerBorder.CornerRadius.BottomRight);
                                inner.CloseButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                            }
                            catch (Exception ex) { nestedFailure = ex; inner.Close(); }
                        };
                        nestedTimer.Start();
                        var nestedResult = AppDialogService.Show("inner", "Nested inner", MessageBoxButton.YesNo, MessageBoxImage.Question, outer);
                        if (nestedFailure is not null) throw new InvalidOperationException("Nested dialog check failed", nestedFailure);
                        AssertEqual(MessageBoxResult.No, nestedResult);
                        AssertTrue(ReferenceEquals(outerCard, outer.Content));
                        AssertTrue(outer.Effect is null);
                        outer.Close();
                        // Content that grows AFTER the first layout (OCR rows) must keep header and footer inside the work area.
                        var growing = new Border { Height = 80, Child = new TextBlock { Text = "empty" } };
                        var grow = new AppDialogWindow(owner, "Growth bounds", growing, 560);
                        grow.AddButton("Đóng", () => { }, true, true);
                        grow.Show();
                        grow.UpdateLayout();
                        var centerBeforeGrowth = grow.Top + grow.ActualHeight / 2;
                        growing.Height = 140;
                        grow.UpdateLayout();
                        grow.Dispatcher.Invoke(() => { }, DispatcherPriority.Background);
                        AssertTrue(Math.Abs(grow.Top + grow.ActualHeight / 2 - centerBeforeGrowth) < 1);
                        var area = grow.CurrentWorkAreaDips();
                        grow.Top = area.Bottom - grow.ActualHeight - 12;     // bottom edge close to the taskbar, like a centred window that then grows
                        grow.UpdateLayout();
                        growing.Height = 5000;
                        grow.UpdateLayout();
                        grow.Dispatcher.Invoke(() => { }, DispatcherPriority.Background);
                        grow.UpdateLayout();
                        area = grow.CurrentWorkAreaDips();
                        AssertTrue(grow.ActualHeight <= area.Height + 0.5);
                        AssertTrue(grow.Top >= area.Top - 0.5);
                        AssertTrue(grow.Top + grow.ActualHeight <= area.Bottom + 0.5);
                        AssertTrue(grow.Left >= area.Left - 0.5 && grow.Left + grow.ActualWidth <= area.Right + 0.5);
                        var footerButton = grow.ButtonPanel.Children.OfType<Button>().Single();
                        var footerPoint = footerButton.TranslatePoint(new Point(0, footerButton.ActualHeight), grow);
                        AssertTrue(footerPoint.Y <= grow.ActualHeight);
                        AssertTrue(grow.BodyScroll.ScrollableHeight > 0);   // the body scrolls instead of pushing the footer out
                        grow.Close();
                        Console.WriteLine("WPF app dialog interaction fixture: PASS (dark/light resources, long text, default/explicit owner modal, shared rounded shell/custom X/scroll body, affirmative click, safe No default, Escape and X safe dismiss, rounded footer corners, nested owner overlay restored)");
                        exitCode = 0;
                    }
                    catch (Exception ex)
                    {
                        Console.Error.WriteLine(ex);
                        exitCode = 1;
                    }
                    finally
                    {
                        owner.Close();
                        app.Shutdown(exitCode);
                    }
                }));
                app.Run(owner);
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine(ex);
                exitCode = 1;
            }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        thread.Join();
        return exitCode;
    }

    private static MessageBoxResult ShowDialogAndInspect(
        Application app,
        Window owner,
        string caption,
        string message,
        MessageBoxButton buttons,
        MessageBoxResult expected,
        string? screenshotPath,
        bool useDefaultOwner = false)
    {
        Exception? failure = null;
        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
        timer.Tick += (_, _) =>
        {
            var dialog = app.Windows.OfType<Window>().SingleOrDefault(window => !ReferenceEquals(window, owner) && window.Title == caption);
            if (dialog is null)
                return;
            timer.Stop();
            try
            {
                AssertTrue(ReferenceEquals(owner, dialog.Owner));
                AssertTrue(dialog.IsVisible);
                AssertTrue(ReferenceEquals(app.TryFindResource("InkBrush"), dialog.Foreground));
                // Shared rounded shell, not an ordinary titled Window.
                var shell = dialog as AppDialogWindow ?? throw new InvalidOperationException("Dialog is not the shared shell");
                AssertEqual(WindowStyle.None, dialog.WindowStyle);
                AssertTrue(dialog.AllowsTransparency);
                var card = dialog.Content as Border ?? throw new InvalidOperationException("Shell card missing");
                AssertEqual(18d, card.CornerRadius.TopLeft);
                AssertTrue(ReferenceEquals(app.TryFindResource("SurfaceBrush"), card.Background));
                AssertTrue(ReferenceEquals(app.TryFindResource("DialogCloseButton"), shell.CloseButton.Style));
                AssertEqual(32d, shell.CloseButton.Width);
                foreach (var button in FindButtons(shell.ButtonPanel))
                    AssertTrue(button.Style is not null && button.Style.TargetType == typeof(Button));
                var body = FindVisual<TextBox>(dialog) ?? throw new InvalidOperationException("Dialog body TextBox missing");
                AssertEqual(message, body.Text);
                AssertTrue(dialog.ActualHeight <= dialog.MaxHeight);
                if (!string.IsNullOrWhiteSpace(screenshotPath))
                    CaptureDialog(dialog, screenshotPath);

                if (expected == MessageBoxResult.Yes)
                {
                    var bodyScroll = shell.BodyScroll;
                    if (message.Count(character => character == '\n') > 10)
                    {
                        AssertTrue(bodyScroll is not null && bodyScroll.ScrollableHeight > 0);
                        AssertEqual(Visibility.Visible, bodyScroll!.ComputedVerticalScrollBarVisibility);
                        if (!string.IsNullOrWhiteSpace(screenshotPath))
                        {
                            bodyScroll.ScrollToVerticalOffset(bodyScroll.ScrollableHeight);
                            dialog.UpdateLayout();
                            CaptureDialog(dialog, Path.Combine(Path.GetDirectoryName(screenshotPath)!,
                                Path.GetFileNameWithoutExtension(screenshotPath) + "_scrolled.png"));
                        }
                    }
                    var yes = FindButtons(dialog).Single(button => string.Equals(button.Content?.ToString(), "Có", StringComparison.Ordinal));
                    var no = FindButtons(dialog).Single(button => string.Equals(button.Content?.ToString(), "Không", StringComparison.Ordinal));
                    AssertFalse(yes.IsDefault);
                    AssertTrue(no.IsDefault);
                    yes.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                }
                else if (expected == MessageBoxResult.No)
                {
                    var yes = FindButtons(dialog).Single(button => string.Equals(button.Content?.ToString(), "Có", StringComparison.Ordinal));
                    var no = FindButtons(dialog).Single(button => string.Equals(button.Content?.ToString(), "Không", StringComparison.Ordinal));
                    AssertFalse(yes.IsDefault);
                    AssertTrue(no.IsDefault);
                    no.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                }
                else if (caption.Contains("close-button", StringComparison.Ordinal))
                {
                    shell.CloseButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                }
                else
                {
                    var source = PresentationSource.FromVisual(dialog) ?? PresentationSource.FromVisual(owner)
                        ?? throw new InvalidOperationException("Dialog has no presentation source");
                    var escape = new KeyEventArgs(Keyboard.PrimaryDevice, source, Environment.TickCount, Key.Escape)
                    {
                        RoutedEvent = Keyboard.PreviewKeyDownEvent,
                    };
                    dialog.RaiseEvent(escape);
                }
            }
            catch (Exception ex)
            {
                failure = ex;
                Console.Error.WriteLine("DIALOG-TICK-FAIL " + caption + ": " + ex);
                dialog.Close();
            }
        };
        timer.Start();
        var result = useDefaultOwner
            ? AppDialogService.Show(message, caption, buttons, MessageBoxImage.Question)
            : AppDialogService.Show(message, caption, buttons, MessageBoxImage.Question, owner);
        if (failure is not null)
            throw new InvalidOperationException($"Dialog fixture failed for {caption}", failure);
        return result;
    }

    private static MessageBoxResult AnswerRiskyDialog(Application app, Window owner, string way, string? screenshotPath)
    {
        Exception? failure = null;
        var caption = screenshotPath is null ? "Risky " + way : "Lấy text lại";
        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
        timer.Tick += (_, _) =>
        {
            var dialog = app.Windows.OfType<AppDialogWindow>().SingleOrDefault(window => window.Title == caption);
            if (dialog is null) return;
            timer.Stop();
            try
            {
                var buttons = dialog.ButtonPanel.Children.OfType<Button>().ToList();
                AssertEqual("Lấy lại text|Giữ bản dịch", string.Join("|", buttons.Select(button => button.Content?.ToString())));
                var (action, keep) = (buttons[0], buttons[1]);
                AssertTrue(keep.IsDefault && !action.IsDefault);
                AssertTrue(ReferenceEquals(app.TryFindResource("PrimaryButton"), keep.Style));
                AssertTrue(ReferenceEquals(app.TryFindResource("OutlineButton"), action.Style));
                if (screenshotPath is not null) CaptureDialog(dialog, screenshotPath);
                if (way == "enter") AccessKeyManager.ProcessKey(PresentationSource.FromVisual(dialog), "\r", false);
                else if (way == "escape")
                    dialog.RaiseEvent(new KeyEventArgs(Keyboard.PrimaryDevice, PresentationSource.FromVisual(dialog)!, Environment.TickCount, Key.Escape) { RoutedEvent = Keyboard.PreviewKeyDownEvent });
                else if (way == "close") dialog.CloseButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                else action.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                if (dialog.IsVisible) throw new InvalidOperationException("the answer did not close the dialog: " + way);
            }
            catch (Exception ex) { failure = ex; dialog.Close(); }
        };
        timer.Start();
        var result = AppDialogService.Risky("Lấy lại text", "Giữ bản dịch", () => AppDialogService.Show("Nơi lưu này đã có bản dịch. Lấy text lại sẽ thay tệp bản dịch bằng bản mới chưa dịch.\n\nTrước khi ghi, VNText sao lưu bản dịch cũ vào thư mục ban_sao_ban_dich trong nơi lưu. Bạn có muốn lấy text lại không?", caption, MessageBoxButton.YesNo, MessageBoxImage.Warning, owner));
        if (failure is not null) throw new InvalidOperationException("Risky dialog check failed: " + way, failure);
        return result;
    }

    private static void CaptureDialog(Window dialog, string path)
    {
        dialog.UpdateLayout();
        var bitmap = new RenderTargetBitmap(
            Math.Max(1, (int)Math.Ceiling(dialog.ActualWidth)),
            Math.Max(1, (int)Math.Ceiling(dialog.ActualHeight)),
            96,
            96,
            PixelFormats.Pbgra32);
        bitmap.Render(dialog);
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var stream = File.Create(path);
        encoder.Save(stream);
    }

    private static IEnumerable<Button> FindButtons(DependencyObject parent)
    {
        for (var i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = VisualTreeHelper.GetChild(parent, i);
            if (child is Button button)
                yield return button;
            foreach (var nested in FindButtons(child))
                yield return nested;
        }
    }

    private static IEnumerable<T> FindVisualChildren<T>(DependencyObject parent) where T : DependencyObject
    {
        for (var i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = VisualTreeHelper.GetChild(parent, i);
            if (child is T match)
                yield return match;
            foreach (var nested in FindVisualChildren<T>(child))
                yield return nested;
        }
    }
}
