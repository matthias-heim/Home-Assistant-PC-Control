using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Input;
using System.Windows.Threading;
using HaPcControl.Configuration;
using HaPcControl.Power;
using HaPcControl.Server;
using HaPcControl.Services;

namespace HaPcControl.ViewModels;

/// <summary>One of the remote actions that can be allowed.</summary>
internal sealed record ActionOption(
    string Label,
    bool IsSupported,
    Func<bool> Read,
    Action<bool> Write)
{
    public string? Note => IsSupported ? null : "Not available on this PC";

    public bool IsAllowed
    {
        get => IsSupported && Read();
        set => Write(value);
    }
}

internal sealed class MainViewModel : INotifyPropertyChanged
{
    private readonly Dispatcher dispatcher = Dispatcher.CurrentDispatcher;
    private readonly IPowerController power;
    private readonly ControlServer server;
    private readonly SettingsStore store;
    private bool isBusy;
    private bool isConfirmingNewToken;
    private bool isListening;
    private bool isSettingsOpen;
    private string? copiedValue;
    private string firewallMessage = "";
    private string lastRequest = "No request from Home Assistant yet";
    private string portMessage = "";
    private string portText;

    internal MainViewModel(SettingsStore store, ControlServer server, IPowerController power)
    {
        this.store = store;
        this.server = server;
        this.power = power;
        portText = store.Current.Port.ToString(CultureInfo.InvariantCulture);
        Actions =
        [
            CreateOption("Shut down", PowerAction.Shutdown, (s, v) => s with { AllowShutdown = v }),
            CreateOption("Hibernate", PowerAction.Hibernate, (s, v) => s with { AllowHibernate = v }),
            CreateOption("Sleep", PowerAction.Sleep, (s, v) => s with { AllowSleep = v }),
            CreateOption("Restart", PowerAction.Restart, (s, v) => s with { AllowRestart = v }),
        ];
        ToggleSettingsCommand = new RelayCommand(_ => IsSettingsOpen = !IsSettingsOpen);
        CopyCommand = new RelayCommand(value => Copy((string)value!));
        ApplyPortCommand = new RelayCommand(async _ => await ApplyPortAsync(), () => CanApplyPort);
        NewTokenCommand = new RelayCommand(_ => CreateToken());
        ConfigureFirewallCommand = new RelayCommand(
            async _ => await ConfigureFirewallAsync(),
            () => !IsBusy);
        server.ClientSeen += OnClientSeen;
    }

    public event PropertyChangedEventHandler? PropertyChanged;

    /// <summary>Raised with a short text for the tray icon.</summary>
    internal event Action<string>? StatusChanged;

    public IReadOnlyList<ActionOption> Actions { get; }

    public ICommand ApplyPortCommand { get; }

    public ICommand ConfigureFirewallCommand { get; }

    public ICommand CopyCommand { get; }

    public ICommand NewTokenCommand { get; }

    public ICommand ToggleSettingsCommand { get; }

    public string HostName { get; } = Environment.MachineName;

    public string Version { get; } = $"Version {ControlServer.Version}";

    public string Address => NetworkIdentity.FindLocalAddress() ?? HostName;

    public string Port => store.Current.Port.ToString(CultureInfo.InvariantCulture);

    public string Token => store.Current.Token;

    public string StatusTitle => IsListening ? "Ready for Home Assistant" : "Not reachable";

    public string StatusDetail =>
        IsListening ? lastRequest : $"Port {Port} is in use by another app. Change it in the settings.";

    public string ServerLabel => IsListening ? $"Listening on port {Port}" : "Not listening";

    /// <summary>The value copied last, which shows a check mark instead of the copy icon.</summary>
    public string? CopiedValue
    {
        get => copiedValue;
        private set => Set(ref copiedValue, value);
    }

    /// <summary>True while a prompt outside of the window is open, which must not close it.</summary>
    public bool IsBusy
    {
        get => isBusy;
        private set => Set(ref isBusy, value);
    }

    public bool IsListening
    {
        get => isListening;
        private set
        {
            Set(ref isListening, value);
            Notify(nameof(StatusTitle), nameof(StatusDetail), nameof(ServerLabel), nameof(Port));
            StatusChanged?.Invoke(ServerLabel);
        }
    }

    public bool IsSettingsOpen
    {
        get => isSettingsOpen;
        set
        {
            Set(ref isSettingsOpen, value);
            ResetMessages();
        }
    }

    public string PortText
    {
        get => portText;
        set
        {
            Set(ref portText, value);
            PortMessage = ParsePort() is null ? "Enter a number from 1024 to 65535" : "";
        }
    }

    public string PortMessage
    {
        get => portMessage;
        private set => Set(ref portMessage, value);
    }

    public string FirewallMessage
    {
        get => firewallMessage;
        private set => Set(ref firewallMessage, value);
    }

    public string NewTokenLabel => isConfirmingNewToken ? "Replace it now" : "Create new";

    public string NewTokenNote => isConfirmingNewToken
        ? "Home Assistant loses access until you enter the new token there."
        : "Replaces the access token Home Assistant uses.";

    public bool ForceCloseApps
    {
        get => store.Current.ForceCloseApps;
        set
        {
            store.Update(settings => settings with { ForceCloseApps = value });
            Notify(nameof(ForceCloseApps));
        }
    }

    public bool StartWithWindows
    {
        get => StartupRegistration.IsEnabled;
        set
        {
            StartupRegistration.SetEnabled(value);
            Notify(nameof(StartWithWindows));
        }
    }

    internal async Task StartServerAsync()
    {
        try
        {
            await server.StartAsync(store.Current.Port);
            IsListening = true;
        }
        catch (Exception exception) when (exception is IOException or SocketException)
        {
            Log.Write($"Could not listen on port {store.Current.Port}: {exception.Message}");
            IsListening = false;
        }
    }

    /// <summary>Updates what can change while the window is hidden.</summary>
    internal void Refresh() => Notify(nameof(Address), nameof(StartWithWindows));

    /// <summary>Forgets unfinished input when the window closes.</summary>
    internal void ResetMessages()
    {
        PortText = Port;
        PortMessage = "";
        FirewallMessage = "";
        CopiedValue = null;
        SetConfirmingNewToken(false);
    }

    private bool CanApplyPort => !IsBusy && ParsePort() is { } port && port != store.Current.Port;

    private ActionOption CreateOption(
        string label,
        PowerAction action,
        Func<AppSettings, bool, AppSettings> change) =>
        new(
            label,
            power.Supported.Contains(action),
            () => store.Current.IsAllowed(action),
            value => store.Update(settings => change(settings, value)));

    private int? ParsePort() =>
        int.TryParse(PortText, NumberStyles.None, CultureInfo.InvariantCulture, out var port)
        && AppSettings.IsValidPort(port)
            ? port
            : null;

    private async Task ApplyPortAsync()
    {
        if (ParsePort() is not { } port)
        {
            return;
        }

        var previous = store.Current.Port;
        IsBusy = true;
        try
        {
            store.Update(settings => settings with { Port = port });
            await StartServerAsync();
            if (IsListening)
            {
                PortMessage = "Change the port in Home Assistant too, and allow it in the firewall.";
                return;
            }

            store.Update(settings => settings with { Port = previous });
            await StartServerAsync();
            PortMessage = $"Port {port} is in use by another app";
        }
        finally
        {
            IsBusy = false;
        }
    }

    private async Task ConfigureFirewallAsync()
    {
        IsBusy = true;
        try
        {
            FirewallMessage = await FirewallConfiguration.RequestAsync(store.Current.Port)
                ? "Allowed for devices in your home network."
                : "Nothing was changed.";
        }
        catch (Exception exception) when (exception is InvalidOperationException or Win32Exception)
        {
            FirewallMessage = exception.Message;
        }
        finally
        {
            IsBusy = false;
        }
    }

    private void Copy(string value)
    {
        try
        {
            // Not stored in the clipboard history, because it might be the access token.
            var data = new DataObject(DataFormats.UnicodeText, value);
            data.SetData("ExcludeClipboardContentFromMonitorProcessing", new MemoryStream([0, 0, 0, 0]));
            Clipboard.SetDataObject(data, copy: true);
            CopiedValue = value;
        }
        catch (COMException)
        {
            // Another app holds the clipboard. Without the check mark, people try again.
            CopiedValue = null;
        }
    }

    private void CreateToken()
    {
        if (!isConfirmingNewToken)
        {
            SetConfirmingNewToken(true);
            return;
        }

        store.Update(settings => settings with { Token = AppSettings.CreateToken() });
        SetConfirmingNewToken(false);
        Notify(nameof(Token));
        // Show where to copy the new one.
        IsSettingsOpen = false;
    }

    private void SetConfirmingNewToken(bool value)
    {
        isConfirmingNewToken = value;
        Notify(nameof(NewTokenLabel), nameof(NewTokenNote));
    }

    private void OnClientSeen(IPAddress? address) => dispatcher.BeginInvoke(() =>
    {
        var client = address is { IsIPv4MappedToIPv6: true } ? address.MapToIPv4() : address;
        lastRequest = $"Last request at {DateTime.Now:t} from {client}";
        Notify(nameof(StatusDetail));
    });

    private void Set<T>(ref T field, T value, [CallerMemberName] string name = "")
    {
        if (!EqualityComparer<T>.Default.Equals(field, value))
        {
            field = value;
            Notify(name);
        }
    }

    private void Notify(params string[] names)
    {
        foreach (var name in names)
        {
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
        }
    }
}
