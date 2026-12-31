# Connections

![The connections of a project: an I²C bus with a level shifter, and what the app found](screenshots/connections.png)

The **Connections** tab of a project checks whether its chips can talk to each other, before you draw the schematic.

## Add a connection

**Add a connection** asks for its kind, a name if you want one, and the chips on it. For I²C, the app ticks the chips that it
knows speak it, and the microcontroller. If a project has several of a part, each piece is on the connection by itself, since
two of the same sensor need two addresses. **Add a chip…** adds more later.

The page draws the wires with the chips on them. The color stands for the voltage, which is written beside it too. Click a chip to
change how it is connected:

- **Role:** the controller, such as the microcontroller, or a device. On a UART or other signals, whether it sends, listens or
  both.
- **I²C address:** the one you will set with its address pins. Empty means the usual one.
- **Voltage of its signals:** empty means that of the rail its supply is on, from the [power budget](power.md). A chip with
  several supplies uses the one for its signals, such as VDDIO, and you can choose another.
- **Behind:** the level shifter or multiplexer between it and the others.

## What it checks

- **Addresses:** no two chips on an I²C bus may have the same one. The app looks for other addresses that the chips can have and
  that solve every clash with as few changes as possible. If there are none, it suggests an I²C multiplexer.
- **Too much voltage:** a chip gets more on its pins than it can take. That is its supply + 0.3 V, unless its datasheet values
  say more, as for a chip with pins that take 5 V.
- **Too little voltage:** a chip may not read a signal as high. Most need 70% of their supply, so 3.3 V is not enough for sure for a
  chip that runs from 5 V, unless its datasheet values say that less is enough.
- **Pull-up resistors:** both wires of an I²C bus need one, on each side of a level shifter and on each channel of a multiplexer.
  Those on sensor boards count, and too many of them together are too strong. The suggested range follows the
  [I²C formulas](https://www.ti.com/lit/pdf/slva689), with a guess of 10 pF for each chip and 30 pF for the traces. Long cables add more,
  and need smaller resistors.

Red is what cannot work, yellow what may not, and gray what is not filled in yet. It is a check of the plan, not of the circuit:
it does not know which pins you use, or whether a pin is an input or an output.

## Put it right

Suggestions name parts of your stock first, with how many you have and where. **Add to the project** adds the part to the parts
list and to the connection at once. If the project has a suitable part already, choose that one. If your stock has none, the app adds one
to buy. When you take a level shifter out of the project again, the problem comes back.

For I²C, the app leaves out level shifters that do not work with it, such as the TXB0104. A new level shifter or multiplexer needs
power too, so choose its rails on the **Power** tab.

## What the app knows about a chip

Under **Datasheet values** on the page of a part, a chip can have:

| Value | When to fill it in |
|---|---|
| I²C addresses | All that it can have, such as `0x68, 0x69` or `0x20-0x27`, with the usual one first |
| Voltage of its signals | Only if it is not that of its supply, such as 3.3 V for a board that runs from 5 V |
| Highest voltage on its signal pins | Only if it takes more than its supply + 0.3 V |
| Lowest voltage it reads as high | Only if the datasheet gives a fixed voltage, such as 2 V |
| I²C pull-up resistors on it | For a board that has them, as most sensor boards do |

They count in every project. For many common sensors, clocks, displays and memories, the app knows the usual addresses without them.
Check those in the datasheet. An [AI agent](agents.md) can fill in the values from the datasheet, and set up and check the
connections.
