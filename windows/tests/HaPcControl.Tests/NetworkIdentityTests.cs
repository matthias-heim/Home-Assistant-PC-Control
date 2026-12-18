using System.Net;
using HaPcControl.Server;

namespace HaPcControl.Tests;

public sealed class NetworkIdentityTests
{
    [Fact]
    public void TheAdapterOfTheLocalAddressIsFound()
    {
        if (NetworkIdentity.FindLocalAddress() is not { } address)
        {
            return; // This PC is offline.
        }

        var mac = NetworkIdentity.FindMacAddress(IPAddress.Parse(address));
        Assert.Matches("^([0-9a-f]{2}:){5}[0-9a-f]{2}$", mac);

        // Kestrel reports IPv4 connections like this when it listens on all addresses.
        Assert.Equal(mac, NetworkIdentity.FindMacAddress(IPAddress.Parse(address).MapToIPv6()));
    }

    [Fact]
    public void AddressesWithoutAnAdapterHaveNoMacAddress()
    {
        Assert.Null(NetworkIdentity.FindMacAddress(null));
        Assert.Null(NetworkIdentity.FindMacAddress(IPAddress.Loopback));
        Assert.Null(NetworkIdentity.FindMacAddress(IPAddress.Parse("192.0.2.1")));
    }
}
