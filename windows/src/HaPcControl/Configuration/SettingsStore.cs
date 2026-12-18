using System.IO;
using System.Text.Json;

namespace HaPcControl.Configuration;

/// <summary>Holds the current settings and keeps them in a JSON file.</summary>
internal sealed class SettingsStore
{
    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = true };
    private readonly string path;
    private volatile AppSettings current;

    internal SettingsStore(string directory)
    {
        Directory.CreateDirectory(directory);
        path = Path.Combine(directory, "settings.json");
        var loaded = Load();
        IsFirstStart = loaded is null;
        current = (loaded ?? new AppSettings()).Completed();
        if (current != loaded)
        {
            Save(current);
        }
    }

    internal bool IsFirstStart { get; }

    internal AppSettings Current => current;

    internal void Update(Func<AppSettings, AppSettings> change)
    {
        var updated = change(current);
        Save(updated);
        current = updated;
    }

    private AppSettings? Load()
    {
        if (!File.Exists(path))
        {
            return null;
        }

        try
        {
            return JsonSerializer.Deserialize<AppSettings>(File.ReadAllText(path));
        }
        catch (JsonException exception)
        {
            // Keep the broken file, so that the token in it can still be recovered.
            Log.Write($"The settings could not be read and were reset: {exception.Message}");
            File.Move(path, path + ".broken", overwrite: true);
            return null;
        }
    }

    private void Save(AppSettings settings)
    {
        // Replace the file in one step, so that a crash does not leave half of it.
        var temporary = path + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(settings, JsonOptions));
        File.Move(temporary, path, overwrite: true);
    }
}
