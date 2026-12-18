using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;

namespace HaPcControl.Services;

/// <summary>
/// Opens the Windows Firewall for the HTTP port and for ping. This needs administrator rights, so
/// the app starts itself once more with those rights, only for this.
/// </summary>
internal static class FirewallConfiguration
{
    internal const string Argument = "--configure-firewall";
    private const string HttpRule = "PC Control for Home Assistant (HTTP)";
    private const string PingRule = "PC Control for Home Assistant (Ping)";
    private const int ErrorCancelled = 1223;

    /// <returns>True if the rules were created, false if the user declined.</returns>
    internal static async Task<bool> RequestAsync(int port)
    {
        try
        {
            using var process = Process.Start(new ProcessStartInfo
            {
                FileName = Environment.ProcessPath,
                Arguments = string.Create(CultureInfo.InvariantCulture, $"{Argument} {port}"),
                UseShellExecute = true,
                Verb = "runas",
            }) ?? throw new InvalidOperationException("The app could not be started as administrator.");
            await process.WaitForExitAsync();
            return process.ExitCode == 0
                ? true
                : throw new InvalidOperationException("Windows did not accept the firewall rules.");
        }
        catch (Win32Exception exception) when (exception.NativeErrorCode == ErrorCancelled)
        {
            return false;
        }
    }

    /// <summary>Runs in the process with administrator rights.</summary>
    internal static bool Apply(int port)
    {
        foreach (var command in GetCleanupCommands(Environment.ProcessPath!))
        {
            // Fails if there is nothing to delete.
            RunNetsh(command);
        }

        return GetRuleCommands(port).All(RunNetsh);
    }

    /// <summary>
    /// Removes rules of earlier runs, and the blocking rules Windows creates when its own firewall
    /// prompt is dismissed. Those would win over the rules that allow access.
    /// </summary>
    internal static IEnumerable<string[]> GetCleanupCommands(string executable) =>
    [
        ["advfirewall", "firewall", "delete", "rule", $"name={HttpRule}"],
        ["advfirewall", "firewall", "delete", "rule", $"name={PingRule}"],
        ["advfirewall", "firewall", "delete", "rule", "name=all", "dir=in", $"program={executable}"],
    ];

    internal static IEnumerable<string[]> GetRuleCommands(int port) =>
    [
        [
            "advfirewall", "firewall", "add", "rule", $"name={HttpRule}", "dir=in", "action=allow",
            "protocol=TCP", string.Create(CultureInfo.InvariantCulture, $"localport={port}"),
            "profile=private,domain", "remoteip=localsubnet",
        ],
        [
            "advfirewall", "firewall", "add", "rule", $"name={PingRule}", "dir=in", "action=allow",
            "protocol=icmpv4:8,any", "profile=private,domain", "remoteip=localsubnet",
        ],
    ];

    private static bool RunNetsh(string[] arguments)
    {
        var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "netsh.exe"))
        {
            CreateNoWindow = true,
            UseShellExecute = false,
        };
        foreach (var argument in arguments)
        {
            start.ArgumentList.Add(argument);
        }

        using var process = Process.Start(start)!;
        process.WaitForExit();
        return process.ExitCode == 0;
    }
}
