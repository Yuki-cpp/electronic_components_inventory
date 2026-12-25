declare module 'occt-import-js' {
  type Color = [number, number, number]

  export interface StepResult {
    success: boolean
    meshes?: {
      color?: Color
      brep_faces: { first: number; last: number; color: Color | null }[]
      attributes: { position: { array: number[] }; normal?: { array: number[] } }
      index: { array: number[] }
    }[]
  }

  export default function openCascade(options: {
    wasmBinary: ArrayBuffer
    print: () => void
    printErr: () => void
  }): Promise<{ ReadStepFile: (content: Uint8Array, options: Record<string, string | number>) => StepResult }>
}
