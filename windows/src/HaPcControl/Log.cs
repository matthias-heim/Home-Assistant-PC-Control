using System.Globalization;
using System.IO;

namespace HaPcControl;

/// <summary>A small log file next to the settings, to find out why a PC was shut down.</summary>
internal static class Log
{
    private const long MaximumSize = 512 * 1024;
    private static readonly Lock Gate = new();
    private static string? path;

    internal static void Initialize(string directory) => path = Path.Combine(directory, "log.txt");

    internal static void Write(string message)
    {
        if (path is null)
        {
            return;
        }

        lock (Gate)
        {
            try
            {
                if (new FileInfo(path) is { Exists: true, Length: > MaximumSize })
                {
                    File.Move(path, path + ".old", overwrite: true);
                }

                var time = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
                File.AppendAllText(path, $"{time} {message}{Environment.NewLine}");
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                // Logging must never be the reason that an action fails.
            }
        }
    }
}
