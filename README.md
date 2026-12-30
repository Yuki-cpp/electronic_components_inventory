# Component Inventory

> [!WARNING]
> This app is 100% vibe-coded: all of its code was written by an AI. Do not expect quality, stability or safety. Use it
> at your own risk. It comes with no warranty or guarantee of any kind, as the [MIT license](LICENSE) says.

Keep track of your resistors, capacitors, chips and other electronic parts. The app runs on your own computer and
opens in your browser, behind a password unless you turn that off. It works on Windows and Linux, and on your phone while it runs on your
computer.

![The parts list, with a category tree and the stock, location and KiCad files of each part](docs/screenshots/parts.png)

- **Parts list** with a search that understands values such as 100nF or 4k7, a category tree, storage locations, datasheets and custom fields
- **Stock history** with notes and undo, and a page of what is in each storage location
- **Comparison** of up to four parts side by side, with specifications, prices, and 3D models at the same scale
- **Stock matrices** that show what you have by value and size, voltage, current or power
- **Calculators** for voltage dividers, LED resistors, RC filters and regulator feedback, which choose from the values you own
- **DigiKey, Mouser and LCSC import** from an order number, a photo of the label on a bag, DigiKey order PDFs or an LCSC order
  file, with part details, and with datasheets from DigiKey and Mouser
- **Projects** with a parts list, notes, photos and files. See what is missing, and take the parts from your stock when you build
- **Power budget** of a project: the load on each supply, the heat in its regulators, and the battery life
- **Search and refill** from an empty matrix cell or your parts list, with the prices of DigiKey and Mouser, and one DigiKey
  list or Mouser cart for many parts
- **AI agents** such as Claude Code can look through your parts and plan projects with them, if you let them
- **KiCad files** for each part, fetched from PartReel and EasyEDA or added by you, merged into one symbol library and one footprint library with the 3D
  models inside, and previews of the symbol, footprint and 3D model in the part's details

![The stock matrix of resistors, by resistance and size](docs/screenshots/matrix.png)

[CHANGELOG.md](CHANGELOG.md) lists what each version brings.

## Install

### Windows

1. Download `component-inventory-…-windows-x64.zip` from the releases page and unzip it.
2. Double-click `component-inventory.exe`.

The program is not signed, so Windows may show "Windows protected your PC". Choose **More info**, then **Run anyway**.

### Linux

1. Download `component-inventory-…-linux-x64.tar.gz` from the releases page.
2. Unpack and install it:

   ```sh
   tar xzf component-inventory-*-linux-x64.tar.gz
   cd component-inventory-*-linux-x64
   ./install.sh
   ```

This adds the app to your applications menu, for your user only. It needs glibc 2.35 or newer (Ubuntu 22.04,
Debian 12, Fedora 36). Use `./uninstall.sh` to remove it. Your inventory is kept.

### On a server, with Docker

This runs the app on a machine that is always on, such as a NAS, a home server or a Raspberry Pi, for all devices on your
network. You need Docker with Compose, on a 64-bit Intel, AMD or ARM processor.

1. Make a folder for the app and put [compose.yaml](compose.yaml) in it.
2. Start it there, and look for the setup code:

   ```sh
   docker compose up -d
   docker compose logs
   ```

3. Open `http://<address of the machine>:8765` in a browser. Enter the code and choose a password. Without the code, nobody
   else on your network can claim the app before you. You can also [go without a password](#password).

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

### With Python

With Python 3.12 or newer, [Node.js](https://nodejs.org) 22.12 or newer and [uv](https://docs.astral.sh/uv/) or
[pipx](https://pipx.pypa.io/), run this in a copy of the source code:

```sh
uv tool install .    # or: pipx install .
component-inventory
```

## Use

The app opens in your browser. Keep its own window open while you use it, and press Ctrl+C there to stop. The first time,
you choose a password, or [continue without one](#password). With a password, you stay signed in on that browser until you
sign out or do not use it for 30 days.

| Option | What it does |
|---|---|
| `--data-dir FOLDER` | Keeps the inventory in another folder |
| `--port NUMBER` | Uses this port. Otherwise it is 8764, or a free one if that is taken |
| `--no-browser` | Does not open the browser |
| `--reset-password` | Forgets the password, or the choice to have none, so that you can choose again. Your parts stay |
| `--server` | Runs for other devices on a machine of its own, like the Docker image, on port 8765 |
| `--host-name NAME` | With `--server`: also answers under this name |

### Looks

Choose how the app looks with **Appearance** at the bottom of the menu, or in **Settings > Appearance**, which shows a preview
of each look. Each one has a light and a dark mode, and the choice is kept on that browser.

- **Classic**, the look it always had, **Graphite**, **Blueprint**, **Solder**, **Phosphor** and **High contrast** differ in
  their colors, corners and font.
- **Sketch**, drawn by hand like in Excalidraw, **Circuit board**, **Datasheet**, **Retro desktop**, **Pop** and **Cloud** also
  change the shape of buttons, fields and cards.

Phosphor and all looks in the second group come in several colors, such as Sketch in orange or a Circuit board in blue, red,
purple or black. Click a color under the preview of the look. Each look remembers its own.

### Your data

Everything is in one folder, also shown under **Settings**.

- Windows: `%LOCALAPPDATA%\component-inventory`
- Linux: `~/.local/share/component-inventory`

#### Backup and restore

**Settings > Data > Save a backup** saves one file with everything: parts, stock, KiCad files, datasheets, lists and settings.
**Restore a backup** replaces the inventory with such a file, also on another computer or from an older version of the app.
Your password, the devices that are signed in, the AI agents and the network access stay as they are.

A backup is not encrypted and holds your supplier keys, so keep it private. It does not hold your password or the DigiKey
sign-in for lists.

The app also makes backups itself, in the folder `backups` in the data folder: before a new version upgrades your
inventory, and before you restore a backup. It keeps the last three of each, and **Settings** lists them. They are complete
copies on the same disk, so save one elsewhere now and then.

To go back to an older version of the app, close it and replace `inventory-v2.sqlite3` in the data folder with a copy of the
backup from before the upgrade.

#### From an earlier build

The inventory is in the file `inventory-v2.sqlite3`. Builds from before there was a password used `inventory.sqlite3`. If
that file is there at the first start, the app copies it and leaves the old file as it was. From then on the two are
separate: a change in one does not appear in the other. You sign in to DigiKey again to create lists, because only one of them can use that sign-in.

### Password

One password protects the inventory. Nothing can be seen or changed without it, on this computer or on another device.
Under **Settings** you can change it and sign out all other devices.

If you forget it, close the app and start it once with `--reset-password`. That needs access to the computer itself,
which the password does not replace: the data folder is not encrypted, so anyone who can open your files can read it.

**To use the app without a password,** choose **Continue without a password** at the first start, or **Settings > Access >
Turn off the password** later. You can turn it on again in the same place. Without a password:

- Everyone who uses the computer can see and change the inventory, and so can other programs that run on it.
- Other devices still get in only if you [open the app to them](#other-devices), but then need no password either. Limit which
  ones may connect. They cannot change the settings, the supplier keys or the password.
- On a server, such as with Docker, there is no such limit. Everyone who can reach it can change the settings, reset the
  inventory and save a backup, which holds your supplier keys. Only do this if something else decides who gets there, such as
  a proxy with its own sign-in.
- AI agents still need their key, and other websites in your browser are still refused.

### Other devices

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

<img src="docs/screenshots/phone.png" alt="The parts list on a phone" width="260">

### DigiKey

Order numbers, part details and datasheet links come from DigiKey's official API, which needs your own free key.
**Settings** explains how to get one. The key is stored unencrypted in your data folder, so do not share that folder.
Without a key, you can still import order PDFs.

### Mouser

Mouser is off until you turn it on in **Settings**. Its official API needs your own keys, and there are two:

- The **Search API** key is for part details and prices.
- The key for **Cart, Order and Order History** is for creating carts and importing orders by number. You can leave it out.

**Settings** explains where to get both. They are stored like DigiKey's key. Mouser allows 1,000 requests a day.

DigiKey and Mouser can each be turned on or off. When both are connected, you choose which one to use each time. Mouser
differs in a few ways:

- Orders can be imported by number only, not from a PDF.
- The search from a stock matrix looks for words, because Mouser's API has no filters. The app checks the descriptions
  it finds and tells you when one leaves something out.
- Prices are in the currency of your Mouser account.

### LCSC

LCSC is off until you turn it on in **Settings**. It works without a key, because LCSC has to approve each user of its API. The
app can:

- fill in a part from its LCSC number, such as `C25804`, or the manufacturer's
- read the labels on LCSC bags
- import an order from a CSV file. Export it from the order on LCSC's website, and choose it under **Import an order**. It needs
  the columns `LCSC Part Number` and `Order Qty.` or `Quantity`.

Part details come from [JLCSearch](https://jlcsearch.tscircuit.com/), and the manufacturer from EasyEDA. Neither is LCSC's
official service. They do not know every part, and they only list its values, not what each value means. The app leaves
out what could mean two things, so check the specifications before you save. There are no datasheets, prices or stock from
LCSC, so it is not in the refill list or the search from a stock matrix, and the app cannot open an order by its number.

### Scan an order

Open the app [on your phone](#other-devices), choose **Import an order > Scan a label** and take a photo of the square barcode
on a DigiKey, Mouser or LCSC bag. Several bags can be in one photo. Then choose:

- **Get whole order** asks the supplier for the order that the bag belongs to, so one bag is enough. It needs the same keys as
  importing by order number. For Mouser it does not work if you gave the order a purchase order number of your own, because
  the label then has that one instead. It does not work for LCSC.
- **Import only these bags** uses the part numbers and quantities on the labels, so scan each bag. It works without any key.
  With one, or for LCSC, the app looks up the details of the parts.

You check the lines before anything is saved. The photo is read on your phone and not sent anywhere.

### Imported orders

The app remembers the orders you import, whether from their number, a PDF or a label. If you import one again, it tells you and
skips the lines you already have, so that nothing is counted twice. You can still choose to add them. If you scanned some bags
first, the whole order adds only what is left. **Import an order** lists the orders you imported, with their parts.

- If you undo the change in a part's stock history or delete the part, its line counts as not imported.
- Orders from before the app had this list are not in it. An order PDF or label without an order number is not recognized.

### Parts list

The search box looks for every word you type. Values can be written in any common way: `100nF`, `0.1uF` and `100 nF` find
the same capacitors, and `4k7`, `4.7k` and `4700` the same resistors. If nothing is found because of a typing mistake, the
app suggests another word. Press `/` on any page to go to the search.

Click a part to see its main values and symbol, change its stock, and get its datasheet or footprint. Tick parts on the
left to change their location, category or minimum stock together, add them to a list, or delete them.

This panel opens beside the list, or on top of it on a small screen. The left and right arrow keys go to the previous and
next part, and Escape closes it. Beside the list, drag its left edge to change the width, or double-click it for the
usual width.

Choose **Details** in the panel for a page with everything about the part, in four tabs:

- **Overview:** the main values, the stock, and its symbol, footprint and 3D model.
- **Specifications:** all of them, with your custom fields and the datasheet values.
- **Projects:** the projects that use it, its power profile and its companion parts.
- **Files and history:** its datasheet and KiCad files, to fetch, add or remove, and the stock history.

This is also where you edit, copy or delete it. The arrow keys go to the next part on the same tab, with the same filters, and
Escape goes back to the list.

![The overview of a part, with its stock and its symbol](docs/screenshots/part-details.png)

**Stock history** in the details lists the last 50 changes, with your notes. **Undo** takes a change back by the same number
of pieces, so later changes stay. Changes from before the app had this list are not in it.

A part's **Minimum stock** is optional. Below it, the part is marked and shown under **Running low**.

When a resistor, capacitor, inductor, LED or diode runs out or low, its details list **Substitutes in stock**: parts you own
with the same value and size, and with ratings and a tolerance that are at least as good. A ceramic capacitor can also be
replaced by one with a more stable dielectric, such as X5R by X7R. If a rating is not filled in for one of the two parts,
the list tells you to check it. Always compare the datasheets where other properties matter to your circuit.

**Spreadsheet** saves the parts shown, with their filters, as a CSV file. **Storage locations** in the menu shows what is in
each drawer or box.

To add a part like one you have, open the **⋯** menu in its details and choose **Copy this part**.

### Projects

Projects have their own group in the menu, next to the inventory, with the ones you are working on one click away. The
**Home** page shows them with what runs low. Each project has four tabs: **Parts**, **Power**, **Companions** and
**Calculators**.

A project lists the parts that **one unit** needs. **Add parts** opens your inventory: search it or choose a type, click each
part you want, and add them all together. Click a part again for one more, or press Enter to choose the first one of the list.
A part number that you do not own yet can be added too. When the new parts need others around them, the app then offers those
[companion parts](#companion-parts). Tick what you want, and choose the part where several in your stock suit.

**Paste a list** takes one part on each line, such as `4x 10k 0603`, or rows copied from a spreadsheet or CSV file. Check what
the app found before you add it. When you later add or import a part with a listed number, the project uses it from then on.

Enter how many **units to build** to see what is short. If you own enough of a part with the same value and size, and with
ratings that are at least as good, the app offers it as a substitute. **Add what is missing to the refill list** leaves out
what is on order already. Each project is checked on its own: parts are not set aside, so two projects can count the same ones.

**Build** lists the parts by storage location. Tick them off as you collect them, and change a number if you used more or fewer.
**Take the parts from the stock** then changes the stock. Undo a build on the project's page, not in the history of a part.

A project can also be a part of another one, such as a buck converter that you use in several designs. Choose it under **My
projects** where you add parts. Its own parts then count when you check the stock, refill and build.

Large photos are made smaller before they are saved. A deleted project can be restored from the list of projects, which keeps
the last ten.

![A project, with its parts, what is missing for two units, and its notes](docs/screenshots/project.png)

#### Power budget

**Plan the power** on a project's page opens its power budget. Add the part that powers it, such as a USB socket or a battery,
and it makes its supply rail. Then add a regulator and choose the rail that feeds it, and it makes the next one. Both use the
**Datasheet values** of the part, so fill them in once, or let an [AI agent](#ai-agents) read them from the datasheet. You can
also enter a rail without a part, with **Add a rail**.

Then enter what one piece of each other part draws, such as `20 mA` or `5 uA`. A number without a unit is in mA.

- **The load** on a rail counts every part on it as active at once. Enter the most a rail can give to see when it is too much.
- **The limit** of a regulator's rail is what the regulator can give, or less if the rail that feeds it has less left: after the
  other parts on it, and the current the regulator uses itself. For a switching regulator, the two voltages and the efficiency
  count too. The page says which of the two sets the limit.
- **The battery life** uses the average. For a part that sleeps, enter its current asleep and how much of the time it is active.
- **Regulators:** a linear one takes as much current as it gives. A switching one takes what its efficiency and the two
  voltages need. Enter the current it uses itself too, because it matters for a device that sleeps most of the time.

- **A rail follows its part:** it changes when the datasheet values do, except for what you changed on the rail yourself. Each
  line of the parts list makes one rail, also with several pieces. A switching regulator without an efficiency counts as 85%.

To use a project as a power source in other projects, choose **Make it a power source** on its page and enter what it gives.
For a buck converter, that is its input range, output voltage, highest current and efficiency.

It is an estimate. Real batteries give less when they are cold, old or heavily loaded, so enter a usable capacity below 100%
to be safe. Efficiency also drops when a switching regulator has little to do.

![A power budget, with the battery life, the load on each rail and what each part draws](docs/screenshots/power-budget.png)

#### Power profiles

A **power profile** says how a part, or a project that you use in others, takes and gives power. Open it with **Power profile**
in the details of a part, or **Give it a power profile** on a project's page. Start from a template, such as an LED, a fixed or
adjustable regulator, a microcontroller, a battery or a USB-C socket, and change what differs.

- **Inputs:** one for each supply pin, such as VIN and VBAT, each with its voltage range and what one piece draws there: its
  current, its current asleep, and how much of the time it is active. A project chooses a rail for each input. **Connect
  what fits** on its power page chooses it wherever only one rail suits the voltage range.
- **Outputs:** the rails that it makes, each from one of its inputs, with its voltage, its highest current and, for a switching
  one, its efficiency. A part with an output makes that rail in every project you add it to. For a pin of a microcontroller or
  a load switch, choose **Passes its input on**: it gives the voltage of its input. With several outputs, all of them start
  off in a project. Tick the ones it uses on its power page.
- **Parameters:** what each project chooses for it, such as the output voltage of an adjustable regulator or the clock of a
  microcontroller. They show on the power page, under the part.
- **Companion parts:** what it needs around it, as on any part. A companion can have a fixed value or a **formula**, and a
  **condition**, such as a bulk capacitor only above 12 V. The **Companions** tab of a project works them out for that project
  and adds the missing ones in one go.

A field takes a value, such as `3.3 V` or `20 mA`, or a formula that starts with `=`, such as `=params.vout` or
`=0.002 + 0.0003 * params.clock_mhz`. Formulas count in volts, amperes, ohms and farads. **Try it** shows what the profile gives
for the voltages and parameters you enter, before you save it. Parts without a profile keep working as before: the app makes one
from their datasheet values.

##### Scripts

For what a formula cannot say, a profile can have a short script. It is written in a small part of Python: numbers, text,
lists, `if`, `for`, functions such as `min`, `max`, `round`, `sqrt` and `nearest(value, 'E24')`, and these names:

- `params`, `inputs.VIN.voltage`, `inputs.VIN.connected`, `outputs.VOUT.current`, `values` (the datasheet values) and `pieces`.
- `draw('VIN', current, sleep, active)` and `provide('VOUT', voltage, max_current, efficiency)` to set what the fields would.
- `companion('Resistors', value, purpose)` to add a companion part, and `warn('…')` to show a warning on the power page.

What a script sets with plain names, such as `efficiency = 90`, can be used in the formulas of the fields and of the companions.

Dos:

- Keep a script short, and use it for what depends on the project, such as an efficiency that drops at light loads.
- Check for `None` before you use a voltage, because an input without a rail has none.

Don'ts:

- Do not expect a script to read files, use the network or import modules. It runs in the app's own interpreter, which only
  knows the names above, and it stops after a set number of steps.
- Do not rely on a script for safety. Check the datasheet where it matters.

### Calculators

**Calculators** in the menu finds the best values you have in stock for a circuit, and shows how close they get. The
**Calculators** tab of a project lists its parts that need one, and opens it with what the project knows, such as the voltage of
the rail an LED is on:

- **Voltage divider:** the two resistors for an output voltage.
- **LED resistor:** the resistor for one LED or several in a row. It never suggests one that gives over 2% more current than
  you entered.
- **RC filter:** the resistor and capacitor for a cutoff frequency.
- **Regulator feedback:** the two resistors that set the output voltage. It works for regulators with a feedback pin and for
  those like the LM317.

Type values in any common way, such as `3.3`, `3V3`, `4k7` or `20m`. Click another choice to see it in the circuit, with the
parts to use and their location. **Allow two resistors in place of one** also tries two in series or parallel, which gets
closer when you have few values.

Resistors whose power rating is too low are left out. If a rating is not filled in, the app says what the resistor must take.
The range **with the tolerances** is the worst case for the parts shown. If a standard value you do not have would be closer,
the app names it and links to the supplier search.

The results are for ideal parts. A load on a divider lowers its voltage, the forward voltage of LEDs varies, and ceramic
capacitors lose capacitance with voltage. So check the datasheets where it matters.

![The voltage divider calculator, with the circuit, the parts to use and other choices](docs/screenshots/calculators.png)

#### Start from a part you own

Choose **Your LED**, **Your regulator** or **Your crystal** to fill in the calculator from that part. This uses its **Datasheet
values**, a section in the details of LEDs and of parts of the type Others. Fill them in by hand, or let an
[AI agent](#ai-agents) read the datasheet. What an agent filled in shows its name and the place in the datasheet until you
choose **They are right**.

The **Crystal** calculator finds two equal capacitors for the load capacitance of a crystal. **Add to a project** puts the
part and the calculated ones on the parts list of a project.

#### Companion parts

Under **Companion parts** in the details of a regulator, microcontroller or any other part of the type Others, list what it
needs around it: a value or a range, the lowest rating, how many, and what for. **Calculators > Companion parts** then chooses
them from your stock for the number of pieces you enter. Each piece in stock is only counted once, and a part whose rating is
not filled in is marked. The app does not compare notes such as X7R, so check those yourself.

![The parts that a microcontroller needs around it, with what is in stock](docs/screenshots/companions.png)

### Compare parts

Tick two to four parts in the list and choose **Compare** to see them side by side. You can also start from a part's **⋯**
menu, or from its substitutes, and add or leave out parts on the page. What is the same for all of them is gray, and **Only
differences** hides it.

The 3D models and footprints are at the same scale, so you see which part is larger. Drag one model to turn them all. The
size under them is measured from the 3D model, with its pins, so check it against the datasheet. The prices are what the
number of pieces you enter costs at the suppliers you connected. **Cheapest** marks the part that costs the least at a
supplier with enough of it in stock.

![Three chips side by side, with their 3D models at the same scale](docs/screenshots/compare.png)

### Refill

Tick **Refill** next to the parts you want more of, or add everything that runs low, then open **Refill list** to set
quantities and see prices. With both suppliers connected, you see both prices and choose where to buy each part. The app
starts with the cheapest supplier that has enough in stock. A supplier that has none of a part is not offered for it. The
part stays on your list.

- **Create list** saves a list under myLists in your DigiKey account. Lists need the **MyLists** API in your
  DigiKey app and one sign-in, both explained in **Settings**.
- **Create cart** makes a new cart with your key for carts and orders.

Neither places an order. The parts are marked as on order until you import the order, and adding everything that runs low
leaves them out meanwhile. If you do not order them after all, choose **Remove mark** in the part's details.

![The refill list, with the prices of DigiKey and Mouser](docs/screenshots/refill.png)

### AI agents

An AI agent can use the inventory through the [Model Context Protocol](https://modelcontextprotocol.io/) (MCP). Ask it, for
example, what you can build with the parts you own, to choose parts for a circuit, or to turn a parts list into a project.

1. Open **Settings > Agents**, enter a name and choose **Add agent**. The app shows a key, only this once.
2. For Claude Code, run the command shown there in a terminal. It looks like this:

   ```sh
   claude mcp add --scope user --transport http inventory http://127.0.0.1:8764/mcp --header "Authorization: Bearer inventory_…"
   ```

   Other agents need the same address and header. They must support MCP over HTTP with a header of your own.
3. Keep the app running while the agent works.

| An agent can | |
|---|---|
| Read parts, stock, orders, datasheets, projects and the refill list, and use the calculators | Always |
| Change projects, their power budgets and the refill list | Always |
| Fill in the datasheet values, companion parts and power profile of a part | Always, but never over what you typed or checked |
| Try a power profile, choose the parameters of a part in a project, and add companion parts to a project that others use | Always |
| Connect the power of a project, choose the pins it uses, and mark companion parts that it has already or does without | Always |
| Change the stock, also by building a project | Only with **May change the stock** |
| See your password or supplier keys, order, create a DigiKey list or Mouser cart, delete a project, or add or delete parts, or change anything else about them | Never |

To fill in values, ask for example: "Read the datasheets of my LEDs and regulators, and fill in their datasheet values and
companion parts." It can read a datasheet that the app has as a PDF. Check what it filled in before you rely on it.

What it does to the stock is in the part's **Stock history** with its name, or in the builds of the project, and you can undo
it there. Notes of a project are only added to, never replaced. Other changes to projects and the refill list have no undo.

The agent must run on this computer, or on another one in your network if you [open the app to it](#other-devices). Services on
the internet, such as Claude on the web or on your phone, cannot reach the app. What an agent reads is sent to the company
that runs its AI model. A key does not end when you change the password, so remove an agent you no longer use.

![The agents in the settings, with what they may do](docs/screenshots/agents.png)

### Find button

If you have a device that can show where a part is, such as lights on your drawers, enter its address under
**Settings > Find**. Parts and storage locations then get a **Find** button. It sends a POST request with JSON to that
address, such as `{"part": "SS14", "description": "…", "location": "Drawer A12", "quantity": 96}`. From the page of storage
locations, it has only the `location`. The address can be a device on your network or a home automation system.

### KiCad

Open the details of a part, and choose **Fetch from PartReel and EasyEDA** under **Files and history** to look for its symbol, footprint and 3D model. Only files for
exactly its part number are added: the custom field `Manufacturer Part Number` if it has one, or else its ID. With a custom
field `LCSC Part Number`, such as `C8734`, EasyEDA is asked for that part. To fetch files for many parts, tick them in the
list and choose **Fetch KiCad files**. **Settings > Data > Fetch missing KiCad files** looks for every part that has no
footprint yet. When you import an order or add a part from a supplier, **Fetch KiCad files afterwards** does it for the new
parts. Untick it if you do not want that. This goes on in the background, one part after the other.

- [PartReel](https://partreel.com/) is an open registry that includes the libraries of CERN, Antmicro and others. Each of
  these is a source of its own, and the details show its license.
- [EasyEDA](https://easyeda.com/) has most parts that LCSC sells. The app converts its drawings to KiCad.
  [JLCSearch](https://jlcsearch.tscircuit.com/) tells it which LCSC number a part has. EasyEDA offers no official way to
  fetch its files, so this can stop working. Its [terms](https://easyeda.com/legal) allow personal, noncommercial use, so do
  not pass the files on.

You can also add files yourself. Drop in its symbol, footprint and STEP file, or a zip from Ultra Librarian, SnapMagic or Component
Search Engine. Under **Get KiCad files from**, choose DigiKey, Mouser or Component Search Engine to open the part there
in your browser, where you can look for such a zip. The app then offers to add it from your Downloads folder.

A part can have files from several sources, whose style and quality differ. Choose under **Use the files from** which one the
part uses. The symbol, footprint and 3D model always come from the same source. Your own files are sorted by the website of
their zip if the app recognizes it. Otherwise they are under **My files**, or the name you enter.

![Fetched KiCad files in a part's details, with the list of sources](docs/screenshots/kicad-files.png)

The details then show the symbol, footprint and 3D model. Enlarge a preview to zoom in or to move it; drag a 3D model to
turn it. This needs neither KiCad nor internet access. Previews are simplified and files can be wrong, so check them in
KiCad and against the datasheet before you order a board. 3D models over 30 MB are kept, but have no preview.

The 3D model stands on a piece of board with the footprint's pads. If it is in the wrong place, choose **Adjust position**
under it. Position, rotation and scale mean the same as in KiCad, and the downloaded library uses them. Your files stay as
they are. A new footprint or 3D model starts over with the supplier's placement.

![The enlarged 3D model of a chip on its footprint](docs/screenshots/3d-viewer.png)

Tick **Library** next to the parts you want, then open **KiCad library** and give the library a name. The
result needs KiCad 9 or newer.

![The parts selected for a KiCad library](docs/screenshots/kicad-library.png)

## Privacy

The app runs on your own computer, and your inventory is stored there. Other devices on your network can only open it if
you allow that, and need your password unless you turned it off. It has no tracking and does not check for updates. Opening it contacts no website.
Its only cookie keeps you signed in.

It contacts DigiKey or Mouser only when you use a feature that needs them: connecting in Settings, looking up a part,
importing an order, searching from a stock matrix, opening the refill list, comparing parts, creating a DigiKey list or a
Mouser cart, or getting KiCad files or a missing datasheet link. It sends your key and only what that feature needs, such as part
numbers, an order number, or the quantities for a list or cart. A Mouser cart also gets your own part numbers as
references. With both suppliers connected, the refill list and the page that compares parts ask both for prices. Everything else goes only to the one you
choose. A supplier that is turned off or has no key is never contacted, but some buttons open the website of one that is
turned on in your browser. Component Search Engine is only ever opened in your browser, with the part number to look for.

With LCSC turned on, looking up a part or importing an order there sends the part numbers to JLCSearch, and the LCSC numbers
to EasyEDA. LCSC itself is only ever opened in your browser.

When you choose to fetch KiCad files, the app contacts PartReel, JLCSearch and EasyEDA. It sends them no more than the part
number or the numbers they gave for it. After an import this happens in the background, unless you untick the box.

The address you enter for the Find button is contacted only when you press that button or try it in Settings.

Datasheets are downloaded from the address in their link, often the manufacturer's website. After an import this happens
in the background, unless you untick the box.

While a part is open after you choose a website under **Get KiCad files from**, the app looks for new KiCad zips in your
Downloads folder.

## Develop

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) 22.12 or newer.

```sh
uv sync
cd web && npm ci && npm run build && cd ..
uv run component-inventory --data-dir ./dev-data
```

To see changes to the interface at once, start the app with `--port 5000` and run `npm run dev` in `web/`.
`uv run python web/e2e/server.py 5000` starts it with made-up parts, suppliers and the password “made-up password”.

Run all of these before a change is done:

```sh
uv run python -m unittest discover -s tests
uv run ruff check . && uv run ruff format --check .
cd web
npm run lint
npm test
npm run build
npm run e2e
```

The last one uses every page in Microsoft Edge, with made-up data. Set `BROWSER_CHANNEL=chrome` to use Chrome instead.

Build the downloads for the system you are on, in `dist/`:

```sh
uv run --python 3.12.16 --managed-python --group build python packaging/build.py
```

This builds the interface too. Use the newest Python 3.12 here and in `release.yml`, because the downloads include its OpenSSL. If uv does not know that
version, update uv. The license texts of the libraries that come with Python are in `packaging/licenses/`.

The app has two parts:

- `src/component_inventory` is the program, in Python with Flask and SQLite. `api/` answers the interface with JSON, the
  other modules do the work, and `auth.py` guards every request. `database.py` upgrades the database at the start.
- `web/` is the interface, in TypeScript with React, Tailwind CSS and [shadcn/ui](https://ui.shadcn.com). `src/pages/`
  holds the pages. It is built into `src/component_inventory/static`, which is not in Git.

[AGENT.md](AGENT.md) has the rules for tests, the changelog and version numbers. Coding agents must follow them, and they
are a good guide for people too.

Build and check the Docker image, on a computer with Docker and with port 8765 free:

```sh
docker build -t ghcr.io/yuki-cpp/electronic_components_inventory .
python3 packaging/docker/check.py
```

Each push to `main` is tested too. If it passes, GitHub Actions offers it as the Docker image `unstable`.

### Release

Only the maintainer creates and publishes releases. GitHub Actions adds the downloads and offers the Docker image.

1. Set the version as described in [AGENT.md](AGENT.md), and get that change onto `main`.
2. On GitHub, draft a release with a new tag such as `v1.0.0` on `main`, and write its notes. Nothing runs while it is a
   draft.
3. Publish it. GitHub Actions checks that the tag matches the version, tests the app, builds both downloads and adds them
   to that release. It also offers the Docker image of that version. This takes a few minutes, and the release has no
   downloads until it is done.
4. Only after the very first release: GitHub keeps a new image private. Open it under **Packages** in your profile, then
   **Package settings > Change visibility**, and make it public.

If the run fails, the release stays published without all of its downloads. The **Actions** tab shows why:

- **A passing problem**, such as a network error: choose **Re-run all jobs**. Files from the first attempt are replaced.
- **A wrong tag or a problem in the code:** delete the release and its tag, fix the problem on `main`, and release again.

Keep GitHub's "release immutability" setting off, because it blocks adding files to a published release.

## License

[MIT](LICENSE). The downloads include other open-source libraries and the Geist font. Their licenses are in
`THIRD-PARTY-LICENSES.txt`.

The 3D previews use [occt-import-js](https://github.com/kovacsv/occt-import-js) with
[Open CASCADE Technology](https://dev.opencascade.org), under the LGPL 2.1. It is an unchanged file of its own in the
interface. To use another version, replace it in `web/package.json` and build the app again.

This project is not affiliated with DigiKey, Mouser, KiCad, Ultra Librarian, SnapMagic, SamacSys, Component Search
Engine, PartReel, EasyEDA, LCSC or JLCSearch.
