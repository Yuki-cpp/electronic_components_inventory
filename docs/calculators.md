# Calculators

**Calculators** in the menu finds the best values you have in stock for a circuit, and shows how close they get:

- **Voltage divider:** the two resistors for an output voltage.
- **LED resistor:** the resistor for one LED or several in a row. It never suggests one that gives over 2% more current than
  you entered.
- **RC filter:** the resistor and capacitor for a cutoff frequency, as a low-pass or a high-pass filter.
- **Regulator feedback:** the two resistors that set the output voltage. It works for regulators with a feedback pin and for
  those like the LM317.
- **Crystal:** two equal capacitors for the load capacitance of a crystal.
- **Trace and wire width:** how wide a copper trace must be for a current, and how thick a cable. See
  [below](#trace-and-wire-width).
- **Companion parts:** what a part needs around it, chosen from your stock. See [below](#companion-parts).

**Add to a project** under a result puts the parts it chose on the parts list of a project.

## The other way round

**Work out** chooses what the calculator gives. Its first choice is the one above: the parts from your stock. The others work
out one value from all the others, so that you can try values:

- **Voltage divider:** the output voltage from R1 and R2, the input voltage for an output, or R1 from R2, or R2 from R1.
- **LED resistor:** the current from the resistor, or the supply voltage that a current needs.
- **RC filter:** the cutoff frequency from R and C, or R from C, or C from R. The curve of the filter follows them.
- **Regulator feedback:** the output voltage from R1 and R2, or one resistor from the other.
- **Crystal:** the load capacitance that C1 and C2 give, or C2 for a C1 that you have.

The drawing shows the circuit with the values, and beside it what the value comes to, with what else is worth knowing, such
as the current and the power in each resistor. When the value is a part, such as R2, **Nearest values** lists the values in your stock just below and above it, with
what the circuit gives with each and where the part is. A closer standard value that you do not have leads to the supplier
search. **Use** takes a value into the form and shows what the circuit gives with it. Resistors that cannot take the power are
marked.

![The voltage divider working out R2 from R1, with the nearest values in stock](screenshots/calculators-solve.png)

Type values in any common way, such as `3.3`, `3V3`, `4k7` or `20m`. Click another choice to see it in the circuit, with the
parts to use and their location. **Allow two resistors in place of one** also tries two in series or parallel, which gets
closer when you have few values.

Resistors whose power rating is too low are left out. If a rating is not filled in, the app says what the resistor must take.
The range **with the tolerances** is the worst case for the parts shown. If a standard value you do not have would be closer,
the app names it and links to the supplier search.

The results are for ideal parts. A load on a divider lowers its voltage, the forward voltage of LEDs varies, and ceramic
capacitors lose capacitance with voltage. So check the datasheets where it matters.

![The voltage divider calculator, with the circuit, the parts to use and other choices](screenshots/calculators.png)

## Trace and wire width

![The width of a trace on an outer and an inner layer and the gauge of a cable, drawn to scale](screenshots/trace-width.png)

Enter the current, and the app shows the width of a trace on an outer and on an inner layer, and the wire for a cable. Two
things count, and the page says which of them sets the size:

- **The heat:** how much warmer than its surroundings the trace may get, 10 °C unless you change it.
- **The voltage loss:** how much of the voltage may be lost on the way, 3% unless you change it. It needs the voltage and the
  length. A trace counts one way, because a ground plane usually brings the current back. A cable counts there and back.

Widths go up in steps of 0.05 mm, and start at 0.15 mm, which any board maker can make. The heat of a trace follows the curves
of **IPC-2221**, as in most calculators. These are strict for inner layers. **IPC-2152** is newer, and lets inner traces be far
thinner. The app uses the formulas that Brooks and Adam fitted to its data. If you are not sure, take the wider one.

A cable **with other wires or in a case** gets 700 circular mils of copper for each ampere, a careful rule of thumb. **One wire
in free air** can carry far more. Only the even gauges from 30 to 10 AWG are listed, with their copper in mm².

It is an estimate for one trace on its own. Above about 35 A or 10 mm the curves end, and the page says so.

**Work out: Current** goes the other way: enter the width of a trace, and the app shows how much current it can carry on an
outer and on an inner layer before it gets warmer by the temperature you set, with the voltage loss at that current. Choose a
wire to see what its gauge is rated for. A trace below 0.15 mm is marked, because not every board maker can make it.

## The curve of a filter

The **RC filter** draws what it lets through at each frequency, from the parts you chose. The curve moves when you change a
value, click another choice or switch between low-pass and high-pass. The band around it is the worst case with the tolerances
of the parts, and the dashed line is the cutoff frequency you wanted. Point at the curve, or use the arrow keys, to read the
gain and the phase at a frequency, or choose **Show as a table**.

![The frequency response of a low-pass filter, with its tolerance band](screenshots/filter-curve.png)

## From a project

The **Calculators** tab of a project lists its parts that need a calculator, such as LEDs, adjustable regulators and crystals
whose datasheet values are filled in. Each opens its calculator with what the project knows, such as the voltage of the rail an
LED is on. A project with supply rails also leads to the [trace and wire width of each](power.md#trace-and-wire-width). Below
them, every calculator is one click away.

## Start from a part you own

Choose **Your LED**, **Your regulator** or **Your crystal** to fill in the calculator from that part. This uses its **Datasheet
values**, a section in the details of LEDs and of parts of the type Others. Fill them in by hand, or let an
[AI agent](agents.md) read the datasheet. What an agent filled in shows its name and the place in the datasheet until you
choose **They are right**.

The **Crystal** calculator, started from your crystal, adds the crystal itself with **Add to a project**, beside the capacitors.

## Companion parts

Under **Companion parts** in the details of a regulator, microcontroller or any other part of the type Others, list what it
needs around it: a value or a range, the lowest rating, how many, and what for. **Calculators > Companion parts** then chooses
them from your stock for the number of pieces you enter. Each piece in stock is only counted once, and a part whose rating is
not filled in is marked. The app does not compare notes such as X7R, so check those yourself.

Some datasheets leave a companion to the design, such as a bulk capacitor whose size depends on the regulator that feeds the
part. **How to choose it** holds that explanation, in a few sentences. It shows under the companion, on the part and in every
project that needs it, and agents read it too.

![The parts that a microcontroller needs around it, with what is in stock](screenshots/companions.png)

### The companions of a project

![The companion parts that a project needs, with what it has and what is missing](screenshots/project-companions.png)

The **Companions** tab of a project works out what each of its parts needs around it there, from the rails they are on and the
parameters the project chooses, and matches it with the project's parts and your stock:

- **In the project as** a part says that the project has it already.
- **Add to the project** adds the part from your stock that suits best, with its location.
- **Add it as a part to buy** adds a companion you do not have, so that it is on the refill list when you refill the project.
- **Do without** says that the project does not need it, for example because a module has it already.
- **It is already in the project as** says which part of the project is that companion, when the app cannot tell by itself.

**Add the missing ones** adds all of them in one go. **Prefer the size** chooses parts of that size where several suit.
