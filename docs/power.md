# Power

## The power budget

The **Power** tab of a project opens its power budget. Its page has **Plan the power** until it has a rail, and **Open the
power budget** after. Add the part that powers it, such as a USB socket or a battery,
and it makes its supply rail. Then add a regulator and choose the rail that feeds it, and it makes the next one. Both use the
**Datasheet values** of the part, so fill them in once, or let an [AI agent](agents.md) read them from the datasheet. You can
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
- **A rail that passes its input on,** such as behind a load switch or a pin of a microcontroller, has the voltage of the rail
  that feeds it. When you change that one, such as a battery from 5 V to 3.7 V, it follows, also with its name. A rail you made
  by hand follows too, unless you typed a voltage of its own for it.

It is an estimate. Real batteries give less when they are cold, old or heavily loaded, so enter a usable capacity below 100%
to be safe. Efficiency also drops when a switching regulator has little to do.

![The power page of a project, with the flow of its power, its rails and what each part draws](screenshots/power-budget.png)

At the top, the page says whether a rail is overloaded or a voltage does not suit a part, and shows the battery life and the
current of everything active at once and on average. Each rail shows its load against its limit, what the regulator turns into
heat, and the parts on it. Edit a rail with its pencil, or delete it with its bin. The parts below choose the rail of each of
their inputs. Resistors, capacitors and inductors usually draw no current of their own, so they are folded away at the end.

- **Find a part:** **Go to a part** stays at the top of the page while you scroll. Type part of a name and press Enter to jump to
  its settings. Clicking a part on a rail does the same, and so does the lightning bolt beside a part in the parts list.
- **Minimize a part:** the arrow beside its name leaves only its rail and current. **Minimize all** does so for every part. The
  browser remembers it for each project.
- **Different rails for the same part:** press **Split** on a part with several pieces, and choose how many go on another rail.
  They get a panel of their own, and a line of their own in the parts list. The stock still counts all of them together. A
  regulator makes one rail for each group. **Join** puts a group back with the first one.

## Where the power goes

![The flow of the power of a project, from the car battery through two regulators to the parts](screenshots/power-flow.png)

**Where the power goes** draws the power of the project as a flow from left to right, like a diagram of where money goes:

- Each source, such as a battery or a USB socket, is at the left, with its watts.
- Each rail is one column after the rail that feeds it, with the part that makes it, such as `AMS1117-3.3`, if a part does.
- The parts that draw power, and the heat in the regulators, are at the right.
- Each band is as wide as the watts it carries. A band that skips a column goes around the rails there.

The sentence above it sums it up, such as how much of the power of the source reaches the parts and how much turns into heat.

- **Everything active** shows every part as if it were active at once, which is what the rails must be able to give.
- **On average** counts the time asleep, which is what the battery sees.
- Point at a band or a node for its watts and amperes. Click a rail or a part to go to it below.
- **Show as a table** lists every band with its watts and amperes, for a screen reader or to copy.

Colors follow the rails, and the heat is hatched. Parts and links of 0 W are left out, so a part without a current, or on no
rail, does not show. An [AI agent](agents.md) gets the same figures with `get_power_flow`.

## Trace and wire width

![The trace width and the wire gauge that each supply rail needs](screenshots/rail-widths.png)

Below the supply rails, **Trace and wire width** shows how wide the trace of each rail must be, on an outer and on an inner
layer, and which wire a cable needs. It uses the current with everything on the rail active at once. That is the current from
what makes the rail up to where it splits, so a branch to a single part can be thinner.

Enter how long the trace or the cable is, such as `50 mm` or `1.5 m`, to see the voltage lost on the way. If the loss is too
high, the size goes up. **For all rails** has the copper, the temperature rise, the highest loss and the curves that count. All
of it is saved with the project, and a copy of the project keeps it. **Calculator** opens a rail in the
[calculator](calculators.md#trace-and-wire-width), which explains the numbers, to try other values.

## The supply designer

![Two ways to power a CAN bus logger from 12 V, with their heat and what to buy, and one of them drawn from the source to each voltage](screenshots/supply-designer.png)

The supply designer finds ways to power a project before you draw its schematic. Open it with **Design the supply** on the
power page of a project, which fills in what its parts need, or with **Supply designer** on the **Projects** page to start from
nothing.

1. Choose **what powers it**: a usual source such as USB or a LiPo cell, one of your parts, or the source the project has. A
   battery loses voltage while it is used, so the lowest and highest voltage matter: a regulator has to work with both.
2. Enter **what it needs**: each voltage with the most that is drawn, and what is drawn on average if it sleeps some of the
   time.

You get up to six designs, each the best at something: recommended, least heat, longest battery life, your own parts first,
simplest circuit and least noise. Often one design is the best at several. A design that needs a part you do not have
marks it with **Buy**. The app knows a few common regulators for that. **Look up what they cost** asks DigiKey and Mouser, if you
[set them up](settings.md#suppliers), and compares the designs by price.

Click a design to see it drawn from the source to each voltage, with the current, the load and the heat of each regulator, and
what to look out for. Wires are as thick as the power they carry.

- **Use it in the project** adds the regulators to the parts list, makes their rails and moves the parts to them. It replaces the
  supply the project has, and says first which parts that removes.
- **Try it in a copy** does the same in a copy, so that you can compare the two.
- **Start a project with it** makes a new project, when you started from nothing.

What the designs are based on:

- Your regulators count when their [datasheet values](calculators.md#start-from-a-part-you-own) are filled in and you have enough of them.
  The page lists those it had to leave out. Projects that [give power](#a-project-as-a-power-source) count too.
- The efficiency of the regulators to buy is a guess, because their datasheets only show it as curves.
- Battery life is the capacity divided by the average current, as in the power budget. A real battery gives less when it is cold,
  old or drained fast.
- The cost is that of the regulators, without the inductors, capacitors and resistors around them.

An [AI agent](agents.md) can do the same with `get_supply_designs` and `use_supply_design`.

## A project as a power source

To use a project as a power source in other projects, choose **Make it a power source** on its page and enter what it gives.
For a buck converter, that is its input range, output voltage, highest current and efficiency.

The project that uses it then gets a supply rail from it, like from a regulator, with the efficiency and the highest current
you entered.

## Power profiles

A **power profile** says how a part, or a project that you use in others, takes and gives power. Open it with **Make a profile**
or **Edit the profile** under **Power in projects**, on the **Projects** tab of a part's details, or with **Power profile**
beside a part on a project's power page. A project has **Give it a power profile** on its own page. The section is there for
parts of the type Others, and for LEDs with datasheet values. Start from a template, such as an LED, a fixed or
adjustable regulator, a microcontroller, a battery or a USB-C socket, and change what differs.

![The power profile of a linear regulator, with its templates, its input and output, and the place to try it](screenshots/power-profile.png)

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

### Scripts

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
