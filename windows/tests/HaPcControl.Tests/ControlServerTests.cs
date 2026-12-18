using System.IO;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Net.Sockets;
using System.Text.Json;
using HaPcControl.Configuration;
using HaPcControl.Power;
using HaPcControl.Server;

namespace HaPcControl.Tests;

public sealed class ControlServerTests : IAsyncLifetime
{
    private readonly FakePower power = new();
    private readonly HttpClient client = new();
    private readonly int port = FindFreePort();
    private readonly ControlServer server;
    private AppSettings settings = new AppSettings().Completed();

    public ControlServerTests()
    {
        server = new ControlServer(() => settings, power, loopbackOnly: true);
        client.BaseAddress = new Uri($"http://127.0.0.1:{port}/api/v1/");
        Authorize(settings.Token);
    }

    public Task InitializeAsync() => server.StartAsync(port);

    public async Task DisposeAsync()
    {
        client.Dispose();
        await server.DisposeAsync();
    }

    [Fact]
    public async Task StatusDescribesThePc()
    {
        settings = settings with { AllowSleep = false };
        power.Supported = new HashSet<PowerAction>
        {
            PowerAction.Shutdown, PowerAction.Sleep, PowerAction.Restart,
        };

        var status = await client.GetFromJsonAsync<JsonElement>("status");

        Assert.Equal("ha-pc-control", status.GetProperty("app").GetString());
        Assert.Equal(settings.InstanceId, status.GetProperty("instance_id").GetString());
        Assert.Equal(Environment.MachineName, status.GetProperty("hostname").GetString());
        Assert.True(status.TryGetProperty("version", out _));
        Assert.True(status.TryGetProperty("mac_address", out _));
        // Sleep is turned off, and hibernate is not supported.
        Assert.Equal(
            ["shutdown", "restart"],
            status.GetProperty("allowed_actions").EnumerateArray().Select(item => item.GetString()));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("wrong")]
    public async Task RequestsWithoutTheTokenAreRejected(string? token)
    {
        Authorize(token);

        using var status = await client.GetAsync("status");
        using var action = await client.PostAsync("actions/shutdown", null);

        Assert.Equal(HttpStatusCode.Unauthorized, status.StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, action.StatusCode);
        Assert.DoesNotContain(Environment.MachineName, await status.Content.ReadAsStringAsync());
        Assert.Empty(power.Calls);
    }

    [Fact]
    public async Task ANewTokenReplacesTheOldOne()
    {
        settings = settings with { Token = AppSettings.CreateToken() };
        using var old = await client.GetAsync("status");
        Assert.Equal(HttpStatusCode.Unauthorized, old.StatusCode);

        Authorize(settings.Token);
        using var current = await client.GetAsync("status");
        Assert.Equal(HttpStatusCode.OK, current.StatusCode);
    }

    [Theory]
    [InlineData("shutdown", "shutdown")]
    [InlineData("restart", "restart")]
    [InlineData("sleep", "sleep")]
    [InlineData("hibernate", "hibernate")]
    public async Task AllowedActionsAreCarriedOut(string action, string expected)
    {
        using var response = await client.PostAsync($"actions/{action}", null);

        Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        Assert.Equal(expected, await power.NextCall.WaitAsync(TimeSpan.FromSeconds(5)));
    }

    [Fact]
    public async Task ForceIsPassedOn()
    {
        settings = settings with { ForceCloseApps = true };
        using var response = await client.PostAsync("actions/shutdown", null);
        Assert.Equal(["shutdown forced"], power.Calls);
    }

    [Fact]
    public async Task ActionsThatAreTurnedOffAreRefused()
    {
        settings = settings with
        {
            AllowShutdown = false, AllowHibernate = false, AllowSleep = false, AllowRestart = false,
        };
        foreach (var action in new[] { "shutdown", "hibernate", "sleep", "restart" })
        {
            using var response = await client.PostAsync($"actions/{action}", null);
            Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
        }

        await Task.Delay(TimeSpan.FromSeconds(1.5));
        Assert.Empty(power.Calls);
    }

    [Fact]
    public async Task UnsupportedActionsAreRefused()
    {
        power.Supported = new HashSet<PowerAction> { PowerAction.Shutdown };
        using var response = await client.PostAsync("actions/hibernate", null);
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
    }

    [Fact]
    public async Task TheReasonWindowsGivesIsReturned()
    {
        power.Refusal = "The PC is locked";
        using var response = await client.PostAsync("actions/shutdown", null);
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();

        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.Equal("ha-pc-control", body.GetProperty("app").GetString());
        Assert.Equal("The PC is locked", body.GetProperty("message").GetString());
    }

    [Fact]
    public async Task ARepeatedSuspendRequestIsIgnored()
    {
        for (var i = 0; i < 3; i++)
        {
            using var response = await client.PostAsync("actions/sleep", null);
            Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        }

        await Task.Delay(TimeSpan.FromSeconds(1.5));
        Assert.Equal(["sleep"], power.Calls);
    }

    [Theory]
    [InlineData("actions/format")]
    [InlineData("actions/0")]
    [InlineData("actions/shutdown,restart")]
    [InlineData("other")]
    public async Task UnknownAddressesAreNotFound(string path)
    {
        using var response = await client.PostAsync(path, null);
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Empty(power.Calls);
    }

    [Fact]
    public async Task ActionsNeedAPostRequest()
    {
        using var response = await client.GetAsync("actions/shutdown");
        Assert.False(response.IsSuccessStatusCode);
        Assert.Empty(power.Calls);
    }

    [Fact]
    public async Task AnOccupiedPortIsReportedAndCanBeChanged()
    {
        await using var second = new ControlServer(() => settings, power, loopbackOnly: true);
        await Assert.ThrowsAsync<IOException>(() => second.StartAsync(port));

        var other = FindFreePort();
        await second.StartAsync(other);
        using var response = await client.GetAsync($"http://127.0.0.1:{other}/api/v1/status");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    private static int FindFreePort()
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        return ((IPEndPoint)listener.LocalEndpoint).Port;
    }

    private void Authorize(string? token) =>
        client.DefaultRequestHeaders.Authorization =
            token is null ? null : new AuthenticationHeaderValue("Bearer", token);

    private sealed class FakePower : IPowerController
    {
        private readonly TaskCompletionSource<string> nextCall =
            new(TaskCreationOptions.RunContinuationsAsynchronously);

        public List<string> Calls { get; } = [];

        public Task<string> NextCall => nextCall.Task;

        public string? Refusal { get; set; }

        public IReadOnlySet<PowerAction> Supported { get; set; } =
            new HashSet<PowerAction>(Enum.GetValues<PowerAction>());

        public void ShutDown(bool restart, bool force)
        {
            if (Refusal is not null)
            {
                throw new PowerActionException(Refusal);
            }

            Record((restart ? "restart" : "shutdown") + (force ? " forced" : ""));
        }

        public void Suspend(bool hibernate) => Record(hibernate ? "hibernate" : "sleep");

        private void Record(string call)
        {
            lock (Calls)
            {
                Calls.Add(call);
            }

            nextCall.TrySetResult(call);
        }
    }
}
