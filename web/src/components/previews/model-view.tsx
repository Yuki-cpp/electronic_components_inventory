/** A 3D model that can be turned. It only draws when something changes, so it costs nothing while it is just there. */
import { useEffect, useRef, useState } from 'react'
import {
  AmbientLight,
  Box3,
  BufferAttribute,
  BufferGeometry,
  Color,
  DirectionalLight,
  DoubleSide,
  Group,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  Sphere,
  Vector3,
  WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

import { Problem } from '@/components/common'
import type { LoadedModel } from '@/lib/model'

const NO_COLOR = [0.35, 0.35, 0.37]

function build({ positions, normals, groups, standsOnY }: LoadedModel) {
  const corners = new BufferAttribute(positions, 3)
  const directions = new BufferAttribute(normals, 3)
  const solid = new Group()
  for (const { color, index } of groups) {
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', corners)
    geometry.setAttribute('normal', directions)
    geometry.setIndex(new BufferAttribute(index, 1))
    const [red, green, blue] = color ?? NO_COLOR
    const material = new MeshStandardMaterial({ color: new Color(red, green, blue), roughness: 0.6, metalness: 0.1, side: DoubleSide })
    solid.add(new Mesh(geometry, material))
  }
  // KiCad's models stand on Z.
  if (standsOnY) solid.rotation.x = Math.PI / 2
  return solid
}

function show(canvas: HTMLCanvasElement, model: LoadedModel, isLarge: boolean) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true })
  const scene = new Scene()
  const solid = build(model)
  scene.add(solid)
  const { center, radius } = new Box3().setFromObject(solid).getBoundingSphere(new Sphere())
  const size = radius || 1

  const camera = new PerspectiveCamera(30, 1, size / 100, size * 100)
  camera.up.set(0, 0, 1)
  camera.position.copy(new Vector3(-0.6, -1, 0.8).normalize().multiplyScalar(size * 3.9).add(center))
  // The lights move with the viewer, so that no side is ever black.
  const light = new DirectionalLight(0xffffff, 2.6)
  light.position.set(-size, size * 2, size)
  light.target.position.set(0, 0, -size * 4)
  camera.add(light, light.target)
  scene.add(camera, new AmbientLight(0xffffff, 1.4))

  const draw = () => renderer.render(scene, camera)
  const controls = new OrbitControls(camera, canvas)
  controls.target.copy(center)
  controls.minDistance = size * 1.2
  controls.maxDistance = size * 20
  // In the small picture, the wheel and swiping up or down still scroll the details.
  controls.enableZoom = isLarge
  controls.enablePan = isLarge
  if (!isLarge) canvas.style.touchAction = 'pan-y'
  controls.addEventListener('change', draw)
  controls.update()

  const resize = () => {
    const { clientWidth: width, clientHeight: height } = canvas
    if (!width || !height) return
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.setSize(width, height, false)
    camera.aspect = width / height
    camera.zoom = Math.min(1, camera.aspect)
    camera.updateProjectionMatrix()
    draw()
  }
  const observer = new ResizeObserver(resize)
  observer.observe(canvas)
  resize()

  return () => {
    observer.disconnect()
    controls.dispose()
    for (const mesh of solid.children as Mesh<BufferGeometry, MeshStandardMaterial>[]) {
      mesh.geometry.dispose()
      mesh.material.dispose()
    }
    renderer.dispose()
    // Browsers only allow a few of these at a time.
    renderer.forceContextLoss()
  }
}

export default function ModelView({ model, label, isLarge = false }: { model: LoadedModel; label: string; isLarge?: boolean }) {
  const holder = useRef<HTMLDivElement>(null)
  const [hasFailed, setHasFailed] = useState(false)
  useEffect(() => {
    // A canvas that has been given back cannot be used again, so each time gets its own.
    const canvas = document.createElement('canvas')
    canvas.className = 'size-full cursor-grab active:cursor-grabbing'
    canvas.setAttribute('role', 'img')
    canvas.setAttribute('aria-label', label)
    holder.current!.append(canvas)
    let stop = () => {}
    try {
      stop = show(canvas, model, isLarge)
    } catch {
      setHasFailed(true)
    }
    return () => {
      stop()
      canvas.remove()
    }
  }, [model, label, isLarge])
  return (
    <div ref={holder} className="size-full">
      {hasFailed && <Problem error={['This browser cannot show 3D graphics.']} />}
    </div>
  )
}
