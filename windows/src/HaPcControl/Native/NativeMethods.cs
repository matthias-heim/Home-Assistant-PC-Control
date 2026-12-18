using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace HaPcControl.Native;

[StructLayout(LayoutKind.Sequential)]
internal struct NativeRectangle
{
    public int Left;
    public int Top;
    public int Right;
    public int Bottom;
}

[StructLayout(LayoutKind.Sequential)]
internal struct MonitorInfo
{
    public uint Size;
    public NativeRectangle Monitor;
    public NativeRectangle WorkArea;
    public uint Flags;
}

[StructLayout(LayoutKind.Sequential)]
internal struct Luid
{
    public uint LowPart;
    public int HighPart;
}

/// <summary>TOKEN_PRIVILEGES with room for exactly one privilege.</summary>
[StructLayout(LayoutKind.Sequential)]
internal struct TokenPrivileges
{
    public uint Count;
    public Luid Luid;
    public uint Attributes;
}

internal static partial class NativeMethods
{
    internal const uint TokenQuery = 0x0008;
    internal const uint TokenAdjustPrivileges = 0x0020;
    internal const uint PrivilegeEnabled = 0x0002;

    internal const uint ShutdownForceOthers = 0x0001;
    internal const uint ShutdownForceSelf = 0x0002;
    internal const uint ShutdownRestart = 0x0004;
    internal const uint ShutdownPowerOff = 0x0008;
    internal const uint ReasonOtherPlanned = 0x80000000;

    internal const uint MonitorDefaultToPrimary = 1;
    internal const uint SwpNoSize = 0x0001;
    internal const uint SwpNoZOrder = 0x0004;
    internal const uint SwpNoActivate = 0x0010;

    [LibraryImport("powrprof.dll")]
    [return: MarshalAs(UnmanagedType.U1)]
    internal static partial bool IsPwrHibernateAllowed();

    [LibraryImport("powrprof.dll")]
    [return: MarshalAs(UnmanagedType.U1)]
    internal static partial bool IsPwrSuspendAllowed();

    /// <returns>A Windows error code, 0 on success.</returns>
    [LibraryImport(
        "advapi32.dll",
        EntryPoint = "InitiateShutdownW",
        StringMarshalling = StringMarshalling.Utf16)]
    internal static partial int InitiateShutdown(
        string? machineName,
        string? message,
        uint gracePeriodSeconds,
        uint flags,
        uint reason);

    [LibraryImport("kernel32.dll")]
    internal static partial nint GetCurrentProcess();

    [LibraryImport("advapi32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    internal static partial bool OpenProcessToken(
        nint process,
        uint access,
        out SafeAccessTokenHandle token);

    [LibraryImport(
        "advapi32.dll",
        EntryPoint = "LookupPrivilegeValueW",
        SetLastError = true,
        StringMarshalling = StringMarshalling.Utf16)]
    [return: MarshalAs(UnmanagedType.Bool)]
    internal static partial bool LookupPrivilegeValue(string? system, string name, out Luid luid);

    [LibraryImport("advapi32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    internal static partial bool AdjustTokenPrivileges(
        SafeAccessTokenHandle token,
        [MarshalAs(UnmanagedType.Bool)] bool disableAll,
        in TokenPrivileges newState,
        uint bufferLength,
        nint previousState,
        nint returnLength);

    [LibraryImport("user32.dll")]
    internal static partial nint MonitorFromWindow(nint window, uint flags);

    [LibraryImport("user32.dll", EntryPoint = "GetMonitorInfoW")]
    [return: MarshalAs(UnmanagedType.Bool)]
    internal static partial bool GetMonitorInfo(nint monitor, ref MonitorInfo info);

    [LibraryImport("shcore.dll")]
    internal static partial int GetDpiForMonitor(nint monitor, int type, out uint x, out uint y);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    internal static partial bool GetWindowRect(nint window, out NativeRectangle rectangle);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    internal static partial bool SetWindowPos(
        nint window,
        nint insertAfter,
        int x,
        int y,
        int width,
        int height,
        uint flags);
}
