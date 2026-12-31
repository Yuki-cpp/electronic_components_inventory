# Component Inventory

> [!WARNING]
> This app is 100% vibe-coded: all of its code was written by an AI. Do not expect quality, stability or safety. Use it
> at your own risk. It comes with no warranty or guarantee of any kind, as the [MIT license](LICENSE) says.

Keep track of your resistors, capacitors, chips and other electronic parts, and plan the projects you build with them. The
app runs on your own computer and opens in your browser, behind a password unless you turn that off. It works on Windows and
Linux, on a server with Docker, and on your phone while it runs on your computer.

![The parts list, with a part open in the panel beside it](docs/screenshots/parts.png)

## What it does

**Your stock**

- **[Parts list](docs/parts.md#the-parts-list)** with a search that understands values such as 100nF or 4k7, a category tree,
  filters by specifications, storage locations, datasheets and custom fields
- **[Stock history](docs/parts.md#stock-and-its-history)** with notes and undo, a minimum stock for each part, and
  [substitutes](docs/parts.md#minimum-stock) in stock when one runs low
- **[Tags, favorites and reviews](docs/parts.md#tags-favorites-and-reviews)**, and **[photos and files](docs/parts.md#photos-and-files)**
  of each part
- **[Storage locations](docs/parts.md#storage-locations)**, **[labels with a code](docs/labels.md)** to print and scan, and a
  [Find button](docs/settings.md#find-button) for drawers that light up
- **[Stock matrices](docs/parts.md#the-stock-matrix)** that show what you have by value and size, voltage, current or power
- **[Comparison](docs/parts.md#compare-parts)** of up to four parts side by side, with specifications, prices, and 3D models at the
  same scale
- **[Statistics](docs/parts.md#statistics)** of the whole inventory, and what its parts still lack

**Adding parts**

- **[DigiKey, Mouser and LCSC import](docs/adding-parts.md#import-an-order)** from an order number, a photo of the label on a bag,
  DigiKey order PDFs or an LCSC order file, with part details and datasheets
- **[Parts in a file](docs/adding-parts.md#parts-from-a-file)** to take parts from one inventory to another, with a review of
  what differs before anything changes

**Planning projects**

- **[Projects](docs/projects.md)** with a parts list, notes, photos and files. See what is missing, and take the parts from your
  stock when you build. Use projects inside others, copy them, [compare two versions](docs/projects.md#compare-two-versions),
  and [plan several at once](docs/projects.md#plan-several-projects)
- **[Power budget](docs/power.md)** of a project: the load on each supply, the heat in its regulators, the battery life, and a
  [flow diagram of where the power goes](docs/power.md#where-the-power-goes)
- **[Connection check](docs/connections.md)** of a project: I²C address clashes, 3.3 V chips on 5 V signals and missing
  pull-up resistors, with what helps from your stock.
- **[Supply designer](docs/power.md#the-supply-designer)** that draws several ways to power a project, with your own regulators
  first, and compares their heat, battery life and cost
- **[Power profiles](docs/power.md#power-profiles)** of parts, with inputs, outputs, formulas and scripts, and the
  [companion parts](docs/calculators.md#companion-parts) each one needs around it
- **[Calculators](docs/calculators.md)** for voltage dividers, LED resistors, RC filters, regulator feedback and crystals, which
  choose from the values you own or [work out any value from the others](docs/calculators.md#the-other-way-round), and for the
  [width of traces and wires](docs/calculators.md#trace-and-wire-width) and the current they carry
- **[Refill](docs/refill.md)** from an empty matrix cell, a project or your parts list, with the prices of DigiKey and Mouser, and
  one DigiKey list or Mouser cart for many parts

**Working with other tools**

- **[KiCad files](docs/kicad.md)** for each part, fetched from PartReel and EasyEDA or added by you, merged into one symbol
  library and one footprint library with the 3D models inside, and previews of the symbol, footprint and 3D model
- **[AI agents](docs/agents.md)** such as Claude Code can look through your parts, and [set up whole projects](docs/agents.md#setting-up-a-project)
  with them, if you let them
- **[Seventeen looks](docs/settings.md#looks)**, from calm teal to a circuit board, a breadboard, a schematic sheet or a lab
  instrument, each light and dark

![The power of a project as a flow, from the car battery through two regulators to the parts](docs/screenshots/power-flow.png)

## Install

- **Windows:** download `component-inventory-…-windows-x64.zip` from the
  [releases page](https://github.com/Yuki-cpp/electronic_components_inventory/releases), unzip it and double-click
  `component-inventory.exe`.
- **Linux:** download `component-inventory-…-linux-x64.tar.gz`, unpack it and run `./install.sh`.
- **On a server:** run the Docker image with [compose.yaml](compose.yaml).
- **With Python:** `uv tool install .` in a copy of the source code.

[Install and start](docs/install.md) has the details of each, and [First steps](docs/first-steps.md) shows around the app.

## Documentation

The [documentation](docs/README.md) explains every page of the app, with screenshots:
[install](docs/install.md), [first steps](docs/first-steps.md), [parts](docs/parts.md), [adding parts](docs/adding-parts.md),
[labels](docs/labels.md), [projects](docs/projects.md), [power](docs/power.md), [calculators](docs/calculators.md),
[refill](docs/refill.md), [KiCad](docs/kicad.md), [AI agents](docs/agents.md), [settings](docs/settings.md),
[privacy](docs/privacy.md) and [development](docs/develop.md).

[CHANGELOG.md](CHANGELOG.md) lists what each version brings.

## Privacy

The app runs on your own computer, and your inventory is stored there. It has no tracking, does not check for updates, and
contacts DigiKey, Mouser, LCSC's services, PartReel or EasyEDA only when you use a feature that needs them.
[Privacy](docs/privacy.md) says what goes where.

## License

[MIT](LICENSE). The downloads include other open-source libraries and the Geist font. Their licenses are in
`THIRD-PARTY-LICENSES.txt`.

The 3D previews use [occt-import-js](https://github.com/kovacsv/occt-import-js) with
[Open CASCADE Technology](https://dev.opencascade.org), under the LGPL 2.1. It is an unchanged file of its own in the
interface. To use another version, replace it in `web/package.json` and build the app again.

This project is not affiliated with DigiKey, Mouser, KiCad, Ultra Librarian, SnapMagic, SamacSys, Component Search
Engine, PartReel, EasyEDA, LCSC, JLCSearch or Avery.
