using System.Diagnostics;
using System.Windows;
using System.Windows.Input;
using System.Windows.Threading;
using HaPcControl.ViewModels;

namespace HaPcControl.Views;

public partial class MainWindow : Window
{
    private const string RepositoryUrl = "https://github.com/matthias-heim/Home-Assistant-PC-Control";

    // A click on the tray icon first takes the focus from the window, which hides it.
    private static readonly TimeSpan ToggleGuard = TimeSpan.FromMilliseconds(300);
    private readonly MainViewModel viewModel;
    private long hiddenAt;

    internal MainWindow(MainViewModel viewModel)
    {
        this.viewModel = viewModel;
        DataContext = viewModel;
        InitializeComponent();
    }

    internal void Toggle()
    {
        if (IsVisible)
        {
            HideFlyout();
        }
        else if (hiddenAt == 0 || Stopwatch.GetElapsedTime(hiddenAt) > ToggleGuard)
        {
            ShowAndActivate();
        }
    }

    internal void ShowSettings()
    {
        viewModel.IsSettingsOpen = true;
        ShowAndActivate();
    }

    internal void ShowAndActivate()
    {
        viewModel.Refresh();
        Show();
        FlyoutPlacement.PlaceInBottomCorner(this);
        Activate();
        PlaceAfterLayout();
    }

    protected override void OnDpiChanged(DpiScale oldDpi, DpiScale newDpi)
    {
        base.OnDpiChanged(oldDpi, newDpi);
        PlaceAfterLayout();
    }

    /// <summary>
    /// WPF reports a new size before the actual window has it, so measuring the window has to wait.
    /// </summary>
    private void PlaceAfterLayout() => Dispatcher.InvokeAsync(
        () => FlyoutPlacement.PlaceInBottomCorner(this),
        DispatcherPriority.Loaded);

    private void HideFlyout()
    {
        hiddenAt = Stopwatch.GetTimestamp();
        Hide();
        viewModel.IsSettingsOpen = false;
        viewModel.ResetMessages();
    }

    private void OnDeactivated(object? sender, EventArgs e)
    {
        if (!viewModel.IsBusy)
        {
            HideFlyout();
        }
    }

    private void OnPreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Escape)
        {
            HideFlyout();
            e.Handled = true;
        }
    }

    private void OnSizeChanged(object sender, SizeChangedEventArgs e) =>
        PlaceAfterLayout();

    private void OnOpenRepository(object sender, RoutedEventArgs e) =>
        Process.Start(new ProcessStartInfo(RepositoryUrl) { UseShellExecute = true })?.Dispose();
}
