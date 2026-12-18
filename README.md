# PC Control for Home Assistant

Start, shut down, hibernate, sleep and restart a Windows PC from Home Assistant, and see whether it
is running.

![The dashboard card, with the PC on and off](docs/card.png)

It has two parts:

- **The integration** for Home Assistant, which includes the dashboard card.
- **The Windows app**, which sits next to the clock on your PC and carries out what Home Assistant
  asks for. You choose which actions it allows.

> [!NOTE]
> This is an early version, and it is not widely tested yet. Save your work before you try it.

## Requirements

- Home Assistant 2026.11 or newer
- Windows 10 or 11 (64-bit)
- Home Assistant and the PC in the same network

<!-- ha-marketplace:exclude-start -->
## Installation

### 1. The Windows app

1. Download `HaPcControl.exe` from the
   [latest release](https://github.com/matthias-heim/Home-Assistant-PC-Control/releases/latest)
   and put it in a folder where it can stay.
2. Start it. Windows warns about the download, because the app is not signed: select **More info**,
   then **Run anyway**.
3. Open the settings with the gear icon:
   - Under **Windows Firewall**, select **Allow**.
   - Turn on **Start when you sign in to Windows**.
   - Turn off the remote actions you don't want.

### 2. The integration

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=matthias-heim&repository=Home-Assistant-PC-Control&category=integration)

Or go to **Settings > Marketplace**, select **Add from link**, and enter
`matthias-heim/Home-Assistant-PC-Control`.
<!-- ha-marketplace:exclude-end -->

## Setup

The PC has to be on, with the [Windows app](https://github.com/matthias-heim/Home-Assistant-PC-Control/releases/latest)
running.

1. [Add the PC Control integration](https://my.home-assistant.io/redirect/config_flow_start/?domain=pc_control).
2. Enter the host, port and access token. The Windows app shows all three, with buttons to copy them.
3. Choose how to start the PC:

| Method | What you need |
| --- | --- |
| **Wake-on-LAN** | Wake-on-LAN turned on in the BIOS, and in the settings of the network adapter in Windows. Works best with a network cable. |
| **Smart socket** | The BIOS option to start after a power loss, often called *Restore on AC Power Loss*. |
| **Wake-on-LAN, then the smart socket** | Both. The power is only cycled if the PC does not react within a minute. |

The smart socket and its power sensor are optional. The power sensor is useful even with
Wake-on-LAN, because it also shows a PC that has power but is not reachable.

Reserve the IP address of the PC in your router, so that it does not change.

## Dashboard card

Reload the browser after the installation, then edit a dashboard and add the **PC Control** card.
There is no resource to add. In YAML:

```yaml
type: custom:pc-control-card
entity: sensor.my_pc_status
name: Gaming PC # optional
show_signals: true # ping, app and power draw
confirm: true # ask before stopping or restarting the PC
```

## States

| State | Meaning |
| --- | --- |
| On | The app answers. |
| On, app not running | The PC answers a ping, but the app does not. This is normal until you sign in to Windows. |
| Powered, not responding | Only the power draw shows that the PC is running. |
| Starting, Stopping, Restarting | You asked for it, and it is not complete yet. |
| Off | None of the signals shows a running PC. |

For automations, there is a status sensor, a *Running* binary sensor, and a button for every action.
Buttons are unavailable while the PC can't carry out the action, or the app does not allow it.

## Good to know

- **The app runs after you sign in.** A PC that was shut down can't be stopped remotely until
  somebody signs in. After hibernate or sleep, the app keeps running, even while Windows is locked.
- **Shutting down while Windows is locked** only works with **Force apps to close** turned on in
  the app. Windows refuses it otherwise, to protect unsaved work. Hibernate works either way.
- **The power is never cut while the PC might be running.** That is the case if it answers, draws
  power, was seen in the last minute, or if the power sensor has no value.
- **Prefer hibernate over sleep with a smart socket.** Cutting the power of a sleeping PC loses
  your open work. Home Assistant only wakes a PC that it put to sleep itself, but it can't know
  about a PC you put to sleep by hand.

## Troubleshooting

**Home Assistant can't connect.** Select **Allow** under **Windows Firewall** in the app again. It
opens the port for devices in the same network, as long as Windows treats the network as *private*.
To check, go to **Settings > Network & internet** in Windows and open the properties of your network.

**Ping is always off.** Windows blocks ping by default. The same button allows it.

**Wake-on-LAN does not work.** Home Assistant needs to send to the whole network. In a container,
that needs host networking.

**The PC did something unexpected.** The app writes every request to
`%LOCALAPPDATA%\HaPcControl\log.txt`.

## Security

Every request needs the access token, which the app creates at random. The connection is not
encrypted, so use it only in a network you trust, and don't forward the port in your router. If the
token leaks, create a new one in the settings of the app.

## Development

The integration, on Linux or WSL with Python 3.14:

```sh
pip install -r requirements_test.txt
ruff check . && pytest
```

The Windows app, with the .NET 10 SDK:

```sh
cd windows
dotnet test HaPcControl.slnx
dotnet run --project src/HaPcControl -- --dry-run
```

With `--dry-run`, the app only logs the actions, uses separate settings, and accepts requests from
the same PC only.

<details>
<summary>HTTP API</summary>

All requests need the header `Authorization: Bearer <token>`.

| Request | Response |
| --- | --- |
| `GET /api/v1/status` | Version, host name, MAC address and the allowed actions |
| `POST /api/v1/actions/{action}` | `202` if accepted, `403` if turned off, `409` if Windows refuses. The actions are `shutdown`, `hibernate`, `sleep` and `restart`. |

</details>

### Release a version

Go to **Actions > Release** on GitHub and select **Run workflow**. It tests and builds both parts,
creates the tag, and publishes the release.

[Nerdbank.GitVersioning](https://github.com/dotnet/Nerdbank.GitVersioning) sets the version: the
first two numbers are in `version.json`, and the last one goes up with every commit. Change
`version.json` only for a bigger step, such as `1.0`.

## License

[MIT](LICENSE). The icons in the Windows app are from Microsoft's Fluent UI System Icons, see
[third-party notices](THIRD-PARTY-NOTICES.md).
