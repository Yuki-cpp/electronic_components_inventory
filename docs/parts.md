# Parts

## The parts list

![The parts list, with a part open in the panel beside it](screenshots/parts.png)

**All parts** in the menu lists every part with its value and main specifications, its stock and its storage location. On a
wide screen, it also shows the type, whether the part is on the refill list or in the KiCad library, which KiCad files it has
(**S** for the symbol, **F** for the footprint, **3D** for the 3D model), and its datasheet. Click a column's header to sort
by it, and again to sort the other way. A long list shows its first parts, and **Show more** at its end shows the next ones.
Tick **Refill** or **Library** in a row to put the part on the [refill list](refill.md) or in the
[KiCad library](kicad.md#the-kicad-library). On a small screen, those columns are hidden, and the panel of a part has the same
boxes.

### Search

The search box looks for every word you type, in the part number, the description, the location, the custom fields and the
tags. Values can be written in any common way: `100nF`, `0.1uF` and `100 nF` find the same capacitors, and `4k7`, `4.7k` and
`4700` the same resistors. If nothing is found because of a typing mistake, the app suggests another word. Press `/` on any page
to go to the search.

### Filters

- **Groups** opens the category tree. Choose a type, a category or a subcategory to see only its parts.
- **Filter by specs** filters by the values of one type, such as the resistance, the size and the power of resistors.
- **Any stock** or **Running low** shows all parts or only those [below their minimum](#minimum-stock).
- **Any files**, **KiCad missing** or **KiCad complete** shows the parts by their [KiCad files](kicad.md).
- **Any marks** filters by a [tag, a favorite or a review](#tags-favorites-and-reviews).

The filters in use are listed above the parts. Remove one with its cross, or all of them with **Clear all**. The address of the
page keeps the search and the filters, so a bookmark opens the same list.

### Do something with many parts

Tick parts on the left, or the box in the header for all parts shown. A bar then offers what you can do with all of them:

- change their storage location, category or minimum stock
- add or remove a tag, add them to your favorites, or mark that they need a review or were reviewed
- add them to a project, the refill list or the KiCad library
- fetch their KiCad files, which goes on in the background
- **Compare** two to four of them
- **Save to a file**, to add them to another inventory
- **Print labels** for them
- delete them, which you can undo at once, or later under **Settings > Data > Recently deleted parts**

**Spreadsheet** saves the parts shown, with their filters, as a CSV file. **Save to a file** beside it saves them in the
app's own format, which another inventory can [add](adding-parts.md#parts-from-a-file).

### The panel

Click a part to see it in a panel beside the list, or on top of it on a small screen. It shows the part's first photo, its
main values and symbol, and its stock, which you can change there, with **On the refill list**. **Datasheet** opens its
datasheet. A part without a datasheet link has **Get datasheet**, which asks DigiKey or Mouser for one. If the app
cannot download the PDF, save it from the website yourself, then choose **Upload datasheet** or drop the PDF on the
part. **Get footprint** looks for its [KiCad files](kicad.md) when it has none. **Details** opens the page with
everything about the part.

The left and right arrow keys go to the previous and next part, and Escape closes the panel. Beside the list, drag its left
edge to change the width, or double-click it for the usual width.

## A part's details

![The overview of a part, with its tags, its stock and its symbol](screenshots/part-details.png)

The page of a part has four tabs:

- **Overview:** the main values, the stock, and its symbol, footprint and 3D model.
- **Specifications:** all of them, with your custom fields and the [datasheet values](calculators.md#start-from-a-part-you-own). Below them, the
  page lists which planning features the part is ready for, and what the others still need from it.
- **Projects:** the projects that use it, its [power profile](power.md#power-profiles) and its
  [companion parts](calculators.md#companion-parts).
- **Files and history:** its datasheet, its KiCad files, its photos and other files, and the history of its stock.

![The specifications of a part](screenshots/part-specifications.png)

Under its name are its tags and whether it needs a review. The star beside its name makes it a favorite.

**Edit part** changes everything about it, also its ID. The **⋯** menu has **Copy this part**, to add one like it, **Compare
with others** and **Delete part**. A deleted part keeps its history, photos and files, and can be restored under **Settings >
Data > Recently deleted parts**, which keeps the last 20. With a [Find button](settings.md#find-button), the stock of a part
with a location has a **Find** button too.

The arrow keys go to the next part on the same tab, with the same filters, and Escape goes back to the list.

## Stock and its history

Change the stock with **−** and **+**, or enter a number of pieces and choose **Add** or **Remove**. A note is optional, such
as the project the parts are for.

**Stock history** under **Files and history** lists the last 50 changes, with your notes, and what an agent, an order, a
build or a file of parts did. **Undo** takes a change back by the same number of pieces, so later changes stay. Changes from
before the app had this list are not in it. [Statistics](#statistics) lists the latest changes of all parts.

## Minimum stock

A part's **Minimum stock** is optional. Below it, the part is marked with its stock and its minimum, such as **3 of 5**, and
shown under **Running low** in the menu and on the home page. The [refill list](refill.md) can add all of them in one go.

When a resistor, capacitor, inductor, LED or diode runs out or low, its details list **Substitutes in stock**: parts you own
with the same value and size, and with ratings and a tolerance that are at least as good. A ceramic capacitor can also be
replaced by one with a more stable dielectric, such as X5R by X7R. If a rating is not filled in for one of the two parts,
the list tells you to check it. Always compare the datasheets where other properties matter to your circuit.

## Tags, favorites and reviews

![The parts list with the tag "power", with a favorite and a part that needs a review](screenshots/tags.png)

- **Tags** group parts across categories, such as "audio", "robot arm" or "sot-23". Type one under the part's name and press
  Enter. Click a tag to see all parts with it, or its cross to remove it. A part has at most 20, each up to 40 characters, and the case of letters does not matter.
- **The star** marks your favorites, such as the parts you use in every design.
- **Mark that its details need a review** flags a part whose values you want to check again, such as after an import. Choose
  **Mark as checked** when you have.

The list shows them beside the part number. **Any marks** filters by a tag, by your favorites or by the parts to review, and the
search finds parts by their tags. Tick parts to tag or mark many at once. An [AI agent](agents.md) can add and remove tags and
ask for a review, but only you can star a part or say that it was reviewed.

## Photos and files

![The photos and files of a part](screenshots/part-files.png)

**Files and history** has a place for photos of a part or its bag, application notes, test results and any other file, up to
100 for each part. Choose **Attach** to add one or several. Large photos are made smaller before they are saved. The first photo
shows in the part's panel in the list. Click a photo to enlarge it. Pictures and PDFs open in the browser, anything else is
downloaded.

Photos and files go with a deleted part and come back with it, and travel in a [file of parts](adding-parts.md#parts-from-a-file)
when you include the files.

## Storage locations

![The storage locations, each with its parts](screenshots/locations.png)

**Storage locations** in the menu shows every drawer, box or shelf with the parts in it and their stock. **Find a location**
searches them. Click a part to open it. **Print labels** makes a [label](labels.md) for each one, and a
[Find button](settings.md#find-button) can light up a drawer.

## The stock matrix

![The stock matrix of resistors, by resistance and size](screenshots/matrix.png)

**Stock matrix** shows what you have of one type by its value and a second property, chosen under **Columns**: resistors by
size or power rating, capacitors by size or highest voltage, inductors by size or current rating, LEDs by color and size,
Schottky and rectifier diodes by voltage and their size or current rating, and Zener diodes by voltage and their size or
power rating. Each cell has the stock of that combination, darker for more. A red cell is a part you have but none of, an
orange one a part below its minimum. Click a cell to see its parts.

Click an empty cell to look for such a part at DigiKey or Mouser:

![The search at DigiKey from an empty cell of the matrix](screenshots/supplier-search.png)

It shows the parts the supplier has in stock, with their price for one, sorted by stock or price. **Add to refill list** puts
one on the [refill list](refill.md), and **Add to inventory** or **Add by hand** fills in a new part. The search at Mouser
looks for words, because Mouser's API has no filters. The app checks the descriptions it finds and tells you when one leaves
something out.

## Compare parts

![Three chips side by side, with their 3D models at the same scale](screenshots/compare.png)

Tick two to four parts in the list and choose **Compare** to see them side by side. You can also start from a part's **⋯**
menu, or from its substitutes, and add or leave out parts on the page. What is the same for all of them is gray, and **Only
differences** hides it.

The 3D models and footprints are at the same scale, so you see which part is larger. Drag one model to turn them all. The
size under them is measured from the 3D model, with its pins, so check it against the datasheet. The prices are what the
number of pieces you enter costs at the suppliers you connected. **Cheapest** marks the part that costs the least at a
supplier with enough of it in stock.

## Dropdown lists

![The dropdown list of categories, as a tree](screenshots/lists.png)

**Dropdown lists** at the bottom of the menu holds the values offered when you add, edit or import a part: categories, sizes,
storage locations, custom fields and LED colors. New values you type for a part appear here too.

- **Categories** form a tree. Write ` > ` between the levels, such as `Integrated Circuits > Microcontrollers`, or add a
  subcategory with **+** beside its parent. Removing a subcategory moves its parts up one level.
- The number beside a value is how many parts use it. **Only unused** shows those that no part uses.
- The cross beside a value removes it. A storage location, a custom field or a category that parts use is taken off those
  parts, after you confirm. A category takes its subcategories with it, and its parts move up one level. Sizes and LED colors
  can only be removed while no part uses them.

## Statistics

![The statistics of an inventory](screenshots/statistics.png)

**Statistics** in the menu shows figures about the whole inventory:

- how many parts and pieces you have, by type, in how many categories and locations, and how many run low
- what parts still lack, such as a storage location, a category, a datasheet, a footprint or a minimum stock, and how many
  need a review
- how many pieces came in and went out each month of the last year
- the parts used in most projects, the largest stocks and the fullest storage locations

Below them, **Latest changes of the stock** lists the changes of all parts, newest first. Filter it by why the stock changed,
such as orders, builds or agents, and undo a change there as in the part's own history.

