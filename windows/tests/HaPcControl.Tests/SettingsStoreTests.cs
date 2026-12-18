using System.IO;
using HaPcControl.Configuration;

namespace HaPcControl.Tests;

public sealed class SettingsStoreTests : IDisposable
{
    private readonly string directory = Directory.CreateTempSubdirectory("HaPcControl").FullName;

    private string SettingsPath => Path.Combine(directory, "settings.json");

    public void Dispose() => Directory.Delete(directory, recursive: true);

    [Fact]
    public void TheFirstStartCreatesATokenThatIsKept()
    {
        var first = new SettingsStore(directory);
        var second = new SettingsStore(directory);

        Assert.True(first.IsFirstStart);
        Assert.False(second.IsFirstStart);
        Assert.Equal(48, first.Current.Token.Length);
        Assert.Equal(first.Current, second.Current);
        Assert.NotEqual(AppSettings.CreateToken(), AppSettings.CreateToken());
    }

    [Fact]
    public void ChangesAreKept()
    {
        new SettingsStore(directory).Update(
            settings => settings with { Port = 9000, AllowRestart = false });
        var reloaded = new SettingsStore(directory).Current;

        Assert.Equal(9000, reloaded.Port);
        Assert.False(reloaded.AllowRestart);
        Assert.True(reloaded.AllowShutdown);
    }

    [Fact]
    public void InvalidValuesAreReplaced()
    {
        File.WriteAllText(SettingsPath, """{ "Port": 99999, "Token": "", "AllowSleep": false }""");
        var settings = new SettingsStore(directory).Current;

        Assert.Equal(AppSettings.DefaultPort, settings.Port);
        Assert.NotEmpty(settings.Token);
        Assert.False(settings.AllowSleep);
    }

    [Fact]
    public void ABrokenFileIsKeptForRecovery()
    {
        File.WriteAllText(SettingsPath, "{ broken");
        var store = new SettingsStore(directory);

        Assert.NotEmpty(store.Current.Token);
        Assert.Equal("{ broken", File.ReadAllText(SettingsPath + ".broken"));
    }
}
