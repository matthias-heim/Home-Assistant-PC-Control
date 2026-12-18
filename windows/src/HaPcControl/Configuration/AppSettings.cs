using System.Security.Cryptography;
using HaPcControl.Power;

namespace HaPcControl.Configuration;

public sealed record AppSettings
{
    public const int DefaultPort = 8723;

    public int Port { get; init; } = DefaultPort;

    /// <summary>Every request has to carry this token.</summary>
    public string Token { get; init; } = "";

    /// <summary>Identifies this PC in Home Assistant, even if its name or address changes.</summary>
    public string InstanceId { get; init; } = "";

    public bool AllowShutdown { get; init; } = true;

    public bool AllowHibernate { get; init; } = true;

    public bool AllowSleep { get; init; } = true;

    public bool AllowRestart { get; init; } = true;

    /// <summary>Shut down and restart even if that loses unsaved work.</summary>
    public bool ForceCloseApps { get; init; }

    public static bool IsValidPort(int port) => port is >= 1024 and <= 65535;

    public static string CreateToken() =>
        Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(24));

    public bool IsAllowed(PowerAction action) => action switch
    {
        PowerAction.Shutdown => AllowShutdown,
        PowerAction.Hibernate => AllowHibernate,
        PowerAction.Sleep => AllowSleep,
        PowerAction.Restart => AllowRestart,
        _ => false,
    };

    /// <summary>Returns these settings with every missing or invalid value filled in.</summary>
    public AppSettings Completed() => this with
    {
        Port = IsValidPort(Port) ? Port : DefaultPort,
        Token = string.IsNullOrWhiteSpace(Token) ? CreateToken() : Token,
        InstanceId = string.IsNullOrWhiteSpace(InstanceId)
            ? Guid.NewGuid().ToString("N")
            : InstanceId,
    };
}
