using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using HaPcControl.Native;

namespace HaPcControl.Views;

/// <summary>Keeps the window above the notification area of the primary monitor.</summary>
/// <remarks>
/// Uses physical pixels. WPF converts its own units with the DPI from when the window was last
/// visible, which is wrong if the display scale changed in the meantime.
/// </remarks>
internal static class FlyoutPlacement
{
    private const double EdgeMargin = 12;
    private const double DefaultDpi = 96;

    internal static void PlaceInBottomCorner(Window window)
    {
        var handle = new WindowInteropHelper(window).Handle;
        if (handle == 0)
        {
            return;
        }

        var monitor = NativeMethods.MonitorFromWindow(0, NativeMethods.MonitorDefaultToPrimary);
        var info = new MonitorInfo { Size = (uint)Marshal.SizeOf<MonitorInfo>() };
        if (!NativeMethods.GetMonitorInfo(monitor, ref info)
            || !NativeMethods.GetWindowRect(handle, out var bounds))
        {
            return;
        }

        var scale = NativeMethods.GetDpiForMonitor(monitor, 0, out var dpi, out _) == 0
            ? dpi / DefaultDpi
            : 1;
        var margin = (int)Math.Round(EdgeMargin * scale);
        NativeMethods.SetWindowPos(
            handle,
            0,
            info.WorkArea.Right - (bounds.Right - bounds.Left) - margin,
            info.WorkArea.Bottom - (bounds.Bottom - bounds.Top) - margin,
            0,
            0,
            NativeMethods.SwpNoSize | NativeMethods.SwpNoZOrder | NativeMethods.SwpNoActivate);
    }
}
