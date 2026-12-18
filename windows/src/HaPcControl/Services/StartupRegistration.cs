using System.Security;
using Microsoft.Win32;

namespace HaPcControl.Services;

/// <summary>Starts the app when the user signs in.</summary>
internal static class StartupRegistration
{
    private const string ValueName = "HaPcControl";
    private const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";

    private static string Command => $"\"{Environment.ProcessPath}\"";

    /// <summary>True only if this exe is registered, and not an older copy somewhere else.</summary>
    internal static bool IsEnabled
    {
        get
        {
            try
            {
                using var key = Registry.CurrentUser.OpenSubKey(RunKeyPath);
                return string.Equals(
                    key?.GetValue(ValueName) as string,
                    Command,
                    StringComparison.OrdinalIgnoreCase);
            }
            catch (Exception exception) when (
                exception is UnauthorizedAccessException or SecurityException)
            {
                return false;
            }
        }
    }

    internal static void SetEnabled(bool enabled)
    {
        using var key = Registry.CurrentUser.CreateSubKey(RunKeyPath, writable: true);
        if (enabled)
        {
            key.SetValue(ValueName, Command);
        }
        else
        {
            key.DeleteValue(ValueName, throwOnMissingValue: false);
        }
    }
}
