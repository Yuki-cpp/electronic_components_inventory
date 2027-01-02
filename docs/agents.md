# AI agents

An AI agent can use the inventory through the [Model Context Protocol](https://modelcontextprotocol.io/) (MCP). Ask it, for
example, what you can build with the parts you own, to choose parts for a circuit, or to turn a parts list into a project.

1. Open **Settings > Agents**, enter a name and choose **Add agent**. The app shows a key, only this once.
2. For Claude Code, run the command shown there in a terminal. It looks like this:

   ```sh
   claude mcp add --scope user --transport http inventory http://127.0.0.1:8764/mcp --header "Authorization: Bearer inventory_…"
   ```

   Other agents need the same address and header. They must support MCP over HTTP with a header of your own.
3. Keep the app running while the agent works.

| An agent can | |
|---|---|
| Read parts, stock, orders, datasheets, projects and the refill list, and use the calculators | Always |
| Change projects, their power budgets and the refill list | Always |
| Fill in the datasheet values, companion parts, pin table and power profile of a part, and put its pin table into its symbol | Always, but never over what you typed or checked |
| Add and remove the tags of a part, and mark that its details need a review | Always |
| Plan several projects, put what they lack on the refill list, and copy a project | Always |
| Try a power profile, choose the parameters of a part in a project, and add companion parts to a project that others use | Always |
| Connect the power of a project, choose the pins it uses, plan what the pins of its chips do, and mark companion parts that it has already or does without | Always |
| Draw and change the block diagram of a project, and try out its parts on a board in the 3D tray | Always |
| Change the stock, also by building a project | Only with **May change the stock** |
| See your password or supplier keys, order, create a DigiKey list or Mouser cart, delete a project, add or delete parts, star a part, say that it was reviewed, or change anything else about them | Never |

To fill in values, ask for example: "Read the datasheets of my LEDs and regulators, and fill in their datasheet values and
companion parts." It can read a datasheet that the app has as a PDF. Check what it filled in before you rely on it.

What it does to the stock is in the part's **Stock history** with its name, or in the builds of the project, and you can undo
it there. Notes of a project are only added to, never replaced. Other changes to projects and the refill list have no undo.

The agent must run on this computer, or on another one in your network if you [open the app to it](settings.md#other-devices). Services on
the internet, such as Claude on the web or on your phone, cannot reach the app. What an agent reads is sent to the company
that runs its AI model. A key does not end when you change the password, so remove an agent you no longer use.

![The agents in the settings, with what they may do](screenshots/agents.png)

## Setting up a project

An agent can set up a whole project, in the same steps as you would on its pages. Ask for example: "Make a project for a
temperature logger with an ESP32, a BME280 and a LiPo cell, from my parts. Set up its power, its companions, the I²C bus,
the block diagram and a 40 by 30 mm board in the 3D tray." It then:

1. creates the project with its parts (`create_project`), and tells you which are not in stock;
2. gives it a supply (`set_supply_rail`, or `get_supply_designs` and `use_supply_design`), and puts each part on its rail
   (`connect_power`, `set_part_power`);
3. adds what the parts need around them (`get_project_companions`, `add_project_parts`);
4. says which chips talk to each other and puts right what the checks find (`set_project_connection`,
   `fix_project_connection`);
5. draws the block diagram (`add_diagram_blocks`, `put_part_in_block`, `link_blocks`), plans the pins of its chips
   (`set_pin_functions`) and tries the parts on a board in the 3D tray (`set_part_tray`).

Each step can also come later, and `get_feature_guide` tells it what a project still lacks for each feature. It never takes
anything out of the stock unless you allowed it.

## The tools

An agent sees these tools, with a longer description of each and what it takes. Those that only read never change anything.

### The inventory

| Tool | What it does |
|---|---|
| `inventory_overview` | Get the number of parts by category and by storage location, and how many run low. |
| `get_statistics` | Get figures about the whole inventory: parts and pieces by type, how many lack a location, a category, a datasheet, a footprint or a minimum stock, the parts used in most projects, the largest stocks, the fullest storage locations, and how many pieces were added and taken in each of the last twelve months. |
| `search_parts` | Find parts in the user's inventory by value, size, part number, description or place. |
| `get_part` | Get everything about one part: specifications, custom fields, datasheet link and values, the projects that use it, the history of its stock, and what could replace it if it runs out. |
| `list_stock_changes` | Get the latest changes of the stock of all parts, newest first: when, which part, by how much, the stock after it, why (step, change, edit, order, build, agent, import, undo, added) and its note. |
| `list_orders` | List the orders whose parts were imported into the inventory, the latest first, with how many of each part. |
| `export_parts` | Get parts as the app saves them in a file of parts, with every detail: custom fields, datasheet values, companions, pin table, power profile and tags, without datasheets, KiCad files and stock history. |
| `tag_part` | Give a part tags, take tags off it, or mark that its details need a review. |
| `change_stock` | Add pieces of a part to the stock, or take some out. Needs **May change the stock**. |

### Datasheets and companions

| Tool | What it does |
|---|---|
| `read_datasheet` | Read the text of a part's datasheet, if the app has its PDF. |
| `list_datasheet_values` | List the LEDs, voltage regulators, crystals and chips of the inventory with the values that are filled in from their datasheets, the names of those that are missing, and how many companion parts each lists. |
| `set_datasheet_values` | Fill in what the datasheet of a part says, so that the calculators and power budgets can use it. |
| `set_companion_parts` | List the parts that a part needs around it according to its datasheet: the capacitors, inductor and diode of a regulator, or the decoupling capacitors, pull-ups and crystal of a microcontroller. |
| `get_companion_parts` | Get the parts that a part needs around it, such as the capacitors of a regulator, and which parts in stock suit each. |

### Help

| Tool | What it does |
|---|---|
| `get_feature_guide` | Get how the planning features work and what each needs: the power budget, trace widths, supply designer, connection check, pin planner, block diagram, 3D tray, project comparison, RC filter and the calculators for parts. For a project, it also tells what is still missing and for which parts. |

### Calculators

| Tool | What it does |
|---|---|
| `calculate` | Find the resistors and capacitors in the user's stock that suit a voltage divider, an LED, an RC filter, the feedback of a regulator or a crystal best. |
| `calculate_circuit_value` | Work out one value of a voltage divider, an LED resistor, an RC filter, the feedback of a regulator or a crystal from the others, such as the current through an LED from its resistor. For a part, it lists the nearest values in stock. |
| `calculate_trace_width` | Work out how wide a copper trace must be on an outer and on an inner layer, and which AWG wire a cable needs, for a current. |
| `calculate_trace_current` | The other way round: the current that a trace of a width can carry on an outer and on an inner layer, and what a wire of a gauge is rated for. |

### Projects

| Tool | What it does |
|---|---|
| `list_projects` | List the user's projects, the last changed first. |
| `get_project` | Get a project with its notes, links, builds and parts list, and what is missing to build a number of units. |
| `create_project` | Create a project, also with its parts list. |
| `update_project` | Change a project's name, description or status, or add to its notes and links. |
| `copy_project` | Make a copy of a project, such as for a new version of a board: its parts, power, companions, notes, links and files, as an idea. |
| `compare_projects` | Compare two projects, such as two versions of a board: which parts were replaced, added, removed or changed in quantity, the projects they use, the power and heat with everything active, the battery life, the load of each rail and what each part draws. |
| `match_parts_list` | Check a whole parts list or bill of materials against the inventory at once. |
| `add_project_parts` | Add parts to the parts list of a project. |
| `change_project_part` | Change the quantity or the note of a part in a project, or replace it by another part of the inventory. |
| `remove_project_part` | Remove a part from the parts list of a project. |
| `get_block_diagram` | Get the block diagram of a project: its blocks, such as power or sensors, with the parts in each and how many are missing for one unit, the lines that the user drew between blocks, which block supplies which, and the supplies that no part of the project makes. |
| `add_diagram_blocks` | Add blocks to the block diagram of a project. |
| `put_part_in_block` | Put a part of the project's parts list in a block of its diagram, with all pieces that are in no block yet. |
| `link_blocks` | Draw a line between two blocks of a diagram, as a plan. |
| `change_diagram_block` | Rename a block of a project's block diagram, or say what it is. |
| `take_part_out_of_block` | Take a part out of a block of the diagram. It stays in the project. |
| `change_diagram_line` | Change what a line between two blocks is, or remove it. |
| `remove_diagram_block` | Remove a block and its lines from a block diagram. Its parts stay in the project. |
| `get_part_tray` | Get the 3D tray of a project: the board, and its parts with their size and where each piece is on the board. |
| `set_part_tray` | Set the board of the 3D tray, place pieces on it and give parts their size, to see whether they fit. |
| `build_project` | Take the parts for a number of units of a project out of the stock, because the user has built it. Needs **May change the stock**. |
| `get_project_plan` | Get what several projects need together from the stock, as when all of them are built: each part with needed, stock and missing. |
| `refill_for_plan` | Put on the refill list what several projects together lack and is not on order yet. |

### Power

| Tool | What it does |
|---|---|
| `get_power_budget` | Get the power budget of a project: its supply rails with their load, limit and heat in the regulator, what each part draws, and how many hours the battery lasts. |
| `get_power_flow` | Get the power of a project as a flow, as the app draws it: nodes are the sources, the rails, the parts that draw and the heat in the regulators, and each link carries watts (power_w) and amperes (current_a) from one node to the next. |
| `get_trace_widths` | Get how wide the trace of each supply rail of a project must be, on an outer and on an inner layer, and which AWG wire a cable needs, with everything on the rail active at once. |
| `set_trace_widths` | Set how long the trace and the cable of a supply rail are, or what counts for all rails of a project, such as the weight of the copper. |
| `get_supply_designs` | Find several ways to make the voltages that a project needs from a power source, with the regulators of the inventory first and well-known ones to buy else. |
| `use_supply_design` | Make a design from `get_supply_designs` the supply of a project, or of a copy of it. |
| `connect_power` | Put every input of the parts of a project that is on no rail yet on the rail whose voltage suits it, where exactly one does. |
| `set_supply_rail` | Add a supply rail to the power budget of a project, or replace one. |
| `remove_supply_rail` | Remove a supply rail from the power budget of a project. |
| `set_part_power` | Set what one piece of a part in a project draws on one of its inputs, and from which supply rail. |
| `split_part_pieces` | Give some pieces of a part a line of their own, so that they can be on another rail than the others, or draw another current. |
| `join_part_pieces` | Put the pieces of two lines with the same part on one line again. |
| `set_project_supply` | Say what a project gives, such as a buck converter that makes 5 V from 7 to 24 V. |
| `set_part_outputs` | Choose which outputs of a part a project uses, such as the one pin of a microcontroller that supplies a sensor. |
| `set_part_parameters` | Choose what a part's profile leaves to each project, such as the output voltage of an adjustable regulator or the clock of a microcontroller. |

### Connections

| Tool | What it does |
|---|---|
| `get_project_connections` | Get which chips of a project talk to each other, over I2C, SPI, a UART or single signals, with checks: I2C address clashes, voltages that do not go together, and missing or unsuitable pull-up resistors. |
| `set_project_connection` | Say which chips of a project talk to each other, or change the name, kind or speed of a connection. |
| `set_connection_part` | Put one piece of a part on a connection of a project, or change its role, address, voltage or what it is behind. |
| `fix_project_connection` | Do what a check suggests: use other I2C addresses, or add a level shifter, a multiplexer or two pull-up resistors. |
| `remove_project_connection` | Remove a connection of a project, or only take one chip off it. |

### Power profiles

| Tool | What it does |
|---|---|
| `get_power_profile` | Get the power profile of a part or a project: its parameters, inputs, outputs and script. |
| `get_profile_template` | Get a profile to start from, with the companion parts that go with it. |
| `try_power_profile` | Work out a profile without saving it: what each input draws and each output gives at these voltages and loads, the companions that its script adds, its warnings, and the problems with its formulas. |
| `set_power_profile` | Give a part, or a project that others use, a power profile of its own: what each of its inputs takes and draws, the rails that its outputs make, the parameters that each project sets, and a script. |

### Companions of a project

| Tool | What it does |
|---|---|
| `get_project_companions` | Get the companion parts that every part of a project needs here, worked out from their conditions and formulas for the rails they are on and the parameters the project sets. |
| `cover_project_companion` | Say which part of a project is a companion that get_project_companions lists as open, when the app cannot tell by itself, for example because the description of a crystal has other words than the companion. |
| `skip_project_companion` | Say that a project does without a companion part, for example because its module has it already. |
| `add_project_companions` | Add to what a project needs around it in the projects that use it as a part, such as the input capacitor of a buck converter module. |

### Pins

| Tool | What it does |
|---|---|
| `get_pin_plan` | Get what each pin of a chip does in a project, what the symbol says it can be, and warnings such as a pin that is used twice. |
| `set_pin_functions` | Say what pins of a chip do in a project. |
| `get_symbol_pins` | Get the pins of the KiCad symbol of a part: the number, name and type of each, and what else it can be. |
| `set_symbol_pins` | Say what the pins of a part's KiCad symbol can be, when the symbol lacks it, so that the pin planner can offer and check the functions. |
| `get_pin_table` | Get the pin table of a part: every pin of its package as the datasheet lists it, with its name, electrical type, functions, I/O structure and a note. |
| `set_pin_table` | Fill in the pin table of a part from its datasheet. The pin planner uses it for a part without a KiCad symbol, and adds its functions to the symbol's pins. |
| `set_symbol_pins_from_table` | Add the functions of a part's pin table to the pins of its KiCad symbol, and the type where the symbol's is vague, for the pin numbers that both have. |

### Refill

| Tool | What it does |
|---|---|
| `get_refill_list` | Get the list of parts to buy. |
| `add_to_refill_list` | Put parts on the list of parts to buy. |
| `remove_from_refill_list` | Take one part off the list of parts to buy. |
| `refill_project` | Put everything on the refill list that is missing to build a number of units of a project. |
