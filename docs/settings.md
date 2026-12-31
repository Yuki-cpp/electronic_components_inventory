# Settings

![The settings, with the password and the access from other devices](screenshots/settings.png)

**Settings** at the bottom of the menu has six tabs: **Access**, **Suppliers**, **Data**, **Agents**, **Appearance** and
**Find**.

On another device, such as your phone, Settings shows only **Data** and **Appearance**, and the Data tab only the dropdown
lists, the datasheets, the KiCad files and the recently deleted parts. The supplier keys, the password, the network access, the
agents, the Find button, backups, parts in a file and the reset are only on the computer that runs the app. On a server, such
as with Docker, everyone who signs in sees all of them.

## Password

One password protects the inventory. Nothing can be seen or changed without it, on this computer or on another device.
Under **Settings** you can change it and sign out all other devices.

If you forget it, close the app and start it once with `--reset-password`. That needs access to the computer itself,
which the password does not replace: the data folder is not encrypted, so anyone who can open your files can read it.

### Without a password

To use the app without a password, choose **Continue without a password** at the first start, or **Settings > Access >
Turn off the password** later. You can turn it on again in the same place. Without a password:

- Everyone who uses the computer can see and change the inventory, and so can other programs that run on it.
- Other devices still get in only if you [open the app to them](#other-devices), but then need no password either. Limit which
  ones may connect. They cannot change the settings, the supplier keys or the password.
- On a server, such as with Docker, there is no such limit. Everyone who can reach it can change the settings, reset the
  inventory and save a backup, which holds your supplier keys. Only do this if something else decides who gets there, such as
  a proxy with its own sign-in.
- AI agents still need their key, and other websites in your browser are still refused.

## Other devices

At first, only the computer that runs the app can open it. **Settings > Open on other devices** opens it to your local
network, for example for your phone, and shows the address to enter there. The address ends in `:8765` unless another
program uses that port. If Windows asks, allow access on private networks.

You can limit this in the same place, also before you turn it on:

- **Address of this computer:** if your computer is on several networks, choose the address the app listens on. It cannot
  be reached at the others.
- **Devices that may connect:** choose a network your computer is on, or enter a range such as `192.168.1.0/24` or
  `192.168.1.0/255.255.255.0`, or the address of one device. Separate several with commas. Others get no page and cannot
  sign in.

If your computer no longer has the chosen address, for example because your router gave it a new one, other devices cannot
connect until you choose again. The app never falls back to all addresses. The computer that runs it can always open it.

On another device you need your password, unless you turned it off. The connection is not encrypted, though, so someone who can record the traffic of your
network could read the password and your data. Only use it on a network you trust. Your supplier keys, the password and
the reset can only be changed on the computer that runs the app. The app refuses connections from the internet.

<img src="screenshots/phone.png" alt="The parts list on a phone" width="260">

## Suppliers

**Suppliers** connects the app to DigiKey, Mouser and LCSC, each of which you can turn on or off. Each section explains how to
get its keys. [Adding parts](adding-parts.md#digikey) says what each one is used for.

- **DigiKey** needs the client ID and secret of an app of your own in DigiKey's API portal. Under **DigiKey account**, you
  sign in to your DigiKey account once: the app then reads your orders when you import one by its number, and creates lists
  in your account from the [refill list](refill.md). For that, its app needs the **Order Status** and **MyLists** APIs.
  **Your country on DigiKey, for prices** sets the country, and so the currency, of its prices.
- **Mouser** needs its Search API key, and optionally its key for carts and orders.
- **LCSC** needs no key.
- **PartReel and EasyEDA** are where the app looks for [KiCad files](kicad.md). Neither needs a key. **Fetch missing KiCad
  files** looks for every part that has no footprint yet, in the background.

The keys are stored unencrypted in your data folder, so do not share that folder or a backup.

## Data

![The data tab, with backups and parts in a file](screenshots/settings-data.png)

On another device, **Fetch missing KiCad files** is on this tab, as the Suppliers tab is not there.

- **Dropdown lists** opens the [lists](parts.md#dropdown-lists) of categories, sizes, locations, custom fields and LED colors.
- **Datasheets** downloads the datasheet PDFs that parts lack, using the links that DigiKey or Mouser give.
- **Recently deleted parts** keeps the last 20 deleted parts, to restore them with their history, files and photos.
- **Backup and restore** and **Automatic backups**, [below](#backup-and-restore).
- **Parts in a file** saves all parts to a file, or adds those of a file. [Adding parts](adding-parts.md#parts-from-a-file)
  explains how.
- **Your data** shows the folder of the inventory, [below](#your-data-folder).
- **Reset the inventory** removes every part and project, with their stock, files and the recently deleted parts. Your
  settings and the values in the dropdown lists stay. Type `RESET` to confirm. It cannot be undone, so save a backup first.

### Your data folder

Everything is in one folder, also shown under **Settings**.

- Windows: `%LOCALAPPDATA%\component-inventory`
- Linux: `~/.local/share/component-inventory`

### Backup and restore

**Settings > Data > Save a backup** saves one file with everything: parts, stock, KiCad files, datasheets, lists and settings.
**Restore a backup** replaces the inventory with such a file, also on another computer or from an older version of the app.
Your password, the devices that are signed in, the AI agents and the network access stay as they are.

A backup is not encrypted and holds your supplier keys, so keep it private. It does not hold your password or the sign-in to
your DigiKey account.

The app also makes backups itself, in the folder `backups` in the data folder: before a new version upgrades your
inventory, before you restore a backup, and before you add the parts of a file. It keeps the last three of each, and
**Settings** lists them. They are complete
copies on the same disk, so save one elsewhere now and then.

To go back to an older version of the app, close it and replace `inventory-v2.sqlite3` in the data folder with a copy of the
backup from before the upgrade.

### From an earlier build

The inventory is in the file `inventory-v2.sqlite3`. Builds from before there was a password used `inventory.sqlite3`. If
that file is there at the first start, the app copies it and leaves the old file as it was. From then on the two are
separate: a change in one does not appear in the other. You sign in to DigiKey again to create lists, because only one of them can use that sign-in.

## AI agents

**Agents** lets an agent such as Claude Code use the inventory, each with its own key. [AI agents](agents.md) explains how to
connect one and what it may do.

## Looks

Choose how the app looks with **Appearance** at the bottom of the menu, or in **Settings > Appearance**, which shows a preview
of each look. Each one has a light and a dark mode, and the choice is kept on that browser.

- **Classic**, the look it always had, **Graphite**, **Blueprint**, **Solder**, **Phosphor** and **High contrast** differ in
  their colors, corners and font.
- **Sketch**, drawn by hand like in Excalidraw, **Circuit board**, **Datasheet**, **Retro desktop**, **Pop** and **Cloud** also
  change the shape of buttons, fields and cards.
- **Board panels** turns each card into a small circuit board, with white print, gold pads and a mounting hole in each corner,
  on a plain page without the traces and the grid of Circuit board.
- **Breadboard** has white panels with rows of holes and a red and a blue rail, and round buttons like the ends of jumper wires.
- **Schematic** draws each card like a schematic sheet: thin red lines, square corners, marks along the top and a title block in
  the corner.
- **Neon** has glowing outlines over a grid, like a synthwave poster, and is best in the dark.
- **Bench instrument** has brushed metal panels held by four screws, and buttons like the keys of a lab power supply.

Phosphor, Neon, Board panels and the looks of the second group come in several colors, such as Sketch in orange or Board
panels in blue, red, purple or black. Click a color under the preview of the look. Each look remembers its own.

![The Sketch look in light mode](screenshots/look-sketch-light.png)

![The Circuit board look in dark mode](screenshots/look-board-dark.png)

![The Board panels look in light mode](screenshots/look-panels-light.png)

| Look | Light | Dark |
|---|---|---|
| Sketch | [light](screenshots/look-sketch-light.png) | [dark](screenshots/look-sketch-dark.png) |
| Circuit board | [light](screenshots/look-board-light.png) | [dark](screenshots/look-board-dark.png) |
| Board panels | [light](screenshots/look-panels-light.png) | [dark](screenshots/look-panels-dark.png) |
| Breadboard | [light](screenshots/look-breadboard-light.png) | [dark](screenshots/look-breadboard-dark.png) |
| Schematic | [light](screenshots/look-schematic-light.png) | [dark](screenshots/look-schematic-dark.png) |
| Neon | [light](screenshots/look-neon-light.png) | [dark](screenshots/look-neon-dark.png) |
| Bench instrument | [light](screenshots/look-bench-light.png) | [dark](screenshots/look-bench-dark.png) |

## Find button

If you have a device that can show where a part is, such as lights on your drawers, enter its address under
**Settings > Find**. Parts and storage locations then get a **Find** button. It sends a POST request with JSON to that
address, such as `{"part": "SS14", "description": "…", "location": "Drawer A12", "quantity": 96}`. From the page of storage
locations, it has only the `location`. The address can be a device on your network or a home automation system.
