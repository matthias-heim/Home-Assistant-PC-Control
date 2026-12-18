namespace HaPcControl.Services;

/// <summary>Makes a second start show the window of the running app instead.</summary>
internal sealed class SingleInstance : IDisposable
{
    private readonly EventWaitHandle activation;
    private RegisteredWaitHandle? registration;

    private SingleInstance(EventWaitHandle activation) => this.activation = activation;

    internal static SingleInstance? TryAcquire(string name)
    {
        // The named event exists as long as the first instance runs, so it also is the lock.
        var activation = new EventWaitHandle(
            initialState: false,
            EventResetMode.AutoReset,
            $@"Local\{name}",
            out var isFirst);
        if (isFirst)
        {
            return new SingleInstance(activation);
        }

        activation.Set();
        activation.Dispose();
        return null;
    }

    internal void OnActivated(Action activated) =>
        registration = ThreadPool.RegisterWaitForSingleObject(
            activation,
            (_, _) => activated(),
            state: null,
            Timeout.Infinite,
            executeOnlyOnce: false);

    public void Dispose()
    {
        registration?.Unregister(null);
        activation.Dispose();
    }
}
