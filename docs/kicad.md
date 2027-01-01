# KiCad

## Fetch the files of a part

Open the details of a part, and choose **Fetch from PartReel and EasyEDA** under **Files and history** to look for its symbol, footprint and 3D model. Only files for
exactly its part number are added: the custom field `Manufacturer Part Number` if it has one, or else its ID. With a custom
field `LCSC Part Number`, such as `C8734`, EasyEDA is asked for that part. To fetch files for many parts, tick them in the
list and choose **Fetch KiCad files**. **Settings > Suppliers > Fetch missing KiCad files** looks for every part that has no
footprint yet. When you import an order or add a part from a supplier, **Fetch KiCad files afterwards** does it for the new
parts. Untick it if you do not want that. This goes on in the background, one part after the other.

- [PartReel](https://partreel.com/) is an open registry that includes the libraries of CERN, Antmicro and others. Each of
  these is a source of its own, and the details show its license.
- [EasyEDA](https://easyeda.com/) has most parts that LCSC sells. The app converts its drawings to KiCad.
  [JLCSearch](https://jlcsearch.tscircuit.com/) tells it which LCSC number a part has. EasyEDA offers no official way to
  fetch its files, so this can stop working. Its [terms](https://easyeda.com/legal) allow personal, noncommercial use, so do
  not pass the files on.

## Your own files

You can also add files yourself. Drop in its symbol, footprint and STEP file, or a zip from Ultra Librarian, SnapMagic or Component
Search Engine. Under **Get KiCad files from**, choose DigiKey, Mouser or Component Search Engine to open the part there
in your browser, where you can look for such a zip. The app then offers to add it from your Downloads folder.

A part can have files from several sources, whose style and quality differ. Choose under **Use the files from** which one the
part uses. The symbol, footprint and 3D model always come from the same source. Your own files are sorted by the website of
their zip if the app recognizes it. Otherwise they are under **My files**, or the name you enter.

![Fetched KiCad files in a part's details, with the list of sources](screenshots/kicad-files.png)

## Previews

The details then show the symbol, footprint and 3D model. Enlarge a preview to zoom in or to move it; drag a 3D model to
turn it. This needs neither KiCad nor internet access. Previews are simplified and files can be wrong, so check them in
KiCad and against the datasheet before you order a board. 3D models over 30 MB are kept, but have no preview.

The 3D model stands on a piece of board with the footprint's pads. If it is in the wrong place, choose **Adjust position**
under it. Position, rotation and scale mean the same as in KiCad, and the downloaded library uses them. Your files stay as
they are. A new footprint or 3D model starts over with the supplier's placement.

![The enlarged 3D model of a chip on its footprint](screenshots/3d-viewer.png)

## Edit the pins of a symbol

![The pins of a microcontroller's symbol, with the functions of one being changed](screenshots/symbol-pins.png)

Many symbols only name their pins, and do not say that a pin can also be `I2C1_SCL` or `TIM4_CH1`. Choose **Edit pins** under the
symbol, or under **Files and history**, to add that. The [pin planner](projects.md#plan-the-pins) then offers these functions in
every project, and marks one that is on a pin that does not have it.

- Click a pin on the drawing or in the list, and type what it can be. Separate several functions with commas.
- You can also correct its **name** and its **electrical type**. Nothing else of the drawing changes.
- An [AI agent](agents.md) can read the datasheet and fill in all pins at once, with `set_symbol_pins`. It does not replace what
  you typed or checked, and its name stays on the page until you choose **They are right**.

A [pin table](#the-pin-table-of-a-part) can also do this in one go: **Put it into the symbol** adds its functions to the pins of
the symbol.

The file itself stays as it was, so **Undo changes** brings back what it has. Your changes belong to the source in use, and stay
when its files are fetched again or replaced, for every pin that still has the same number and name in the new symbol. They are
in the KiCad library that you download, where KiCad shows the functions as alternate pin functions.

## The pin table of a part

![The pin table of a microcontroller, with the name, type, functions and I/O structure of each pin](screenshots/pin-table.png)

**Pin table**, under **Specifications** in the details of a part of the type Others, lists every pin of its package as the
datasheet has it, whether or not the part has a KiCad symbol:

- the **pin** number in this package, and its **name**, such as `PB7/PC14-OSCX_IN` for a pin that several pads share
- its electrical **type**, as KiCad calls it, such as **Power input**
- **what else it can be**, such as `USART1_TX, TIM2_CH3`, separated by commas
- its **I/O structure**, such as `FT` for a 5 V tolerant pin, and a **note**, such as "Must not source current"

The [pin planner](projects.md#plan-the-pins) uses the table when a part has no symbol, and adds its functions to those of the
symbol when it has one. **Put it into the symbol** adds the functions of the table to the pins of the symbol with the same
number, as [Edit pins](#edit-the-pins-of-a-symbol) would, and gives them the type of the table where the symbol only says
**Unspecified** or **Passive**. What the symbol has and what you changed in it stay. The table goes with the part into a
[file of parts](adding-parts.md#parts-from-a-file).

An [AI agent](agents.md) can fill in the table from the datasheet with `set_pin_table`. It does not replace pins that you typed or
checked, and its name and the place in the datasheet stay under each pin until you choose **Mark as checked**.

## The KiCad library

Tick **Library** next to the parts you want, or **In the KiCad library** in their details, then open **KiCad library** in the
menu and give the library a name. It downloads as a zip with one symbol library and one footprint library, with the 3D models
inside, ready to add to KiCad's symbol and footprint tables. The result needs KiCad 9 or newer.

![The parts selected for a KiCad library](screenshots/kicad-library.png)
