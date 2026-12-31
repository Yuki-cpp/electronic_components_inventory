# Projects

![A project, with its parts, what is missing to build it, and its notes](screenshots/project.png)

Projects have their own group in the menu, next to the inventory. It lists up to five projects that are not done yet, one click
away. The **Home** page shows them with what runs low. **All projects** lists every project with its first photo, its status and whether
the stock is enough to build it. **New project** starts one.

Each project has five tabs: **Parts**, **Power**, **Companions**, **3D tray** and **Calculators**.

![The projects, each with its status and whether the stock is enough](screenshots/projects.png)

## The parts of a project

A project lists the parts that **one unit** needs. **Add parts** opens your inventory: search it or choose a type, click each
part you want, and add them all together. Click a part again for one more, or press Enter to choose the first one of the list.
A part number that you do not own yet can be added too. When the new parts need others around them, the app then offers those
[companion parts](calculators.md#companion-parts). Tick what you want, and choose the part where several in your stock suit.

Each line has a note, such as the designators `U1` or `R1–R4`, and the number of pieces for one unit. The cross removes a
line.

**Paste a list** takes one part on each line, such as `4x 10k 0603`, or rows copied from a spreadsheet or CSV file. Check what
the app found before you add it. When you later add or import a part with a listed number, the project uses it from then on.

## Check the stock

Enter how many **units to build** to see what is short. If you own enough of a part with the same value and size, and with
ratings that are at least as good, the app offers it as a substitute. **Use it instead** puts the substitute on the line. **Add what is missing to the refill list** leaves out
what is on order already. Each project is checked on its own: parts are not set aside, so two projects can count the same ones.

## Build

**Build 1 unit…**, or as many as you entered, lists the parts by storage location. Tick them off as you collect them, and change a number if you used more or fewer.
**Take the parts from the stock** then changes the stock. A part that is short is taken as far as the stock goes. Undo a build
on the project's page, not in the history of a part.

![Collecting the parts of a build, drawer by drawer](screenshots/build.png)

## Projects inside projects

A project can also be a part of another one, such as a buck converter that you use in several designs. Choose it under **My
projects** where you add parts. Its own parts then count when you check the stock, refill and build.

It can also be the [power source](power.md#a-project-as-a-power-source) of the projects that use it.

## The project page

Besides its parts, a project's page has:

- its **status**: an idea, building or done. Those that are not done are listed in the menu and on the home page.
- **Edit** for its name, description, notes and links, such as to its repository or the shop of a part.
- **Photos and files**, such as a picture of the board, its schematic or its Gerber files. The first photo shows on the
  project's card. Large photos are made smaller before they are saved. Pictures and PDFs open in the browser, anything else is
  downloaded.
- what it can give to [other projects](power.md#a-project-as-a-power-source), its [power profile](power.md#power-profiles), and
  what it needs around it there.
- buttons to copy and delete it.

The **Power**, **Companions** and **Calculators** tabs are explained in [Power](power.md),
[Companion parts](calculators.md#companion-parts) and [Calculators](calculators.md#from-a-project).

## Try the parts on a board

![The parts of a project in 3D, some on a board and the others in the tray in front of it](screenshots/tray.png)

The **3D tray** tab shows the parts of one unit side by side at their true size, to judge whether they fit before you draw a
layout. Choose the size of the board, as a rectangle or round, or one of the usual sizes. Then drag parts from the tray onto
the board, or choose **Arrange on the board** to give every part that is still in the tray a place. **Does it fit?** counts
the parts that overlap or stick out over the edge, and tells how much of the board the parts cover. Leave room for traces:
the app does not plan any.

- Drag beside the parts to turn the picture, and scroll or pinch to zoom. **Top** and **Side** look straight at it.
- Click a part to turn it or to put it back. With the keyboard, the arrow keys move it, R turns it and Delete puts it back.
- Drag a part off the board to put it back in the tray.

The size of a part comes from the best that the app knows, and the list says which one it is:

1. the room of its footprint, and its own 3D model, if it has [KiCad files](kicad.md)
2. the size that you entered with the ruler button
3. the typical size of its package, such as 0603, SOT-23 or 48-LQFP, read from its size or description
4. otherwise a see-through block with a question mark, until you enter the size

The app saves the board and the places by itself. With hundreds of pieces, the tray shows the first 400.

## Copy a project

The copy button beside **Edit** makes a new project from this one, such as for the next version of a board. It gets the
parts, the power budget, the companions, the 3D tray, the notes, the links and the photos and files, and starts as an idea. The builds stay
with the old project. Its name ends in "(copy)", which you can change with **Edit**. An [agent](agents.md) can copy a project
too.

## Plan several projects

![Two projects planned together, with what they lack](screenshots/plan.png)

Each project on its own page counts the whole stock as its own. When you want to build several, **Plan several** on the page
of projects shows what they need together:

1. Tick the projects, and enter how many units of each.
2. The table lists every part that they need, for which project and how many, the stock and what is missing. They share the
   stock, as when you build all of them.
3. A part that each project alone has enough of, but not all of them together, is marked **Shared**, because the projects
   share it.

**Add what is missing to the refill list** puts what is short on the [refill list](refill.md), leaving out what is on order
already. **Price what is missing** looks up what those parts cost at DigiKey and Mouser, if you connected them, and **Price
everything** what all parts cost, as if you had none.

## Delete and restore

The bin button on a project's page deletes it, with its parts list and files. The parts themselves and their stock stay.
**Undo** in the message that follows brings it back at once, and the page of projects lists the last ten deleted projects, to
restore them later.
