/** Keeps 3D models that stand beside each other at the same scale, and turns them together. */
import { Vector3 } from 'three'

export interface LinkedView {
  /** The radius of what it shows, in millimeters. */
  size: number
  /** Looks from a direction, with room for something of the given radius. */
  show: (direction: Vector3, shown: number) => void
}

export class ViewLink {
  private views = new Set<LinkedView>()
  private direction = new Vector3(-0.6, -1, 0.8)
  private isSameScale: boolean

  constructor(isSameScale: boolean) {
    this.isSameScale = isSameScale
  }

  join(view: LinkedView) {
    this.views.add(view)
    this.update()
  }

  leave(view: LinkedView) {
    this.views.delete(view)
    this.update()
  }

  /** The user has turned one of them. */
  turn(by: LinkedView, direction: Vector3) {
    this.direction = direction
    this.update(by)
  }

  setSameScale(isSameScale: boolean) {
    this.isSameScale = isSameScale
    this.update()
  }

  private update(except?: LinkedView) {
    const largest = Math.max(...[...this.views].map(({ size }) => size))
    for (const view of this.views) {
      if (view !== except) view.show(this.direction, this.isSameScale ? largest : view.size)
    }
  }
}
