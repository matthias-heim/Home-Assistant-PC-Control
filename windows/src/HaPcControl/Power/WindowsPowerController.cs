using System.ComponentModel;
using System.Runtime.InteropServices;
using HaPcControl.Native;
using FormsApplication = System.Windows.Forms.Application;
using FormsPowerState = System.Windows.Forms.PowerState;

namespace HaPcControl.Power;

internal sealed class WindowsPowerController : IPowerController
{
    private const int ErrorMachineLocked = 1271;
    private const int ErrorShutdownInProgress = 1115;

    public WindowsPowerController()
    {
        var supported = new HashSet<PowerAction> { PowerAction.Shutdown, PowerAction.Restart };
        if (NativeMethods.IsPwrHibernateAllowed())
        {
            supported.Add(PowerAction.Hibernate);
        }

        if (NativeMethods.IsPwrSuspendAllowed())
        {
            supported.Add(PowerAction.Sleep);
        }

        Supported = supported;
    }

    public IReadOnlySet<PowerAction> Supported { get; }

    public void ShutDown(bool restart, bool force)
    {
        try
        {
            EnableShutdownPrivilege();
        }
        catch (Win32Exception exception)
        {
            throw new PowerActionException($"Windows denied the right to shut down: {exception.Message}");
        }

        // Without the hybrid flag this is a full shutdown. Many network cards do not listen for
        // Wake-on-LAN after the hybrid shutdown that Fast Startup uses.
        var flags = restart ? NativeMethods.ShutdownRestart : NativeMethods.ShutdownPowerOff;
        if (force)
        {
            flags |= NativeMethods.ShutdownForceSelf | NativeMethods.ShutdownForceOthers;
        }

        var error = NativeMethods.InitiateShutdown(
            null,
            null,
            0,
            flags,
            NativeMethods.ReasonOtherPlanned);
        switch (error)
        {
            case 0 or ErrorShutdownInProgress:
                return;
            case ErrorMachineLocked:
                throw new PowerActionException(
                    "Windows does not shut down while it is locked, because open apps might have "
                    + "unsaved work. Turn on \"Force apps to close\" in the PC Control app, or use "
                    + "hibernate.");
            default:
                throw new PowerActionException(new Win32Exception(error).Message);
        }
    }

    public void Suspend(bool hibernate)
    {
        var state = hibernate ? FormsPowerState.Hibernate : FormsPowerState.Suspend;
        if (!FormsApplication.SetSuspendState(state, force: false, disableWakeEvent: false))
        {
            throw new PowerActionException("Windows did not suspend the PC.");
        }
    }

    private static void EnableShutdownPrivilege()
    {
        if (!NativeMethods.OpenProcessToken(
                NativeMethods.GetCurrentProcess(),
                NativeMethods.TokenAdjustPrivileges | NativeMethods.TokenQuery,
                out var token))
        {
            throw new Win32Exception(Marshal.GetLastPInvokeError());
        }

        using (token)
        {
            var privileges = new TokenPrivileges
            {
                Count = 1,
                Attributes = NativeMethods.PrivilegeEnabled,
            };
            if (!NativeMethods.LookupPrivilegeValue(null, "SeShutdownPrivilege", out privileges.Luid)
                || !NativeMethods.AdjustTokenPrivileges(token, false, in privileges, 0, 0, 0)
                || Marshal.GetLastPInvokeError() != 0)
            {
                throw new Win32Exception(Marshal.GetLastPInvokeError());
            }
        }
    }
}

/// <summary>Only records what would have happened. Used with <c>--dry-run</c>.</summary>
internal sealed class DryRunPowerController : IPowerController
{
    public IReadOnlySet<PowerAction> Supported { get; } =
        new HashSet<PowerAction>(Enum.GetValues<PowerAction>());

    public void ShutDown(bool restart, bool force) =>
        Log.Write($"Dry run: {(restart ? "restart" : "shutdown")}, force: {force}");

    public void Suspend(bool hibernate) =>
        Log.Write($"Dry run: {(hibernate ? "hibernate" : "sleep")}");
}
