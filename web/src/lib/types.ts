/** What the API sends. The Python side is in src/component_inventory/api. */

export type SupplierKey = 'digikey' | 'mouser' | 'lcsc'
export type FileKind = 'symbol' | 'footprint' | 'model'

/** Where some of a part's KiCad files are from. The files of different sources are never mixed. */
export interface CadSource {
  name: string
  /** Its files are the ones that count for the part. One source always is, if there are any. */
  is_used: boolean
  /** The app fetched it, rather than the user adding the files. */
  is_fetched: boolean
  details: string
  license: string
  url: string
  files: Partial<Record<FileKind, string>>
  /** How many pins of its symbol were changed in the app. */
  edited_pins: number
  /** Another number after each change of them. */
  pins_version: number
}

export interface DrawingText {
  style: string
  /** Each piece of the text, and whether it has a bar over it. */
  runs: [string, boolean][]
  x: number
  y: number
  size: number
  angle: number
  anchor: 'start' | 'middle' | 'end'
  baseline: 'top' | 'middle' | 'bottom'
}

/** Where a 3D model is on its footprint, as KiCad has it: millimeters, factors and degrees for X, Y and Z. */
export interface Placement {
  offset: number[]
  scale: number[]
  rotate: number[]
}

/** A footprint, or one unit of a symbol. */
export interface DrawingView {
  name: string
  box: [number, number, number, number]
  shapes: { style: string; d: string; width: number; fill: string }[]
  texts: DrawingText[]
}

export interface Session {
  state: 'setup' | 'signed-out' | 'signed-in'
  /** Without one, everyone who can reach the app is signed in. */
  has_password: boolean
  /** Whether the keys, the password and the reset can be reached from here. */
  can_manage: boolean
  /** Whether the app runs on a machine of its own, for other devices. */
  is_server: boolean
  version: string
  min_password: number
  was_copied: boolean
}

export interface Supplier {
  key: SupplierKey
  name: string
  /** Whether it can be searched, and has prices and datasheets. */
  is_shop: boolean
  can_sort: boolean
  is_on: boolean
  is_ready: boolean
  can_read_orders: boolean
  can_create: boolean
}

/** What the barcode on the label of a bag says. */
export interface Label {
  supplier: SupplierKey
  supplier_name: string
  order_number: string
  supplier_part_number: string
  manufacturer_part_number: string
  manufacturer: string
  quantity: number
}

/** Work on many parts that goes on in the background. */
export interface Job {
  running: boolean
  seen: boolean
  total: number
  saved: string[]
  failed: { id: string; error: string }[]
}

export type ListName = 'categories' | 'sizes' | 'locations' | 'custom_field_names' | 'led_colors'

export interface Overview {
  version: string
  /** Whether the keys, the password and the reset can be reached from here. */
  can_manage: boolean
  /** Whether the app runs on a machine of its own, for other devices. */
  is_server: boolean
  suppliers: Supplier[]
  counts: { parts: number; low: number; refill: number; library: number; projects: number }
  component_types: string[]
  diode_types: string[]
  units: { capacitance: string[]; inductance: string[] }
  matrix_types: string[]
  file_kinds: { key: FileKind; label: string }[]
  /** What the user may call the place where files are from. */
  cad_source_names: string[]
  /** Whether Settings has an address for the Find button. */
  can_find: boolean
  suggestions: Record<ListName, string[]>
  datasheet_job: Job
  cad_job: Job
}

export interface CustomField {
  name: string
  value: string
}

export interface Part {
  id: string
  description: string
  component_type: string
  category: string | null
  category_text: string
  path: string[]
  location: string | null
  quantity: number
  minimum_quantity: number | null
  is_low: boolean
  in_refill: boolean
  in_library: boolean
  /** Bought with a DigiKey list or a Mouser cart, and not imported yet. */
  on_order: { quantity: number; supplier: SupplierKey; ordered_at: string } | null
  /** Sorts parts by type and value. */
  value_key: string
  datasheet_url: string | null
  has_datasheet: boolean
  /** The files of the source in use. */
  cad: Partial<Record<FileKind, string>>
  cad_sources: CadSource[]
  specs: [string, string][]
  custom_fields: CustomField[]
  search_urls: Record<SupplierKey | 'componentsearch', string>
  tags: string[]
  is_favorite: boolean
  needs_review: boolean
}

export interface ListedPart extends Part {
  cells: [string, string | number][]
}

export interface CategoryNode {
  label: string
  group: string
  count: number
  is_selected: boolean
  is_open: boolean
  children: CategoryNode[]
}

export interface PartList {
  parts: ListedPart[]
  columns: string[]
  tree: CategoryNode[]
  total: number
  filters: [string, string][]
  errors: string[]
  /** A search that finds something, when this one has a typing mistake. */
  suggestion: string
}

export type RawForm = Record<string, string | CustomField[] | null | undefined>

export interface StockChange {
  id: number
  changed_at: string
  delta: number
  quantity: number
  reason: 'added' | 'step' | 'change' | 'edit' | 'order' | 'build' | 'agent' | 'undo' | 'import' | 'earlier'
  note: string
  is_undone: boolean
  can_undo: boolean
}

export interface Substitute extends Part {
  /** The specifications that one of the two parts does not have, so that they could not be compared. */
  unchecked: string[]
}

export interface PartDetails {
  part: Part
  /** The latest ones, newest first. */
  changes: StockChange[]
  /** What can replace the part while it is out of stock or below its minimum, best first. */
  substitutes: Substitute[]
  projects: PartProject[]
  form: RawForm
  /** Photos and other files of the part. */
  files: ProjectFile[]
}

export type ProjectStatus = 'idea' | 'building' | 'done'

/** A project that uses a part, with how many of it one unit needs. */
export interface PartProject {
  id: number
  name: string
  status: ProjectStatus
  quantity: number
}

export interface ProjectSummary {
  id: number
  name: string
  description: string
  status: ProjectStatus
  changed_at: string
  parts: number
  /** For how many units the stock is enough. Nothing for a project without parts. */
  buildable: number | null
  /** How many units were built. */
  built: number
  /** The photo on its card. */
  cover: number | null
}

export interface ProjectList {
  projects: ProjectSummary[]
  deleted: { id: number; name: string; deleted_at: string }[]
}

export interface ProjectLink {
  title: string
  url: string
}

export interface ProjectLine {
  id: number
  /** Nothing for a part that is not in the inventory, and for a project. */
  component: Part | null
  /** Another project that is used as a part. */
  module: { id: number; name: string } | null
  /** The parts of that project, also those of projects inside it. */
  parts: ProjectLine[]
  part_number: string
  description: string
  note: string
  /** For one unit. */
  quantity: number
  /** For as many units as asked for. */
  needed: number
  /** For a project: how many of its parts are short. */
  missing: number
  /** Parts that can replace it, with enough in stock for the whole line. */
  substitutes: Substitute[]
}

export interface ProjectFile {
  id: number
  filename: string
  size: number
  is_photo: boolean
}

export interface ProjectBuild {
  id: number
  built_at: string
  units: number
  note: string
  is_undone: boolean
  parts: { part_number: string; quantity: number }[]
}

export interface ProjectDetails {
  project: ProjectSummary & { notes: string; links: ProjectLink[] }
  units: number
  lines: ProjectLine[]
  files: ProjectFile[]
  /** Newest first. */
  builds: ProjectBuild[]
}

/** One line of a pasted list, with the parts of the inventory it can mean. */
export interface ReadPart {
  part_number: string
  description: string
  note: string
  quantity: number
  matches: { id: string; description: string; quantity: number }[]
  is_exact: boolean
}

export interface Lookup {
  existing: Part | null
  form: RawForm | null
}

export interface PartFiles {
  cad: Partial<Record<FileKind, string>>
  cad_sources: CadSource[]
  datasheet_url: string | null
  has_datasheet: boolean
}

export interface FilesReply {
  message: string
  files: PartFiles
}

export interface FetchReply {
  /** What each website had. 'added' leaves out the sources that were the same before. */
  sites: { name: string; found: string[]; added: string[]; problem: string }[]
  files: PartFiles
}

export interface DeletedPart {
  id: number
  component_id: string
  description: string
  deleted_at: string
}

export interface MatrixCell {
  parts: Part[]
  total: number
  is_low: boolean
  new_part: Record<string, string>
}

export interface Matrix {
  type: string
  columns_by: string
  column_choices: { key: string; label: string }[]
  column_label: string
  value_label: string
  columns: string[]
  rows: { label: string; cells: MatrixCell[] }[]
}

/** Who filled something in, and where in the datasheet it is. Without an agent it was the user. */
export interface Origin {
  agent: string
  source: string
  page: number | null
  is_checked: boolean
}

export interface DatasheetValue extends Origin {
  name: string
  label: string
  text: string
  /** The way it is typed into a calculator. */
  input: string
}

export interface PartKind {
  key: string
  label: string
  /** What to know before filling them in. Projects have none. */
  note?: string
  fields: {
    name: string
    label: string
    example: string
    hint: string
    choices: { value: string; label: string }[]
    /** What it is, in plain words. */
    meaning?: string
    uses?: ValueUse[]
  }[]
}

/** What a feature does with a datasheet value. */
export interface ValueUse {
  feature: string
  title: string
  is_required: boolean
  text: string
}

/** Whether a part has what a feature needs from it. */
export interface Readiness {
  feature: string
  title: string
  is_ready: boolean
  text: string
  /** Where that is filled in. */
  go: 'values' | 'profile' | 'files'
}

/** A part that another one needs around it, with the parts in stock that suit it, best first. */
export interface Companion extends Origin {
  id: number
  type: string
  text: string
  purpose: string
  /** How to choose or size it, when the datasheet leaves that to the design. */
  note: string
  /** For one piece of the part it goes with. */
  quantity: number
  needed: number
  /** How many the best choice is short of. */
  missing: number
  choices: Substitute[]
  /** Finds it at a supplier. */
  search: Record<string, string> | null
  form: Record<string, string>
}

export interface PartData {
  /** Nothing if the app cannot tell. */
  kind: string
  kinds: PartKind[]
  values: DatasheetValue[]
  readiness: Readiness[]
  /** What the description says, while there are no values. */
  suggested: Record<string, string>
  companions: Companion[]
}

/** What a project gives when another one uses it as a power source. */
export interface ProjectValues {
  kind: string
  kinds: PartKind[]
  values: Pick<DatasheetValue, 'name' | 'label' | 'text' | 'input'>[]
  /** What its own power budget says, while there are no values. */
  suggested: Record<string, string>
  /** What it still needs to make a rail. */
  missing: string[]
  used_in: string[]
}

/** A part that a calculator can start from. */
export interface UsablePart {
  part: Part
  calculator: CalculatorKind | ''
  /** What the calculator takes over from it. */
  fill: Record<string, string>
  values: DatasheetValue[]
  companions: number
}

export type CalculatorKind = 'divider' | 'led' | 'filter' | 'feedback' | 'crystal'

/** One place in a circuit: a single part, or two resistors that take its place. */
export interface Branch {
  name: string
  text: string
  join: '' | 'series' | 'parallel'
  pieces: {
    text: string
    /** What the resistor has to take. Capacitors have none. */
    power: string | null
    /** Whether the part that comes first has no power rating to compare. */
    is_unchecked: boolean
    /** The parts with this value that can be used, best first. */
    parts: Part[]
  }[]
}

export interface CalculatorResult {
  output: string
  /** The output as a number, in volts, amperes, hertz or farads. */
  value: number
  /** In percent of what was asked for. */
  error: number
  /** The lowest and highest output with the tolerances of the parts, if all are known. */
  range: [string, string] | null
  value_range: [number, number] | null
  details: [string, string][]
  branches: Branch[]
}

export interface Calculation {
  errors: string[]
  /** The output that was asked for, or nothing if an entry is wrong. */
  target: number | null
  results: CalculatorResult[]
  /** Why there is nothing to choose from. */
  problem: string
  /** What standard values would give, if that is closer. */
  better: {
    error: number
    output: string
    /** `power` is what a resistor has to take, if that is much. `search` finds a value that is not in stock at a supplier. */
    values: { name: string; text: string; power: string | null; search: Record<string, string> | null }[]
  } | null
  /** The sizes of the resistors in stock, or of the capacitors for a crystal. */
  sizes: string[]
  /** What the chosen part cannot take. */
  warnings: string[]
  /** When one value is worked out from the others: which, and what it is. */
  solve?: string
  solved?: { label: string; text: string; value: number } | null
  /** What the whole circuit gives, such as the output voltage, as text and in volts, amperes, hertz or farads. */
  outcome?: string
  outcome_value?: number | null
  /** The value of each part in the drawing, such as R1. */
  places?: Record<string, string>
  details?: [string, string][]
  /** For a part that is worked out: the nearest values in stock, best first, and a standard one to buy if closer. */
  choices?: SolvedChoice[]
}

export interface SolvedChoice {
  text: string
  value: number
  output: string
  /** In percent of what the circuit should give. */
  error: number
  power: string | null
  is_stock: boolean
  /** Whether every piece in stock has too low a power rating. */
  is_too_weak: boolean
  is_unchecked: boolean
  parts: Part[]
  search: Record<string, string> | null
}

export interface CatalogResult {
  part_number: string
  manufacturer: string
  description: string
  component_type: string
  url: string
  available: number
  datasheet_url: string
  supplier_number: string
  price: string
  minimum: number
  unconfirmed: string[]
  known: string | null
  on_list: boolean
}

export interface Catalog {
  title: string
  kind: string
  categories: { key: string; label: string }[]
  category: string
  sorts: { key: string; label: string }[]
  sort: string
  results: CatalogResult[]
  count: number
  missing: string[]
}

export interface RefillItem {
  id: number
  part_number: string
  description: string
  quantity: number
  supplier: string
  component: Part | null
}

export interface RefillList {
  items: RefillItem[]
  list_name: string
  site_name: string
  currency: string
  max_quantity: number
}

export interface Offer {
  note: string
  url: string
  unit?: string
  total?: string
  packaging?: string
}

export interface RefillPrices {
  problem: string
  can_compare: boolean
  rows: { id: number; supplier: SupplierKey | ''; offers: Partial<Record<SupplierKey, Offer>> }[]
  suppliers: Partial<
    Record<SupplierKey, { currency: string; total: string; priced: number; chosen: number; chosen_total: string }>
  >
}

/** Like on the refill list, but each row is a part, by its ID. */
export interface ComparedPrices extends Omit<RefillPrices, 'rows'> {
  rows: { id: string; supplier: SupplierKey | ''; offers: Partial<Record<SupplierKey, Offer>> }[]
  /** The parts that cost the least, or none if that cannot be told. */
  cheapest: string[]
}

export interface CreatedReply {
  message: string
  link: { url: string; label: string }
}

export interface ReviewRow {
  line: {
    line_number: number
    ordered_quantity: number
    manufacturer: string
    manufacturer_part_number: string
    supplier_part_number: string
    product_url: string
    attribute_source: string
    sources?: { order: string; line: number; quantity: number }[]
  }
  form: RawForm
  action: 'new' | 'update' | 'skip'
  target_id: string
  matches: string[]
  /** What was imported from the same orders before, and how much is left. */
  imported: { left: number; quantity: number; imported_at: string } | null
}

export interface ImportedOrder {
  supplier_name: string
  order_number: string
  imported_at: string
  parts: { id: string; quantity: number }[]
}

export interface Review {
  rows: ReviewRow[]
  files: { name: string; lines?: number; error: string }[]
  lookup_error: string
  supplier: { key: SupplierKey; name: string; is_shop: boolean; is_ready: boolean }
  targets: { id: string; description: string; component_type: string; quantity: number }[]
}

export interface Choice {
  value: string
  parts: number
}

export interface ChoiceNode extends Choice {
  label: string
  children: ChoiceNode[]
}

export interface ChoiceList {
  name: ListName
  title: string
  noun: string
  required: boolean
  lists: { name: ListName; title: string; count: number }[]
  tree: ChoiceNode[]
  groups: { title: string; choices: Choice[] }[]
  max_length: number
}

export interface Backup {
  name: string
  reason: 'before-upgrade' | 'before-restore' | 'before-import'
  saved_at: string
  size: number
}

/** An AI agent that may use the inventory. */
export interface Agent {
  id: number
  name: string
  can_change_stock: boolean
  created_at: string
  used_at: string | null
}

export interface Settings {
  digikey: {
    is_on: boolean
    client_id: string
    callback: string
    account_id: string
    is_signed_in: boolean
    site: string
    sites: { key: string; name: string; currency: string }[]
  }
  mouser: { is_on: boolean; has_search_key: boolean; has_order_key: boolean }
  lcsc: { is_on: boolean }
  network: {
    is_on: boolean
    urls: string[]
    /** The address it listens on, or nothing for all of them. */
    address: string
    /** The ranges of devices that may connect, or nothing for any. */
    clients: string
    /** Why other devices cannot connect although it is on. */
    problem: string
    own: { address: string; range: string; name: string }[]
  }
  find: { url: string }
  data_folder: string
  copied_from: string
  reset_word: string
}
