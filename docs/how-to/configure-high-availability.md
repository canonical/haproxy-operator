(how_to_configure_high_availability)=

# Configure high-availability

High availability (HA) allows the HAProxy charm to continue to function even if some units fail, while maintaining the same address across all units. The charm uses `keepalived` to manage a virtual IP shared between the HAProxy units.

## Scale the HAProxy charm to three units

Deploy the HAProxy charm with three units.

```
juju deploy haproxy --channel=3.2/edge -n 3
```

## Configure a virtual IP

A virtual IP is shared between all HAProxy units and serves as the single entrypoint to all requirer applications. Choose a free address from the same subnet as the HAProxy units. The address must not be assigned to another host and must not be part of a DHCP pool managed by the underlying platform.

The following example uses `10.0.0.50`; replace it with a free address in your environment. The address can optionally include a CIDR prefix length, for example `10.0.0.50/24`.

```
VIP="10.0.0.50"
juju config haproxy vip="${VIP}"
```

The charm installs `keepalived` on each unit only when the `vip` option is set. The generated configuration is written to `/etc/keepalived/conf.d/haproxy.conf` so that it does not overwrite configuration managed by other services that use `keepalived` on the same machine. When the option is removed, the charm stops `keepalived`.

Test the configuration by sending a request to the `$VIP`. You should see that the request is properly handled by HAProxy.

```
curl "${VIP}"
```

If successful, HAProxy will reply with `Default page for the haproxy operator.`.
