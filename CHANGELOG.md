# Changelog

Notable changes to Component Inventory. Versions follow [Semantic Versioning](https://semver.org/), and the format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed

- **Pin planner warnings name the right pins:** a function that the chip has, but not on the chosen pin, now reads "Only PB6
  can", since the pins can come from a pin table as well as from a symbol.
- **One DigiKey sign-in for orders and lists:** the section **DigiKey lists** in Settings is now **DigiKey account**. Signing in
  there also lets the app read your orders when you import one by its number.
- **Sketch looks more hand-drawn:** cards, fields and buttons with a line get rough frames drawn twice, like in Excalidraw, the
  main buttons are filled with strokes, page titles and the open tab are underlined with a scribble, and the chosen page in
  the menu is marked as with a highlighter.
- **Circuit board looks more like a board:** its grid is much fainter, traces with vias run behind the pages and the menu,
  and cards get plated mounting holes in their corners and a printed outline.

### Added

- **Pin tables:** **Pin table**, under **Specifications** in the details of a chip, lists every pin of its package as the
  datasheet has it: its name, electrical type, what else it can be, its I/O structure, such as `FT`, and a note. The pin planner
  uses it for a chip without a KiCad symbol, and adds its functions to those of the symbol. **Put it into the symbol** adds
  them to the symbol itself, with the type of the table where the symbol's is vague. The table goes with the part into a file of parts. Agents use
  `get_pin_table`, `set_pin_table` and `set_symbol_pins_from_table`, and leave what you typed or checked as it is.
- **How to choose a companion part:** a companion can say how to choose or size it when the datasheet leaves that to the
  design, such as a bulk capacitor that depends on the regulator in front of the part. It shows on the part, in the projects
  that need it, and to agents as `how_to_choose`.
- **Take only the datasheet data of a file:** for a part you have already, **Parts from a file** can take only its datasheet
  values, companion parts, pin table and power profile, and keep everything else of yours, the stock too.
- **Pieces of a part on different rails:** **Split**, on a part with several pieces on the power page, gives some of them a panel
  of their own with their own rail and currents, such as two of five LEDs on 3.3 V. Each group of a regulator makes its own rail.
  **Join** puts them back together. Agents use `split_part_pieces` and `join_part_pieces`.
- **Find your way on the power page:** minimize the panel of a part with the arrow beside its name, or all of them with
  **Minimize all**. **Go to a part** stays at the top of the page and jumps to the settings of any part. So do the parts on each
  rail, the lightning bolt in the parts list, and **Power settings** in a block of the diagram.
- **Supplies in the block diagram:** a rail that no part of the project makes, such as a USB port or a battery you entered by hand,
  is a dashed block in the diagram, with lines to what it supplies. You can move it like the others.
- **Edit the pins of a symbol:** **Edit pins**, under the symbol of a part, lets you say what each pin can be, such as
  `I2C1_SCL` and `TIM4_CH1`, when the symbol does not. The pin planner then offers and checks these functions. You can also
  correct the name and the electrical type of a pin. The drawing and the file stay as they are, each change can be undone, and
  the KiCad library you download has the changes. Agents can fill in all pins from the datasheet with `set_symbol_pins`, and
  leave what you typed or checked as it is.
- **Calculators the other way round:** choose what to **Work out**, and enter the rest. The LED resistor gives the current
  for the resistor you have, or the supply voltage that a current needs. The voltage divider and the regulator feedback give
  their output from both resistors, or one resistor from the other, and the divider also the input voltage. The RC filter gives
  its cutoff from R and C, or R from C, or C from R, with its curve. The crystal gives the load capacitance of C1 and C2, or C2
  for your C1. A part that is worked out lists the nearest values in your stock, with what the circuit gives with each, where it
  is, and a closer value to buy. **Use** takes one into the form. Agents get the same with `calculate_circuit_value`.
- **Current of a trace:** the trace and wire calculator can also work out how much current a trace of a width carries on an
  outer and an inner layer, and what a wire of a gauge is rated for, with the voltage loss. Agents use
  `calculate_trace_current`.
- **Agents set up whole projects:** besides creating a project with its parts, its supply, power, companions, connections
  and pins, an agent can now rename, change and remove the blocks and lines of the block diagram and take parts out of a
  block, with `change_diagram_block`, `change_diagram_line`, `remove_diagram_block` and `take_part_out_of_block`, and try the
  parts on a board in the 3D tray with `get_part_tray` and `set_part_tray`, which tell which pieces overlap or stick out. The
  agents page explains the steps.
- **Five new looks:** **Board panels** turns every card into a small circuit board on a plain page, without the traces and grid
  of Circuit board, in green, blue, red, purple or black. **Breadboard** has white panels with rows of holes, red and blue
  rails and round buttons. **Schematic** draws cards like a schematic sheet with a title block. **Neon** glows over a grid in
  magenta, cyan or lime. **Bench instrument** has brushed metal panels with screws and keys like a lab power supply.
- **Upload a datasheet:** a part without a saved datasheet has an **Upload datasheet** button, in its panel beside the list and on
  its page, for when a website does not let the app download the PDF. **Files and history** has it too, and can replace a saved PDF.
  You can also drop the PDF anywhere on the part, and files on **Photos and files**.
- **Help for the planning features:** the power budget, trace width, supply designer, connections, pins, diagram, 3D tray, project
  comparison and the calculators have a **How it works** button. It explains the feature step by step, lists what it needs and
  marks what your project already has. On the pages that cannot work yet, a notice says what is still missing and for which
  parts, and opens the right form there.
- **Datasheet values explain themselves:** each field says in plain words what it is, where the datasheet has it, and which
  features need it or get better with it. Below the values, a part shows which features it is ready for and what the others lack.
  Agents get the same with `get_feature_guide`, and `get_part` and `list_datasheet_values` say what is missing for what.
- **Connection check:** on the new **Connections** tab of a project, say which chips talk to each other over I²C, SPI, a UART or
  other signals. The app draws each bus and finds I²C addresses that clash, chips that get more voltage than they can take or
  too little to read, and missing or unsuitable pull-up resistors. It suggests free addresses, and level shifters, multiplexers
  and resistors from your stock, which one click adds to the project. It knows the usual addresses of many common sensors.
  Chips have new datasheet values for this, such as their I²C addresses and the highest voltage on their signal pins. Agents can
  do the same with `get_project_connections`, `set_project_connection`, `set_connection_part`, `fix_project_connection` and
  `remove_project_connection`.
- **Block diagram:** the new **Diagram** tab of a project draws it as linked blocks, such as power, microcontroller and
  sensors. Drag parts from your inventory onto a block, or choose the block and press the plus of a part: they also go in the
  parts list, and their companions are offered for the same block. A block turns green when the stock has everything for it. Link
  blocks before you know their chips, and choose the chips later. I²C, SPI, UART and other connections between chips, with
  what is wrong with them, and which block supplies which are drawn by themselves. Agents can read a diagram, add blocks,
  put parts in them and link them with `get_block_diagram`, `add_diagram_blocks`, `put_part_in_block` and `link_blocks`.
- **Pin planner:** the new **Pins** tab of a project shows the symbol of each chip. Click a pin and say what it does, such as
  "I2C SCL" or "Red LED", or pick one of the functions that the symbol names for it. A pin that is used twice is marked, and so
  is a function that the symbol only has on other pins. Several pieces of a chip each have a plan of their own. Agents can do
  the same with `get_pin_plan` and `set_pin_functions`.
- **Compare two versions of a project:** see a project and its copy side by side, or any two projects: what all parts cost, the
  battery life, the heat in the regulators, and which parts were replaced, added or removed. The supply rails and what each part
  draws show where a difference comes from. The new button on a project's page finds the other version by itself. Agents get the
  same with the new tool `compare_projects`.
- **3D parts tray:** the new tab **3D tray** of a project shows all of its parts in 3D, side by side at their true size, in a
  tray in front of a board of the size you choose. Drag them onto the board to see whether they would fit, long before you
  draw a layout, or let the app arrange them. It marks parts that overlap or stick out, and tells how much of the board they
  cover. Parts with KiCad files show their own 3D model and footprint, others the usual size of their package, such as 0603
  or SOIC-8. Enter the size of any other part yourself.
- **Trace and wire width:** a new calculator works out how wide a copper trace must be on an outer and on an inner layer, and
  which wire a cable needs, from the heat and the voltage lost on the way. The power page of a project shows the same for each
  supply rail, with its current filled in. Enter the length of a trace or a cable there, and it is saved with the project.
  Agents get it with `calculate_trace_width`, `get_trace_widths` and `set_trace_widths`.
- **Live filter curves:** the RC filter calculator draws what the filter lets through at each frequency, with a band for the
  tolerances of its parts. The curve moves as you change the values or click another choice. Point at it, or use the arrow
  keys, to read the gain and the phase, or show it as a table.
- **Supply designer:** say what powers a project and which voltages it needs, and the app draws several ways to make them, with
  your own regulators first. Compare them by heat, battery life and what there is to buy, look up what they cost, and put the one
  you like into the project or a copy of it. Open it from the power page of a project, which fills in what its parts need, or
  from the Projects page to start from nothing. Agents can do it with `get_supply_designs` and `use_supply_design`.
- **Where the power goes:** the power page of a project draws its power as a flow, like a diagram of where money goes: from
  each source through the regulators and rails to the parts, and what the regulators turn into heat. Switch between everything
  active at once and the average, point at a band for its watts and amperes, or show it as a table. Agents get it with the new
  tool `get_power_flow`.
- **Parts in a file:** save the parts you tick, those the list shows, or all of them under Settings, to a file with every detail,
  and optionally their datasheets, KiCad files and stock history. **Parts from a file** in the menu adds such a file to another
  inventory. It first shows which parts are new, which you have already and how those differ, field by field. For each one you
  choose to keep yours, take the one of the file or add it under a new ID, and whether to add the stock together. The rails
  of your projects follow the values that come with a part. A backup is
  made just before, and the added stock can be undone in the part's history. Agents can read parts in this format with
  `export_parts`.
- **Tags, favorites and reviews:** give a part tags such as "audio" or "robot arm", star your favorites, and mark parts whose
  details you want to check again. The list shows them, finds parts by their tags, and filters by any of them. Tick parts in
  the list to tag or mark many at once. Agents see the marks and can search by them. With the new tool `tag_part` they can
  also tag parts and ask you to review one, but only you can star a part or say that it was reviewed.
- **Statistics:** a new page in the menu counts parts and pieces by type, shows what parts still lack, such as a location, a
  datasheet or a footprint, the parts used in most projects, the largest stocks and fullest drawers, and how many pieces came
  and went each month. Below, the latest changes of the stock of all parts are in one list, where each can be undone. Agents get
  the same with `get_statistics` and `list_stock_changes`.
- **Labels with a code:** print labels for the parts you tick, or for all storage locations, on A4 sheets of 65 or 21 labels,
  laid out like Avery L7651 and L7160, or on a roll. Each has a square code. **Scan a label** in the parts list opens the part or the location from a photo of it, and also
  finds a part from the label of a DigiKey, Mouser or LCSC bag.
- **Photos and files of a part:** add a photo of a part or its bag, an application note or any other file under **Files and
  history**. The first photo shows in the part's panel in the list. They go with a deleted part, come back with it, and travel
  in a file of parts. Only pictures and PDFs open in the browser; anything else is downloaded.
- **Plan several projects:** choose projects and how many of each to build, and see what they need together. They share the
  stock, as when you build all of them, and a part that each project alone has enough of but not all of them together is
  marked. Put what is missing on the refill list in one go, or look up what the missing parts that are not on
  order yet, or all of them, cost at DigiKey and Mouser. Agents can do the same with `get_project_plan` and `refill_for_plan`.
- **Copy a project:** start a new version of a board from an old one, with its parts, power, companions, notes and files. Its
  builds stay with the old one. Agents can do it with `copy_project`.

### Fixed

- **DigiKey orders by their number:** importing a DigiKey order by its number could fail where its PDF worked. The app asked
  only with its own key, to which DigiKey shows orders only with your account ID, and it opened only sales order numbers,
  while your order history shows the number of the whole order. It now uses the sign-in to your DigiKey account when there is
  one, sends your account ID, and finds the number of a whole order in your order history, with all of its sales orders.
  When DigiKey refuses, it says why, and when it finds nothing, it says to sign in, or that the sign-in has ended.
- Choosing an LED color in the LED calculator no longer replaces the forward voltage that came from your own LED.
- On a phone, the tab you opened on a project or a part is always in view.
- A battery or other rail can change its voltage, such as from 5 V to 3.7 V, while a load switch or a pin passes it on. The
  rail after it follows, also with its name, unless you typed a voltage of its own for it.
- Unused rails that parts made before you could choose their outputs are cleaned up only once, after a backup, and no longer
  at every start.
- An upgraded inventory keeps the index that makes the power pages of large projects fast, right from the first start.
- A value of a part far beyond any real one, such as `1e999999999`, is refused, because it could break the parts list.

## [2.0.0] - 2026-12-30

### Added

- **Power profiles:** a part, or a project that you use in others, can say how it takes and gives power: several inputs such as
  VIN and VBAT, each with its voltage range and current, the rails it makes, and parameters that each project chooses, such as
  the output voltage of an adjustable regulator. Start from a template for an LED, a regulator, a microcontroller, a battery or a
  USB-C socket. Fields take a value or a formula, and **Try it** shows the result before you save.
- **Scripts in profiles:** for what a formula cannot say, such as an efficiency that drops at light loads, a profile can have a
  short script in a small part of Python. It runs in the app's own interpreter, which cannot read files or use the network.
- **Companions that follow the project:** a companion part can have a formula, such as the resistor of an LED from the voltage
  of its rail, and a condition, such as a bulk capacitor only above 12 V. A project's new **Companions** tab works them out for
  that project, matches them with your stock, and adds the missing ones in one go. It counts the pieces, so one capacitor on
  the list does not pass for three, and you can say that a project does without one.
  A companion with only a name, such as an 8 MHz crystal, is found by the words in a part's description, or you choose its part.
- **Connect what fits:** on a project's power page, one button puts each input on the rail whose voltage suits it, wherever
  only one does. The page also lists everything that needs attention in one place, such as an overloaded rail, a voltage that a
  part cannot take, or a part on no rail.
- **Projects get tabs:** Parts, Power, Companions and Calculators. The calculators of a project list its parts that need one and
  open with what the project knows.
- **Home page:** your projects in work, what runs low and shortcuts, on the first page you see.
- **Looks:** choose one of twelve, each in light and dark, under Appearance in the menu or in Settings, which shows a small
  preview of each. Classic is the look the app always had. Graphite, Blueprint, Solder, Phosphor and High contrast change the
  colors. Sketch, drawn by hand with the lettering of Excalidraw, Circuit board, Datasheet, Retro desktop, Pop and Cloud also
  change the shape of buttons, fields and cards.
- **Colors for the looks:** Phosphor, Sketch, Circuit board, Datasheet, Retro desktop, Pop and Cloud come in several colors, such as
  Sketch in orange or a Circuit board in blue, red, purple or black. Choose one below the preview of the look, or under Appearance.
- **Pins and load switches:** an output in a power profile can pass its input on, such as a pin of a microcontroller that feeds a
  sensor. It gives the voltage of its input, without the warnings of a regulator.
- **Only the outputs you use:** when a part has several outputs, such as the pins of a microcontroller, they start switched off in a
  project. Tick the ones it uses on its power page, and only these make supply rails. A part with one output, such as a regulator,
  still makes its rail by itself.
- **Companions right when you add a part:** after you add parts to a project, the app offers what they need around them. Tick
  what you want, and choose which part of your stock to use where several suit.
- **AI agents** can read, try and set power profiles, choose the parameters of a part in a project, connect its
  power, see a project's companions, and add companions to a project that others use. As with datasheet values, they never change a profile that you made or checked.
- **AI agents:** an agent such as Claude Code can use your inventory, for example to answer "what can I build with what I
  own?", choose parts for a design, or fill a project's parts list, power budget and the refill list. Make a key for each agent in Settings >
  Agents, and remove it there at any time. An agent never sees your password or supplier keys and cannot order anything.
  It can only change the stock if you allow it. Such changes are in the part's stock history with the agent's name, and you
  can undo them.
- **Projects:** a new page for what your parts are for. A project has a description, a status, notes, links, photos and files,
  and a list of the parts that one unit needs. Pick the parts from your inventory, add ones you do not own yet, or paste a
  list from a spreadsheet. You can also tick parts in the parts list and choose "Add to a project".
- **Can I build it?** Enter how many units you want, and the project shows which parts are short. It offers substitutes that
  you own, and one button puts what is missing on the refill list. Parts that are on order already are left out.
- **Build a project:** the app lists the parts drawer by drawer, so that you can tick them off on your phone, and then takes
  them from your stock. A build can be undone as a whole, and past builds stay listed.
- **Power budget:** on a project's page, choose "Plan the power". Enter the battery or power supply, the regulators, and what
  each part draws. You see how much of each supply is used, what the regulators turn into heat, and how long the battery
  lasts. Parts that sleep most of the time count with their average. A current you entered in one project is offered in others.
- **Parts that make their own supply rail:** add a USB socket, a battery or a regulator to a project, and its power budget gets
  the rail by itself. A USB socket makes its 5 V rail at once. Choose that rail for a 3.3 V regulator, and it makes the 3.3 V
  rail. The voltage, the highest current and the efficiency come from the datasheet values of the part, which you or an AI
  agent fill in. What you change on a rail yourself stays. The app warns when a regulator gets too high or too low a voltage.
- **Limits that follow the supply:** a rail can give no more than what is left on the rail that feeds it. A 1 A regulator on a
  500 mA USB port shows less than 500 mA, and the page says whether the regulator or the rail before it sets the limit.
- **Projects in projects:** add one of your projects to another one, like a part. Its own parts then count when you check the
  stock, refill and build. Enter what it gives under "Use in other projects", and a buck converter that you designed makes
  its supply rail wherever you use it.
- **Backup and restore:** Settings > Data saves everything as one file, and restores such a file. Use it to be safe, or to move
  to another computer or a server. Your password and the network access stay as they are when you restore.
- **Automatic backups:** before a new version upgrades your inventory, the app saves a copy of it. It does the same before you
  restore a backup, so that you can go back. The last three of each are listed in Settings > Data.
- **Scan an order:** on "Import an order", take a photo of the square barcode on a DigiKey or Mouser bag with your phone. One
  bag is enough to find its whole order. You can also scan several bags and import only those, for example Mouser orders
  while you have no key for carts and orders.
- **No order imported twice:** the app remembers the orders you import. If you open one again, from its number, a PDF or a label,
  it tells you and skips what you already have. "Import an order" lists your imported orders and their parts. It only knows
  orders that you import from this version on.
- **LCSC:** turn it on in Settings > Suppliers to fill in parts from their LCSC number, scan the labels on LCSC bags, and import
  the CSV file of an LCSC order. It needs no key. Part details come from JLCSearch and EasyEDA, without datasheets or prices.
- **Fetch KiCad files:** in a part's details, "Fetch from PartReel and EasyEDA" looks for the symbol, footprint and 3D model
  of exactly that part number and adds what it finds. EasyEDA's drawings are converted to KiCad. To fetch files for many
  parts, tick them in the list and choose "Fetch KiCad files". Adding your own files works as before.
- **Fetch missing KiCad files:** Settings > Data has a button that looks for the files of every part without a footprint. After
  an order import, or when you add a part from a supplier, the app can do it for the new parts. Untick "Fetch KiCad files
  afterwards" if you do not want that. It goes on in the background, like the datasheet downloads.
- **Files from several sources:** a part can have KiCad files from more than one place, such as EasyEDA and Ultra Librarian.
  Choose in its details which one the previews and the KiCad library use. A symbol, footprint and 3D model always come from
  the same source. The files you already have are under "My files".
- **Wider details:** beside the list, drag the left edge of a part's details to make them wider or narrower. The width is
  kept on that device. Double-click the edge to go back to the usual width.
- **Substitutes from your own stock:** when a resistor, capacitor, inductor, LED or diode runs out or falls below its minimum,
  its details show parts you own that can take its place. They have the same value and size, and ratings and a tolerance
  that are at least as good. If a rating is missing, the app tells you to check it.
- **Calculators that know your stock:** a new page for voltage dividers, LED resistors, RC filters and the feedback resistors
  of regulators. Each one suggests the best values you own, shows the error, draws the circuit with them and says where the
  parts are. It leaves out resistors that cannot take the power. If you like, two resistors can take the place of one.
- **Calculators that start from your part:** choose your LED, adjustable regulator or crystal, and its values from the datasheet
  are filled in. The calculator warns you when you ask for more than the part can take. There is a new one for the two
  capacitors of a crystal. "Add to a project" puts the part and what was calculated on a project's parts list.
- **Datasheet values:** LEDs, regulators, crystals and chips have fields for what their datasheet says, such as the forward
  voltage. Fill them in under "Datasheet values" in a part's details, or ask an AI agent to read them from the datasheet.
- **Companion parts:** list what a part needs around it, such as the capacitors of a regulator or everything a microcontroller
  needs. Calculators > Companion parts finds it all in your stock, with the drawers, and shows what is missing.
- **Checked by you:** what an agent fills in from a datasheet shows its name and the place in the datasheet until you
  confirm it. An agent cannot change what you typed or confirmed.
- **Compare parts:** tick two to four parts and choose "Compare" to see them side by side: stock, specifications, size, and
  what they cost at your suppliers for the number of pieces you enter. Their 3D models and footprints are at the same scale,
  and the models turn together. "Only differences" hides what is the same. You can also start from the "⋯" menu in a part's
  details, or compare a part that runs out with its substitutes.
- **Password optional:** the app still asks you to choose a password at the first start, but you can now continue without one,
  or turn it off and on again in Settings > Access. Without it, everyone who can reach the app can see and change your
  inventory, also from other devices if you let them in. AI agents still need their key.
- **Unstable Docker image:** use the tag `unstable` instead of `latest` to try what is not released yet. It is built from
  each change that passes the tests. The README shows how to run it next to your usual one.

### Changed

- **Projects are in the menu next to the inventory**, with the ones you are working on listed under them.
- **Settings > Suppliers** has one tab for each supplier, with its mark and whether it is connected. The KiCad sources and files
  have their own tab there.
- **The power page** shows the rails as a tree with what is on each one, and every input and output of a part.
- **Undo after removing a part from a project** also brings back its other inputs, the rails of all its outputs and its parameters.
- **A page for each part:** the panel beside the list now only has what you need most: the main values, the stock, the
  symbol, and buttons to get the datasheet and the footprint. "Details" opens a page with four tabs. Overview has the stock
  and the symbol, footprint and 3D model. Specifications has all values, Projects has the power profile, the companion parts and
  the projects that use the part, and Files and history has the datasheet, the KiCad files and the stock history.
- **Adding parts to a project** has a window of its own: search or browse your inventory by type, choose several parts with their
  quantities, and add them together.

### Removed

- Folding the sections of a part's details. The page of a part has tabs instead.

### Fixed

- Tantalum capacitors from a supplier could be filled in as aluminum electrolytic ones.
- AI agents could miss or misread special characters, such as Ω and µ, in some datasheets.

## [1.1.0] - 2026-12-28

### Added

- **KiCad previews:** a part's details show its symbol, footprint and 3D model. Enlarge a preview to zoom in, or turn the
  model around. Previews work without KiCad and without internet access, and load only when you get to them, so parts open
  as fast as before.
- **3D models on a circuit board:** the 3D preview shows the model on its footprint, as KiCad does. Enlarge it to hide the
  board, or to look from the top, front or side.
- **Adjust a 3D model:** if the supplier placed a model wrongly, choose "Adjust position" to move, turn or scale it, with the
  same numbers as in KiCad. The KiCad library you download uses your placement.
- **Choose who can connect:** when you open the app to other devices, you can choose which address of your computer it
  listens on, and which range of devices may connect, such as 192.168.1.0/24. Settings offers the networks your computer is
  on. If the chosen address is gone, the app stays closed to other devices and Settings says so. With Docker, choose the
  address in `compose.yaml` instead.
- **Foldable sections:** in a part's details, click a section's title to fold it away or open it again. What you fold stays
  folded for every part, on that device.
- **Stock history:** a part's details list when its stock changed and by how much. You can add a note, such as the project
  the pieces are for, and undo a change.
- **On order:** parts you put on a DigiKey list or in a Mouser cart are marked as on order until you import the order.
  "Add what runs low" leaves them out, so that you do not buy them twice. You can remove the mark in a part's details.
- **Storage locations:** a new page lists every drawer or box with what is in it.
- **Find button:** if you have a device that can show where a part is, such as lights on your drawers, enter its address in
  Settings. Parts and storage locations then get a button that calls it. It is off until you do.
- **Move through parts:** the list stays usable beside a part's details. Go to the previous or next part with the buttons
  or the left and right arrow keys, and press "/" on any page to search.
- **Add similar parts faster:** copy a part, or choose "Save and add another" to keep the type, category, location and size.
  If you leave the description empty, it is filled in from the specifications.
- **Download the list:** save the parts list as a CSV file for a spreadsheet, with the filters you have set.
- **Search suggestions:** if a search finds nothing because of a typing mistake, the app offers what you may have meant.

### Changed

- **Values first:** the parts list shows the value and specifications in place of the supplier's description. Low stock
  reads like "36 of 50", and buttons and the current page are green. Parts without KiCad files no longer show empty marks.
- **Location beside the stock:** a part's storage location is at the top of its details, with a button for the datasheet.
  Delete is in a menu, away from Edit.
- **Parts list on a phone:** each part takes two lines, so more of them fit, and Running low is always in view.
- **Stock matrix:** only sizes and ratings you have get a column. Low stock is marked, and more stock has a darker color.
- **Settings:** the settings are in tabs.

### Fixed

- Saving a part returns to the same list, with its search and filters. Leaving a part you changed asks first, and clearing
  the refill list can be undone.
- On the computer that runs the app, the appearance, the sorting of the parts list and the folded menu are no longer
  forgotten each time you start it. For this, the app now always opens at http://127.0.0.1:8764, unless another program
  uses that port.

## [1.0.0]

The initial release.

### Added

- **Parts:** add, edit and delete resistors, capacitors, inductors, LEDs, diodes and any other part, each with a
  description, category, storage location, datasheet and custom fields. The last 20 deleted parts can be restored.
- **Stock:** add or remove pieces in a part's details. A part can have a minimum stock. Below it, the part is marked and
  listed under Running low.
- **Parts list:** a sortable table with a category tree and filters by specification, stock and KiCad files. The search
  understands values, so “100nF” also finds a part listed as 0.1 μF, and “4k7” one of 4.7 kΩ.
- **Change several parts at once:** tick parts to change their location, category or minimum stock, add them to a list, or
  delete them. Deleting can be undone.
- **Stock matrices:** total stock by value and size, voltage, current or power rating for resistors, capacitors,
  inductors, LEDs, and Schottky, rectifier and Zener diodes. An empty cell leads to a search for matching parts in stock at
  DigiKey or Mouser, with prices.
- **DigiKey and Mouser:** add a part by its part number, or import an order by its number, with part details from the
  suppliers' official APIs and your own keys. Each supplier can be turned on or off.
- **DigiKey order PDFs:** import up to 20 at once, also without a key.
- **Refill list:** pick parts, or add all that run low, and set quantities. Compare the prices of both suppliers and
  choose where to buy each part. Then create one DigiKey list or Mouser cart. The app never places an order.
- **Datasheets:** download them from the suppliers or add your own PDF, and open them in the browser.
- **KiCad files:** keep a symbol, footprint and 3D model with each part. Add them from a zip, a folder or single files. The
  app helps to get them from DigiKey, Mouser and Component Search Engine, and spots the zip in your Downloads folder.
- **KiCad library:** merge the files of the parts you choose into one symbol library and one footprint library, with the 3D
  models inside. The result needs KiCad 9 or newer.
- **Dropdown lists:** add, find and remove categories, sizes, storage locations, custom fields and LED colors in Settings.
- **Every screen size:** the pages fit wide screens, laptops and phones, in a light or dark appearance.
- **Other devices:** open the app to your local network, for example to use it on your phone. It stays on your computer
  only until you do.
- **Windows and Linux:** a program that keeps everything on your own computer. Opening it contacts no website.
- **Docker:** run it on a server, a NAS or a Raspberry Pi for all your devices.

### Security

- One password protects the inventory on every device. You choose it at the first start. On a server that needs a code
  from the server's log, so that nobody else on the network can get there first.
- The connection between your devices is not encrypted, so use the app only on a network you trust.
