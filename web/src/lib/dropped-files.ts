const USABLE = /\.(kicad_sym|kicad_mod|step|stp|zip)$/i

/** Returns the files in a folder that the app can use, including those in its subfolders. */
async function readFolder(folder: FileSystemDirectoryEntry): Promise<File[]> {
  const reader = folder.createReader()
  const entries: FileSystemEntry[] = []
  // readEntries returns the contents in batches, and an empty batch at the end.
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject))
    if (!batch.length) break
    entries.push(...batch)
  }
  const files: File[] = []
  for (const entry of entries) {
    if (entry.isDirectory) files.push(...(await readFolder(entry as FileSystemDirectoryEntry)))
    else if (USABLE.test(entry.name)) {
      files.push(await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject)))
    }
  }
  return files
}

/** Returns the dropped files, also from inside folders. */
export async function readDrop(transfer: DataTransfer): Promise<File[]> {
  // The browser empties the transfer after the event, so collect everything before waiting.
  const dropped = [...transfer.items]
    .filter((item) => item.kind === 'file')
    .map((item) => ({ entry: item.webkitGetAsEntry?.(), file: item.getAsFile() }))
  const files: File[] = []
  for (const { entry, file } of dropped) {
    if (entry?.isDirectory) files.push(...(await readFolder(entry as FileSystemDirectoryEntry)))
    else if (file) files.push(file)
  }
  return files
}
