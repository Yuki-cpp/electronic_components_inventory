# Labels

## Print labels

![Labels for four parts, with their codes](screenshots/labels.png)

The app prints labels with a square code for parts and for storage locations:

- **For parts:** tick them in the parts list and choose **Print labels** in the bar. Each label has the part number, its main
  values or description, and its storage location if you keep **With the storage location** ticked.
- **For storage locations:** choose **Print labels** on the page of storage locations. Each label has the name of the location
  and how many parts are in it.

Choose the size of the labels:

| Size | For |
|---|---|
| 38 × 21 mm, 65 on an A4 sheet | Sheets of small labels laid out like Avery L7651, such as for bags |
| 63.5 × 38.1 mm, 21 on an A4 sheet | Sheets of larger labels laid out like Avery L7160, such as for drawers and boxes |
| 62 × 29 mm, on a roll | Label printers with a roll, such as a Brother QL with labels of 62 × 29 mm |

Then choose **Print**. Only the labels are printed, each sheet on a page of its own, with the labels where those of the sheet
are. In the browser's print dialog, keep the scale at 100% and the margins at their default. Try one sheet on plain paper
first, and hold it against a sheet of labels to the light. Some printers cannot print close to the edge of the paper, which can
cut the outer edge of the outer labels.

## Scan a label

**Scan a label** in the parts list reads a photo of a label and opens what it is for:

- a label of a part opens the part
- a label of a storage location shows the parts in it
- the label on a DigiKey, Mouser or LCSC bag finds the part with that number in your inventory

On a phone, the button opens the camera. Fill most of the photo with the label, and keep it sharp. The photo is read on your
device, and not sent anywhere or saved.

To import the parts of a bag you do not have yet, use [Scan an order](adding-parts.md#scan-an-order) instead.

The codes hold `INVENTORY:PART:` or `INVENTORY:PLACE:` and the ID of the part or the name of the location, so any QR code
reader shows what a label is for, also without the app.
