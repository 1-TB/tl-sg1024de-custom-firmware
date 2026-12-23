# Custom firmware for the TP-Link TL-SG1024DE v7

A modern web manager, a JSON API and safe updates for a switch whose last official firmware is from 2023.

![A port in the web manager: live traffic, VLANs, settings and packet counters](docs/port.png)

- **Web manager:** live port panel, traffic graphs, connected devices, VLAN grid, error counters, cable test, backup and restore
- **Safe changes:** if a change cuts you off, it undoes itself
- **Safe updates:** if a new version fails, the old one comes back
- **Fewer open doors:** the Easy Smart protocol and TP-Link's old web pages are gone; you sign in with a personal key
- **[JSON API](docs/API.md)** for everything the web manager does

## Install

You need a TL-SG1024DE with **hardware version 7.0** (see the label underneath), firmware **1.0.0 Build 20230616**, and [Python 3.8+](https://www.python.org/downloads/).

1. Download `tl-sg1024de-installer.pyz` from the [latest release](../../releases).
2. Run it and answer its questions:

       python3 tl-sg1024de-installer.pyz

   On Windows, use `py` instead of `python3`.

It downloads TP-Link's firmware from TP-Link, adds the changes, checks your switch and asks before it installs anything.
**To update later**, run the newer installer in the same folder.

> [!WARNING]
> Unofficial and at your own risk: a failed first installation can brick the switch. So far it has run on one switch.
> Your network is offline for about a minute. **Do not unplug the switch for two minutes.**

> [!IMPORTANT]
> **Back up `api.key`**, which the installer creates. It is the only way into the switch. Never share it or a finished firmware image, which contains it.

## Good to know

- There is no HTTPS. Your key is never sent, but others on the same network could read the answers or alter the page.
- TP-Link's Easy Smart app no longer finds the switch.
- [Going back to TP-Link's firmware](docs/BUILDING.md#going-back-to-tp-links-firmware)

More: [build it yourself](docs/BUILDING.md) · [API](docs/API.md) · [how updates work](docs/UPDATES.md) · [emulator and tests](docs/EMULATOR.md) · [internals](docs/INTERNALS.md) · [changelog](CHANGELOG.md)

[MIT license](LICENSE) for the code here. TP-Link's firmware belongs to TP-Link and is not included. Not affiliated with TP-Link.
