using System.Windows;
using FormsContextMenuStrip = System.Windows.Forms.ContextMenuStrip;
using FormsMouseButtons = System.Windows.Forms.MouseButtons;
using FormsNotifyIcon = System.Windows.Forms.NotifyIcon;
using FormsSystemInformation = System.Windows.Forms.SystemInformation;

namespace HaPcControl.Services;

internal sealed class SystemTrayIcon : IDisposable
{
    private readonly FormsContextMenuStrip contextMenu = new();
    private readonly System.Drawing.Icon icon;
    private readonly FormsNotifyIcon notifyIcon;

    internal SystemTrayIcon(Action toggleWindow, Action showSettings, Action exitApplication)
    {
        contextMenu.Items.Add("Show PC Control", null, (_, _) => toggleWindow());
        contextMenu.Items.Add("Settings", null, (_, _) => showSettings());
        contextMenu.Items.Add("Exit", null, (_, _) => exitApplication());

        using var stream = Application.GetResourceStream(
            new Uri("pack://application:,,,/Assets/icon.ico")).Stream;
        icon = new System.Drawing.Icon(stream, FormsSystemInformation.SmallIconSize);
        notifyIcon = new FormsNotifyIcon
        {
            ContextMenuStrip = contextMenu,
            Icon = icon,
            Text = "PC Control",
            Visible = true,
        };
        notifyIcon.MouseClick += (_, e) =>
        {
            if (e.Button == FormsMouseButtons.Left)
            {
                toggleWindow();
            }
        };
    }

    internal void SetStatus(string status)
    {
        // Windows limits the text to 127 characters.
        var text = $"PC Control — {status}";
        notifyIcon.Text = text.Length <= 127 ? text : text[..127];
    }

    public void Dispose()
    {
        notifyIcon.Visible = false;
        notifyIcon.Dispose();
        icon.Dispose();
        contextMenu.Dispose();
    }
}
