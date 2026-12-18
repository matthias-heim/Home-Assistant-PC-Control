using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Threading;
using HaPcControl.Configuration;
using HaPcControl.Power;
using HaPcControl.Server;
using HaPcControl.Services;
using HaPcControl.ViewModels;
using HaPcControl.Views;

namespace HaPcControl;

public partial class App : Application
{
    /// <summary>
    /// For development: logs actions instead of carrying them out, accepts requests from this PC
    /// only, and uses its own settings.
    /// </summary>
    private const string DryRunArgument = "--dry-run";
    private SingleInstance? instance;
    private ControlServer? server;
    private SystemTrayIcon? trayIcon;

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        if (e.Args is [FirewallConfiguration.Argument, var port])
        {
            Shutdown(FirewallConfiguration.Apply(int.Parse(port, CultureInfo.InvariantCulture)) ? 0 : 1);
            return;
        }

        var dryRun = e.Args.Contains(DryRunArgument);
        var name = dryRun ? "HaPcControl.DryRun" : "HaPcControl";
        instance = SingleInstance.TryAcquire(name);
        if (instance is null)
        {
            Shutdown();
            return;
        }

        var directory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            name);
        DispatcherUnhandledException += OnUnhandledException;

        var store = new SettingsStore(directory);
        Log.Initialize(directory);
        Log.Write($"Started version {ControlServer.Version}");
        IPowerController power = dryRun ? new DryRunPowerController() : new WindowsPowerController();
        server = new ControlServer(() => store.Current, power, loopbackOnly: dryRun);
        var viewModel = new MainViewModel(store, server, power);
        var window = new MainWindow(viewModel);
        trayIcon = new SystemTrayIcon(window.Toggle, window.ShowSettings, Shutdown);
        viewModel.StatusChanged += trayIcon.SetStatus;
        instance.OnActivated(() => Dispatcher.BeginInvoke(window.ShowAndActivate));

        await viewModel.StartServerAsync();
        if (store.IsFirstStart || !viewModel.IsListening)
        {
            window.ShowAndActivate();
        }
    }

    protected override void OnExit(ExitEventArgs e)
    {
        trayIcon?.Dispose();
        // On a worker thread, because the dispatcher no longer runs continuations here.
        Task.Run(async () => await (server?.StopAsync() ?? Task.CompletedTask))
            .Wait(TimeSpan.FromSeconds(3));
        instance?.Dispose();
        base.OnExit(e);
    }

    private void OnUnhandledException(object sender, DispatcherUnhandledExceptionEventArgs e)
    {
        Log.Write($"Unexpected error: {e.Exception}");
        e.Handled = true;
        MessageBox.Show(
            $"PC Control encountered an unexpected error and has to close.\n\n{e.Exception.Message}",
            "PC Control",
            MessageBoxButton.OK,
            MessageBoxImage.Error);
        Shutdown(1);
    }
}
