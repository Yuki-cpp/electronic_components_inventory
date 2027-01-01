# Adding parts

## Add one part

![The form for a new part](screenshots/new-part.png)

**Add one part** in the menu, or **Add a part** on several pages, opens a form for one part.

- **Fill in from DigiKey, Mouser or LCSC:** enter its part number at the supplier, or the manufacturer's, and choose the
  supplier. The app fills in the form with what the supplier knows, such as the description, the specifications, the category
  and the datasheet link. Check it before you save.
- **Part:** the component type decides which specifications the form asks for. The **Part ID** is the manufacturer part
  number, and must be unique in the inventory. Leave the **Description** empty to have it made from the specifications.
- **Quantity to add**, **Minimum stock**, **Category**, **Storage location** and **Datasheet link**. The lists suggest what you
  used before, and you can type a new value.
- **Specifications** of the type, such as the resistance, tolerance, power and size of a resistor. Values take any common form,
  such as `4k7` or `100n`.
- **Custom fields:** anything else you want to remember about the part, such as `LCSC Part Number` or `Supplier`. The
  [KiCad](kicad.md) fetch uses `Manufacturer Part Number` and `LCSC Part Number` when a part has them.

**Add to inventory** saves it and opens it, **Save and add another** saves it and empties the form. To add a part like one you
have, open the **⋯** menu in its details and choose **Copy this part**.

If a part with this ID exists already, the app says so. Change its stock in its details instead.

## Import an order

![The ways to import an order](screenshots/import.png)

**Import an order** takes the parts of an order from DigiKey, Mouser or LCSC in one go:

- **From the order number**, in your order history at DigiKey or Mouser. The order must belong to your account: for DigiKey,
  the one you signed in to under **Settings > Suppliers > DigiKey account**, and for Mouser, the one whose key you entered.
  For DigiKey, both the number of the order and that of one of its sales orders work.
- **From the label on a bag:** see [Scan an order](#scan-an-order).
- **From DigiKey order PDFs**, saved from DigiKey's website. You can choose several, each up to 5 MB and 100 lines.
- **From an LCSC order file**, exported from the order on LCSC's website.

You check the lines before anything is saved. A part you have already is restocked, and a new one is added with what the
supplier knows about it. Choose which lines to add or restock, and correct the details of a new part, such as its type,
category, storage location and specifications. **Fetch KiCad files afterwards** looks for the symbol, footprint and 3D model
of the new parts, and the datasheets are downloaded too, both in the background. Untick it if you do not want that.

Each supplier works a little differently, as the next sections say. Their keys go under
[Settings > Suppliers](settings.md#suppliers).

## DigiKey

Order numbers, part details and datasheet links come from DigiKey's official API, which needs your own free key.
**Settings > Suppliers** explains how to get one. The key is stored unencrypted in your data folder, so do not share that folder.
Without a key, you can still import order PDFs.

Orders belong to your DigiKey account, so the app reads them with the sign-in under **Settings > Suppliers > DigiKey
account**, the same one that creates DigiKey lists. Without the sign-in, DigiKey may not show the app your orders: sign in, or
import the order's PDF. Enter the order number from your order history, or the number of one of its sales orders. The app
looks for the order number among your orders of the last three years, up to 100 a year, and takes all of its sales orders.
If DigiKey refuses, add the **Order Status** API to your app on developer.digikey.com, and sign out and in again.

## Mouser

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

## LCSC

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

## Scan an order

Open the app [on your phone](settings.md#other-devices), choose **Import an order > Scan a label** and take a photo of the square barcode
on a DigiKey, Mouser or LCSC bag. Several bags can be in one photo. Then choose:

- **Get whole order** asks the supplier for the order that the bag belongs to, so one bag is enough. It needs the same keys as
  importing by order number. For Mouser it does not work if you gave the order a purchase order number of your own, because
  the label then has that one instead. It does not work for LCSC.
- **Import only these bags** uses the part numbers and quantities on the labels, so scan each bag. It works without any key.
  With one, or for LCSC, the app looks up the details of the parts.

You check the lines before anything is saved. The photo is read on your phone and not sent anywhere.

## Imported orders

The app remembers the orders you import, whether from their number, a PDF or a label. If you import one again, it tells you and
skips the lines you already have, so that nothing is counted twice. You can still choose to add them. If you scanned some bags
first, the whole order adds only what is left. **Import an order** lists the orders you imported, with their parts.

- If you undo the change in a part's stock history or delete the part, its line counts as not imported.
- Orders from before the app had this list are not in it. An order PDF or label without an order number is not recognized.

## Parts from a file

A file of parts takes parts from one inventory to another, unlike a [backup](settings.md#backup-and-restore), which replaces
the whole inventory. Use it to share parts with a friend, to merge two inventories, or to keep a list of parts for a kit.

### Save parts to a file

![The dialog that saves parts to a file](screenshots/export.png)

Choose **Save to a file** in the parts list for the parts it shows, in the bar of the parts you ticked, or under **Settings >
Data > Parts in a file** for all of them. The file is a `.json` file with every detail of each part: its specifications, custom
fields, datasheet values, companion parts, pin table, power profile and tags. Two boxes add more:

- **With their datasheets and KiCad files:** also the saved datasheet PDFs, the symbols, footprints and 3D models with their
  placement, and the photos and files of each part. The file can get large.
- **With their stock history:** the other inventory shows it, but cannot undo those changes.

### Add parts from a file

![The parts of a file, with one that differs from the inventory](screenshots/parts-from-file.png)

**Parts from a file** in the menu reads such a file and shows first what it holds, before anything changes:

- **New** parts are added. You can skip any of them.
- Parts that are **the same** as yours are kept.
- Parts that are **different** from yours show each field that differs, with your value and the file's. Choose for each one:
  - **Keep mine:** your part stays as it is. Only what yours lacks is added, such as a missing datasheet or values.
  - **Take the file's:** your part gets the values of the file. With files in it, its KiCad files and datasheet replace yours.
  - **Take only the file's datasheet data:** its datasheet values, companion parts, pin table and power profile become those of
    the file. Everything else stays yours: the description, location, custom fields, tags, files and the stock.
  - **Add it under a new ID**, such as `RC0603FR-0710KL (2)`, to keep both.
  - **Skip it.**

  With several different parts, **For all different parts** chooses the same for all of them at once.
- For a part you have already, choose what happens to the stock: **Add them together**, **Keep mine** or **Take the file's**.

The filter above the list shows all parts, or only the new, the same or the different ones. **Add the parts** is ready once
every different part has a choice. The app saves a backup just before, under **Settings > Data > Automatic backups**. The stock
that a file adds is in each part's history, with the name of the file, and can be undone there.

A file from a newer version of the app is refused until you update. Companion parts that name a part the inventory does not
have keep their value, but no longer point to a part.
