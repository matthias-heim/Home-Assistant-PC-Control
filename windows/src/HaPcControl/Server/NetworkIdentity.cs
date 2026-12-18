using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;

namespace HaPcControl.Server;

internal static class NetworkIdentity
{
    /// <summary>
    /// Returns the MAC address of the network adapter that has <paramref name="address"/>, which is
    /// the one that has to receive the Wake-on-LAN packet.
    /// </summary>
    internal static string? FindMacAddress(IPAddress? address)
    {
        if (address is null)
        {
            return null;
        }

        if (address.IsIPv4MappedToIPv6)
        {
            address = address.MapToIPv4();
        }

        foreach (var adapter in NetworkInterface.GetAllNetworkInterfaces())
        {
            var physical = adapter.GetPhysicalAddress().GetAddressBytes();
            if (physical.Length == 6
                && adapter.GetIPProperties().UnicastAddresses.Any(
                    candidate => HasSameBytes(candidate.Address, address)))
            {
                return string.Join(':', physical.Select(part => part.ToString("x2")));
            }
        }

        return null;
    }

    /// <summary>Returns the IPv4 address this PC uses to reach its router, if there is one.</summary>
    internal static string? FindLocalAddress() =>
        NetworkInterface.GetAllNetworkInterfaces()
            .Where(adapter => adapter.OperationalStatus == OperationalStatus.Up)
            .Select(adapter => adapter.GetIPProperties())
            .Where(properties => properties.GatewayAddresses.Any(
                gateway => gateway.Address.AddressFamily == AddressFamily.InterNetwork
                    && !gateway.Address.Equals(IPAddress.Any)))
            .SelectMany(properties => properties.UnicastAddresses)
            .FirstOrDefault(address => address.Address.AddressFamily == AddressFamily.InterNetwork)
            ?.Address.ToString();

    // IPAddress.Equals also compares the scope of IPv6 link-local addresses.
    private static bool HasSameBytes(IPAddress left, IPAddress right) =>
        left.GetAddressBytes().AsSpan().SequenceEqual(right.GetAddressBytes());
}
