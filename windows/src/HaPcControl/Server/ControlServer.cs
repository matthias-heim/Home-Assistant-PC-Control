using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Serialization;
using HaPcControl.Configuration;
using HaPcControl.Power;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.DependencyInjection;

namespace HaPcControl.Server;

/// <summary>The HTTP API that Home Assistant talks to.</summary>
internal sealed class ControlServer(
    Func<AppSettings> settings,
    IPowerController power,
    bool loopbackOnly = false) : IAsyncDisposable
{
    /// <summary>Lets Home Assistant recognize that it reached this app.</summary>
    internal const string AppId = "ha-pc-control";

    // Time for the response to leave the PC before the network goes down.
    private static readonly TimeSpan SuspendDelay = TimeSpan.FromSeconds(1);
    private WebApplication? application;
    private int suspendPending;

    /// <summary>Raised on a worker thread for every request with a valid token.</summary>
    internal event Action<IPAddress?>? ClientSeen;

    internal static string Version { get; } =
        typeof(ControlServer).Assembly
            .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion
        ?? "unknown";

    /// <summary>Starts to listen. Throws <see cref="System.IO.IOException"/> if the port is in use.</summary>
    internal async Task StartAsync(int port)
    {
        await StopAsync();

        var builder = WebApplication.CreateEmptyBuilder(new WebApplicationOptions());
        builder.WebHost.UseKestrelCore().ConfigureKestrel(options =>
        {
            options.AddServerHeader = false;
            options.Limits.MaxRequestBodySize = 1024;
            if (loopbackOnly)
            {
                options.Listen(IPAddress.Loopback, port);
            }
            else
            {
                options.ListenAnyIP(port);
            }
        });
        builder.Services.AddRoutingCore();

        var candidate = builder.Build();
        candidate.Use(AuthorizeAsync);
        candidate.MapGet("/api/v1/status", GetStatus);
        candidate.MapPost("/api/v1/actions/{name}", Execute);
        candidate.MapFallback(() => Error(StatusCodes.Status404NotFound, "Unknown address."));
        try
        {
            await candidate.StartAsync();
        }
        catch
        {
            await candidate.DisposeAsync();
            throw;
        }

        application = candidate;
    }

    internal async Task StopAsync()
    {
        if (application is { } running)
        {
            application = null;
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(2));
            await running.StopAsync(timeout.Token);
            await running.DisposeAsync();
        }
    }

    public async ValueTask DisposeAsync() => await StopAsync();

    private async Task AuthorizeAsync(HttpContext context, RequestDelegate next)
    {
        if (!IsTokenValid(context.Request.Headers.Authorization.ToString()))
        {
            await Error(StatusCodes.Status401Unauthorized, "The access token is missing or wrong.")
                .ExecuteAsync(context);
            return;
        }

        ClientSeen?.Invoke(context.Connection.RemoteIpAddress);
        await next(context);
    }

    private bool IsTokenValid(string header)
    {
        // Hashes have the same length, so the comparison does not reveal anything through timing.
        var expected = SHA256.HashData(Encoding.UTF8.GetBytes($"Bearer {settings().Token}"));
        var actual = SHA256.HashData(Encoding.UTF8.GetBytes(header));
        return CryptographicOperations.FixedTimeEquals(expected, actual);
    }

    private IResult GetStatus(HttpContext context)
    {
        var current = settings();
        return Results.Json(new StatusResponse(
            AppId,
            Version,
            current.InstanceId,
            Environment.MachineName,
            NetworkIdentity.FindMacAddress(context.Connection.LocalIpAddress),
            [.. Enum.GetValues<PowerAction>()
                .Where(action => power.Supported.Contains(action) && current.IsAllowed(action))
                .Select(GetName)]));
    }

    private IResult Execute(HttpContext context, string name)
    {
        if (Enum.GetValues<PowerAction>().Where(candidate => GetName(candidate) == name).ToArray()
            is not [var action])
        {
            return Error(StatusCodes.Status404NotFound, "Unknown action.");
        }

        var client = context.Connection.RemoteIpAddress;
        var current = settings();
        if (!current.IsAllowed(action))
        {
            Log.Write($"Refused {name} from {client}: not allowed");
            return Error(
                StatusCodes.Status403Forbidden,
                "This action is turned off in the PC Control app.");
        }

        if (!power.Supported.Contains(action))
        {
            return Error(StatusCodes.Status409Conflict, "This PC does not support this action.");
        }

        Log.Write($"Received {name} from {client}");
        if (action is PowerAction.Sleep or PowerAction.Hibernate)
        {
            ScheduleSuspend(action is PowerAction.Hibernate);
        }
        else
        {
            try
            {
                power.ShutDown(action is PowerAction.Restart, current.ForceCloseApps);
            }
            catch (PowerActionException exception)
            {
                Log.Write($"Windows refused {name}: {exception.Message}");
                return Error(StatusCodes.Status409Conflict, exception.Message);
            }
        }

        return Results.Json(
            new MessageResponse(AppId, "Accepted."),
            statusCode: StatusCodes.Status202Accepted);
    }

    private void ScheduleSuspend(bool hibernate)
    {
        // A repeated request must not suspend the PC again right after it woke up.
        if (Interlocked.Exchange(ref suspendPending, 1) == 1)
        {
            return;
        }

        _ = Task.Run(async () =>
        {
            try
            {
                await Task.Delay(SuspendDelay);
                power.Suspend(hibernate);
            }
            catch (PowerActionException exception)
            {
                Log.Write(exception.Message);
            }
            finally
            {
                Volatile.Write(ref suspendPending, 0);
            }
        });
    }

    private static string GetName(PowerAction action) => action.ToString().ToLowerInvariant();

    private static IResult Error(int statusCode, string message) =>
        Results.Json(new MessageResponse(AppId, message), statusCode: statusCode);

    private sealed record StatusResponse(
        [property: JsonPropertyName("app")] string App,
        [property: JsonPropertyName("version")] string Version,
        [property: JsonPropertyName("instance_id")] string InstanceId,
        [property: JsonPropertyName("hostname")] string Hostname,
        [property: JsonPropertyName("mac_address")] string? MacAddress,
        [property: JsonPropertyName("allowed_actions")] IReadOnlyList<string> AllowedActions);

    private sealed record MessageResponse(
        [property: JsonPropertyName("app")] string App,
        [property: JsonPropertyName("message")] string Message);
}
