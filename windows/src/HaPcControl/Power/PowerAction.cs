namespace HaPcControl.Power;

/// <summary>Remote actions. The lower-case names are part of the HTTP API.</summary>
public enum PowerAction
{
    Shutdown,
    Hibernate,
    Sleep,
    Restart,
}

/// <summary>The action could not be carried out. The message is shown in Home Assistant.</summary>
public sealed class PowerActionException(string message) : Exception(message);

public interface IPowerController
{
    /// <summary>The actions this PC is able to carry out, whether they are allowed or not.</summary>
    IReadOnlySet<PowerAction> Supported { get; }

    /// <summary>
    /// Starts to shut down or restart, and returns right away. Throws
    /// <see cref="PowerActionException"/> if Windows refuses.
    /// </summary>
    void ShutDown(bool restart, bool force);

    /// <summary>Suspends the PC. Returns after it woke up again.</summary>
    void Suspend(bool hibernate);
}
