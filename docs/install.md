# Install and start

The app runs on your own computer and opens in your browser. Install it in one of these ways.

## Windows

1. Download `component-inventory-…-windows-x64.zip` from the [releases page](https://github.com/Yuki-cpp/electronic_components_inventory/releases) and unzip it.
2. Double-click `component-inventory.exe`.

The program is not signed, so Windows may show "Windows protected your PC". Choose **More info**, then **Run anyway**.

## Linux

1. Download `component-inventory-…-linux-x64.tar.gz` from the [releases page](https://github.com/Yuki-cpp/electronic_components_inventory/releases).
2. Unpack and install it:

   ```sh
   tar xzf component-inventory-*-linux-x64.tar.gz
   cd component-inventory-*-linux-x64
   ./install.sh
   ```

This adds the app to your applications menu, for your user only. It needs glibc 2.35 or newer (Ubuntu 22.04,
Debian 12, Fedora 36). Use `./uninstall.sh` to remove it. Your inventory is kept.

## On a server, with Docker

This runs the app on a machine that is always on, such as a NAS, a home server or a Raspberry Pi, for all devices on your
network. You need Docker with Compose, on a 64-bit Intel, AMD or ARM processor.

1. Make a folder for the app and put [compose.yaml](../compose.yaml) in it.
2. Start it there, and look for the setup code:

   ```sh
   docker compose up -d
   docker compose logs
   ```

3. Open `http://<address of the machine>:8765` in a browser. Enter the code and choose a password. Without the code, nobody
   else on your network can claim the app before you. You can also [go without a password](settings.md#without-a-password).

It starts again with the machine. Your inventory is in the `data` folder next to `compose.yaml`, and stays there through
updates and restarts.

| To do this | Run this next to `compose.yaml` |
|---|---|
| Update | `docker compose pull && docker compose up -d` |
| Stop | `docker compose down` |
| Reset a forgotten password | `docker compose exec inventory inventory --reset-password`, which prints a new code |

**To bring an inventory from another computer:** choose **Settings > Data > Save a backup** there, and restore that file in the
same place on the server. Your supplier keys come along. The server keeps its own password, or none.

**To open it under a name** instead of a number, such as `http://nas:8765`, add the name to `compose.yaml` as shown there.
Other names are refused, because websites could use them to reach the app through your browser.

**To listen on one address only,** if the machine has several, put that address in front of the port in `compose.yaml`, as
shown there. A range of devices cannot be chosen on a server, because in a container all devices can seem to have the same
address. Use the firewall of your network for that.

Do not make the port reachable from the internet. The connection is not encrypted. If you have a proxy that adds HTTPS,
the app works behind it, after you add its name to `compose.yaml`.

On a server, everyone who signs in can change the settings, with the supplier keys and the reset. The app cannot spot KiCad
zips in your Downloads folder there, so you add them by hand.

**To try what is not released yet,** use the image `unstable`. It is built from the newest code on `main` that passes the
tests, and can have more mistakes than a release. Run it next to your usual one, with an inventory of its own:

1. Make a second folder, such as `inventory-unstable`, and put a copy of `compose.yaml` in it.
2. In that copy, change `:latest` to `:unstable`, and `"8765:8765"` to `"8766:8765"`.
3. Start it there with `docker compose up -d`, and open it on port 8766. Update it there like the usual one.

To try it with your parts, bring a copy of your inventory as described above. Do not let it use the `data` folder of your
usual one: it may upgrade the inventory in a way that the released version cannot read. It shows the version number of the
last release. This shows the commit it was built from:

```sh
docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' ghcr.io/yuki-cpp/electronic_components_inventory:unstable
```

## With Python

With Python 3.12 or newer, [Node.js](https://nodejs.org) 22.12 or newer and [uv](https://docs.astral.sh/uv/) or
[pipx](https://pipx.pypa.io/), run this in a copy of the source code:

```sh
uv tool install .    # or: pipx install .
component-inventory
```

## Start and stop

The app opens in your browser. Keep its own window open while you use it, and press Ctrl+C there to stop. The first time,
you choose a password, or [continue without one](settings.md#without-a-password). With a password, you stay signed in on
that browser until you sign out or do not use it for 30 days. [First steps](first-steps.md) shows around from there.

| Option | What it does |
|---|---|
| `--data-dir FOLDER` | Keeps the inventory in another folder |
| `--port NUMBER` | Uses this port. Otherwise it is 8764, or a free one if that is taken |
| `--no-browser` | Does not open the browser |
| `--reset-password` | Forgets the password, or the choice to have none, so that you can choose again. Your parts stay |
| `--server` | Runs for other devices on a machine of its own, like the Docker image, on port 8765 |
| `--host-name NAME` | With `--server`: also answers under this name |


The app keeps your inventory in a folder of its own, which [Settings](settings.md#your-data-folder) shows. Updating the app keeps
it, and the app makes a backup before a new version changes it.
