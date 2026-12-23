import './style.css'
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { connectMqtt, loadConfig } from './mqtt.js'

// ---------------------------------------------------------------- config
// Sensor coordinates: metres from one floor corner, x 0..5 and y 0..4.
// Three.js puts the room centre at the origin, so sensor y becomes world z.
const ROOM = { width: 5, depth: 4, height: 2.5 }
const SIM_INTERVAL_MS = 1500

const { clamp, damp, lerp } = THREE.MathUtils

// ---------------------------------------------------------------- scene
const app = document.querySelector('#app')
app.innerHTML = `
  <aside id="hud">
    <h1>Wi-Fi sensing twin <span id="source"></span></h1>
    <ul id="people"></ul>
    <code id="last-event">waiting for events</code>
  </aside>`
const peopleEl = app.querySelector('#people')
const lastEventEl = app.querySelector('#last-event')
const sourceEl = app.querySelector('#source')

const renderer = new THREE.WebGLRenderer({ antialias: true })
renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
renderer.shadowMap.enabled = true
app.prepend(renderer.domElement)

const scene = new THREE.Scene()
scene.background = new THREE.Color('#10151d')

const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 100)
camera.position.set(4.2, 4, 5.2)

const controls = new OrbitControls(camera, renderer.domElement)
controls.target.set(0, 0.8, 0)
controls.enableDamping = true
controls.minDistance = 2
controls.maxDistance = 15
controls.maxPolarAngle = Math.PI / 2 - 0.03 // stay above the floor

scene.add(new THREE.HemisphereLight('#dfeaff', '#39404d', 1.6))
const sun = new THREE.DirectionalLight('#ffffff', 2)
sun.position.set(2, 6, 3)
sun.castShadow = true
sun.shadow.mapSize.set(2048, 2048)
Object.assign(sun.shadow.camera, { left: -4, right: 4, top: 4, bottom: -4 })
sun.shadow.normalBias = 0.02
scene.add(sun)

function buildRoom() {
  const { width, depth, height } = ROOM

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(width, depth),
    new THREE.MeshStandardMaterial({ color: '#3a4352', roughness: 0.9 }),
  )
  floor.rotation.x = -Math.PI / 2
  floor.receiveShadow = true
  scene.add(floor)

  // 1 m floor grid, measured from the sensor origin corner.
  const points = []
  for (let x = 0; x <= width; x++) points.push(toWorld(x, 0), toWorld(x, depth))
  for (let y = 0; y <= depth; y++) points.push(toWorld(0, y), toWorld(width, y))
  const grid = new THREE.LineSegments(
    new THREE.BufferGeometry().setFromPoints(points),
    new THREE.LineBasicMaterial({ color: '#566277' }),
  )
  grid.position.y = 0.004
  scene.add(grid)

  const wallMaterial = new THREE.MeshStandardMaterial({
    color: '#8fb8e8',
    transparent: true,
    opacity: 0.14,
    side: THREE.DoubleSide,
    depthWrite: false,
  })
  const addWall = (length, x, z, rotationY) => {
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(length, height), wallMaterial)
    wall.position.set(x, height / 2, z)
    wall.rotation.y = rotationY
    scene.add(wall)
  }
  addWall(width, 0, -depth / 2, 0)
  addWall(width, 0, depth / 2, 0)
  addWall(depth, -width / 2, 0, Math.PI / 2)
  addWall(depth, width / 2, 0, Math.PI / 2)

  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.BoxGeometry(width, height, depth)),
    new THREE.LineBasicMaterial({ color: '#8fb8e8', transparent: true, opacity: 0.5 }),
  )
  edges.position.y = height / 2
  scene.add(edges)
}

function toWorld(x, y) {
  return new THREE.Vector3(x - ROOM.width / 2, 0, y - ROOM.depth / 2)
}

// ---------------------------------------------------------------- avatar
const HIP_HEIGHT = 0.85
const SEAT_HEIGHT = 0.53
const FADE_SECONDS = 1.2
const PERSON_COLORS = ['#4da3ff', '#5fd38d', '#ffb454', '#c792ea', '#4dd0c8']
const ALERT_COLOR = new THREE.Color('#ff4040')
let colorIndex = 0

// Geometry is shared by every avatar. Limbs hang down from their joint.
const limb = (radius, length) =>
  new THREE.CapsuleGeometry(radius, length - radius * 2, 6, 12).translate(0, -length / 2, 0)
const GEO = {
  head: new THREE.SphereGeometry(0.13, 24, 16),
  torso: new THREE.CapsuleGeometry(0.17, 0.28, 8, 16),
  arm: limb(0.05, 0.58),
  thigh: limb(0.08, 0.45),
  shin: limb(0.065, 0.45),
  seat: new THREE.CylinderGeometry(0.22, 0.22, 0.05, 24),
  ring: new THREE.RingGeometry(0.4, 0.46, 48),
}

class Person {
  constructor(id, position) {
    this.id = id
    this.status = 'enter'
    this.target = position.clone()
    this.speed = 0
    this.maxSpeed = 1
    this.heading = Math.atan2(-position.x, -position.z) // face the room centre
    this.stride = 0
    this.opacity = 0
    this.pose = { walk: 0, sit: 0, fall: 0, seatWanted: 0 } // each blends 0..1

    this.color = new THREE.Color(PERSON_COLORS[colorIndex++ % PERSON_COLORS.length])
    this.bodyMat = new THREE.MeshStandardMaterial({ color: this.color, transparent: true })
    this.skinMat = new THREE.MeshStandardMaterial({ color: '#f0c8a4', transparent: true })
    this.legMat = new THREE.MeshStandardMaterial({ color: '#2c3648', transparent: true })
    this.ringMat = new THREE.MeshBasicMaterial({
      color: ALERT_COLOR, transparent: true, depthWrite: false,
    })

    // root (floor position, heading) > body (tips over in a fall) > hips > limbs
    this.root = new THREE.Group()
    this.root.position.copy(position)
    this.body = new THREE.Group()
    this.hips = new THREE.Group()
    this.root.add(this.body)
    this.body.add(this.hips)

    this.mesh(GEO.torso, this.bodyMat, this.hips).position.y = 0.3
    this.mesh(GEO.head, this.skinMat, this.hips).position.y = 0.77

    const makeLeg = (x) => {
      const hip = new THREE.Group()
      hip.position.x = x
      this.hips.add(hip)
      this.mesh(GEO.thigh, this.legMat, hip)
      const knee = new THREE.Group()
      knee.position.y = -0.42
      hip.add(knee)
      this.mesh(GEO.shin, this.legMat, knee)
      return { hip, knee }
    }
    const makeArm = (x) => {
      const shoulder = new THREE.Group()
      shoulder.position.set(x, 0.5, 0)
      this.hips.add(shoulder)
      this.mesh(GEO.arm, this.bodyMat, shoulder)
      return shoulder
    }
    this.legs = [makeLeg(-0.1), makeLeg(0.1)]
    this.arms = [makeArm(-0.22), makeArm(0.22)]

    this.seat = this.mesh(GEO.seat, this.legMat, this.root)
    this.seat.position.y = SEAT_HEIGHT - 0.11
    this.ring = this.mesh(GEO.ring, this.ringMat, this.root)
    this.ring.rotation.x = -Math.PI / 2
    this.ring.position.y = 0.012
    this.ring.castShadow = false

    scene.add(this.root)
  }

  mesh(geometry, material, parent) {
    const mesh = new THREE.Mesh(geometry, material)
    mesh.castShadow = true
    parent.add(mesh)
    return mesh
  }

  // Returns false once the avatar has faded out and can be removed.
  update(dt, time) {
    const { pose, status } = this
    const position = this.root.position

    // Keep a fallen body, which is about 1.7 m long, inside the walls.
    const reach = 0.85 * pose.fall
    const limitX = ROOM.width / 2 - 0.15 - reach * Math.abs(Math.sin(this.heading))
    const limitZ = ROOM.depth / 2 - 0.15 - reach * Math.abs(Math.cos(this.heading))
    const dx = clamp(this.target.x, -limitX, limitX) - position.x
    const dz = clamp(this.target.z, -limitZ, limitZ) - position.z
    const distance = Math.hypot(dx, dz)

    // Accelerate, then ease out near the target.
    this.speed = damp(this.speed, Math.min(this.maxSpeed, distance * 5), 8, dt)
    if (distance > 0.001) {
      const step = Math.min(distance, this.speed * dt)
      position.x += (dx / distance) * step
      position.z += (dz / distance) * step
    }

    if (distance > 0.08 && status !== 'falling') {
      const turn = Math.atan2(dx, dz) - this.heading
      const shortest = Math.atan2(Math.sin(turn), Math.cos(turn))
      this.heading += shortest * (1 - Math.exp(-8 * dt))
    }
    this.root.rotation.y = this.heading

    // Blend towards the pose for the current status. Walk to a seat first.
    const sitting = status === 'sitting' && distance < 0.15
    const walking = status !== 'falling' && !sitting
    pose.walk = damp(pose.walk, walking ? clamp(this.speed / 0.8, 0, 1) : 0, 10, dt)
    pose.sit = damp(pose.sit, sitting ? 1 : 0, 6, dt)
    pose.fall = damp(pose.fall, status === 'falling' ? 1 : 0, 6, dt)
    this.applyPose(dt, time)

    const fading = status === 'leave'
    this.opacity = clamp(this.opacity + (dt / FADE_SECONDS) * (fading ? -1 : 2), 0, 1)
    for (const material of [this.bodyMat, this.skinMat, this.legMat]) {
      material.opacity = this.opacity
    }
    return !(fading && this.opacity === 0)
  }

  applyPose(dt, time) {
    const { walk, sit, fall } = this.pose
    this.stride += this.speed * dt * 5
    const swing = Math.sin(this.stride) * 0.6 * walk

    this.hips.position.y = lerp(HIP_HEIGHT, SEAT_HEIGHT, sit) + Math.abs(swing) * 0.04
    this.legs.forEach(({ hip, knee }, i) => {
      const side = i ? -1 : 1
      hip.rotation.x = side * swing - (Math.PI / 2) * sit
      knee.rotation.x = Math.max(0, -side * swing) * 0.8 + (Math.PI / 2) * sit
    })
    this.arms.forEach((arm, i) => {
      const side = i ? -1 : 1
      arm.rotation.x = -side * swing - 0.6 * sit
      arm.rotation.z = -side * (0.12 + 0.9 * fall)
    })

    // Tip forward, sliding back so the body lies centred on its position.
    this.body.rotation.x = (Math.PI / 2) * fall
    this.body.position.set(0, 0.18 * fall, -0.85 * fall)

    this.seat.visible = sit > 0.05
    this.seat.scale.setScalar(Math.max(sit, 0.01))

    const pulse = (time * 0.8) % 1
    this.ring.visible = this.status === 'falling'
    this.ring.scale.setScalar(1 + pulse * 1.5)
    this.ringMat.opacity = 1 - pulse
    this.bodyMat.color.copy(this.color).lerp(ALERT_COLOR, fall)
  }

  dispose() {
    scene.remove(this.root)
    for (const m of [this.bodyMat, this.skinMat, this.legMat, this.ringMat]) m.dispose()
  }
}

// ---------------------------------------------------------------- events
const EVENTS = new Set(['enter', 'walking', 'sitting', 'falling', 'leave'])
const people = new Map()

function removePerson(id) {
  people.get(id)?.dispose()
  people.delete(id)
}

/**
 * Single entry point for sensor events, from the simulator or from MQTT.
 * x and y are metres (x 0..5, y 0..4). If they are missing, the person stays
 * where they are.
 */
export function handle({ id, event, x, y }) {
  if (id == null || !EVENTS.has(event)) {
    console.warn('Ignoring event:', { id, event, x, y })
    return
  }
  const key = String(id)
  lastEventEl.textContent = JSON.stringify({ id, event, x, y })

  const hasPosition = Number.isFinite(x) && Number.isFinite(y)
  const position = hasPosition
    ? toWorld(clamp(x, 0, ROOM.width), clamp(y, 0, ROOM.depth))
    : null

  // Someone who comes back while still fading out starts again.
  if (people.get(key)?.status === 'leave' && event !== 'leave') removePerson(key)

  let person = people.get(key)
  if (!person) {
    if (event === 'leave') return
    // Also covers a missed "enter" message.
    person = new Person(key, position ?? toWorld(ROOM.width / 2, ROOM.depth / 2))
    people.set(key, person)
  }

  person.status = event
  if (position) {
    person.target.copy(position)
    // Fast enough to arrive before the next event.
    person.maxSpeed = Math.max(0.8, person.root.position.distanceTo(position) / 1.1)
  }
  renderPeople()
}

function renderPeople() {
  if (!people.size) {
    peopleEl.innerHTML = '<li>Room empty</li>'
    return
  }
  peopleEl.replaceChildren(
    ...[...people.values()].map((person) => {
      const item = document.createElement('li')
      item.className = person.status
      item.style.setProperty('--dot', `#${person.color.getHexString()}`)
      item.textContent = `${person.id}: ${person.status}`
      return item
    }),
  )
}

// Lets you test from the browser console: handle({ id: 'p2', event: 'enter', x: 1, y: 1 })
window.handle = handle

// ---------------------------------------------------------------- simulator
// Loops through a fixed scenario. Returns a function that stops it.
function startSimulator() {
  const scenario = [
    { id: 'p1', event: 'enter', x: 0.4, y: 2.0 },
    { id: 'p1', event: 'walking', x: 1.5, y: 1.3 },
    { id: 'p1', event: 'walking', x: 2.8, y: 1.0 },
    { id: 'p1', event: 'sitting', x: 3.8, y: 1.2 },
    { id: 'p1', event: 'sitting', x: 3.8, y: 1.2 },
    { id: 'p1', event: 'walking', x: 3.3, y: 2.4 },
    { id: 'p1', event: 'walking', x: 2.3, y: 2.9 },
    { id: 'p1', event: 'falling', x: 2.0, y: 2.8 },
    { id: 'p1', event: 'falling', x: 2.0, y: 2.8 },
    { id: 'p1', event: 'walking', x: 1.3, y: 2.3 },
    { id: 'p1', event: 'leave', x: 0.3, y: 2.0 },
  ]
  let step = 0
  const tick = () => handle({ ...scenario[step++ % scenario.length] })
  tick()
  const timer = setInterval(tick, SIM_INTERVAL_MS)
  return () => clearInterval(timer)
}

// ---------------------------------------------------------------- event source
// Settings are in public/mqtt.json. With source "auto" the simulator runs until
// the first valid message arrives from the ESP32, then live data takes over.
async function startSource() {
  const config = await loadConfig()
  let stopSimulator = config.source === 'mqtt' ? null : startSimulator()
  let connected = false

  const showSource = () => {
    const mode = stopSimulator ? 'simulated' : 'live'
    const broker = connected ? 'broker connected' : 'no broker'
    sourceEl.textContent = config.source === 'simulator' ? mode : `${mode}, ${broker}`
  }
  showSource()
  if (config.source === 'simulator') return

  connectMqtt(config, {
    onStatus(isConnected) {
      connected = isConnected
      showSource()
    },
    onEvent(message) {
      if (stopSimulator && message.id != null && EVENTS.has(message.event)) {
        stopSimulator()
        stopSimulator = null
        for (const id of [...people.keys()]) removePerson(id)
        renderPeople()
        showSource()
      }
      handle(message)
    },
  })
}

// ---------------------------------------------------------------- main loop
function resize() {
  const { clientWidth, clientHeight } = app
  renderer.setSize(clientWidth, clientHeight)
  camera.aspect = clientWidth / clientHeight
  camera.updateProjectionMatrix()
}
addEventListener('resize', resize)

let lastTime = 0
function animate(ms) {
  const time = ms / 1000
  const dt = clamp(time - lastTime, 0, 0.1) // avoid a jump after a hidden tab
  lastTime = time

  for (const [id, person] of people) {
    if (!person.update(dt, time)) {
      removePerson(id)
      renderPeople()
    }
  }
  controls.update()
  renderer.render(scene, camera)
}

buildRoom()
resize()
renderPeople()
renderer.setAnimationLoop(animate)
startSource()
