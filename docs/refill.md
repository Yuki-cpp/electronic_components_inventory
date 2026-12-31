# Refill

Tick **Refill** next to the parts you want more of, or add everything that runs low, then open **Refill list** to set
quantities and see prices. With both suppliers connected, you see both prices and choose where to buy each part. The app
starts with the cheapest supplier that has enough in stock. A supplier that has none of a part is not offered for it. The
part stays on your list.

- **Create list** saves a list under myLists in your DigiKey account. Lists need the **MyLists** API in your
  DigiKey app and one sign-in, both explained in **Settings**.
- **Create cart** makes a new cart with your key for carts and orders.

Both are set up in Settings, on the computer that runs the app. Neither places an order. The parts are marked as on order until you import the order, and adding everything that runs low
leaves them out meanwhile. If you do not order them after all, choose **Remove mark** in the part's details.

![The refill list, with the prices of DigiKey and Mouser](screenshots/refill.png)

## Where parts come from

- **Refill** in the parts list, or **Add to refill list** in the bar of ticked parts.
- **Add** at the top of the refill list: all parts below their minimum stock, or those without a minimum that have that many or
  fewer.
- **Add what is missing to the refill list** on a project's page, for the units you entered, or on the page that
  [plans several projects](projects.md#plan-several-projects).
- **Add to refill list** in the [search from the stock matrix](parts.md#the-stock-matrix), for a part you do not have yet.
- An [AI agent](agents.md) can add and remove parts.

The quantity starts at what is missing, or a suggestion, and you can change it. **Each part where it is cheapest**,
**Everything at DigiKey** and **Everything at Mouser** choose the supplier of every part at once. The totals below compare what
you chose with buying everything at one supplier. Prices are before shipping and tax. DigiKey's are for the country you choose
under **Settings > Suppliers > DigiKey**, Mouser's for the country of your account.
