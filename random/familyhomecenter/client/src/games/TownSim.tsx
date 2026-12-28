import { useEffect, useRef, useCallback } from 'react';
import * as THREE from 'three';

// ── constants ───────────────────────────────────────────────
const GRID = 20;         // NxN city blocks (large town)
const BLOCK = 40;        // meters per block
const ROAD_W = 8;        // road width
const SIDEWALK = 1.5;
const LANE = ROAD_W / 2;
const TOWN_SIZE = GRID * BLOCK;

const TRUCK_LEN = 4.5;
const TRUCK_W = 2;
const TRUCK_H = 2.8;
const MAX_SPEED = 22;    // m/s (~50mph)
const ACCEL = 8;
const BRAKE = 14;
const STEER_RATE = 2.2;
const FRICTION = 3;

const LIGHT_CYCLE = 12;  // seconds per green phase
const YELLOW_TIME = 2;

interface Keys { w: boolean; s: boolean; a: boolean; d: boolean; space: boolean; c: boolean; }

// ── building generation ─────────────────────────────────────
interface Building {
  x: number; z: number;
  w: number; d: number; h: number;
  color: number;
  roofColor: number;
  hasAwning: boolean;
}

function seededRng(seed: number) {
  let s = seed;
  return () => { s = (s * 1664525 + 1013904223) | 0; return (s >>> 0) / 4294967296; };
}

function generateBuildings(): Building[] {
  const rand = seededRng(42);
  const buildings: Building[] = [];
  const colors = [0xcc8866, 0xaa7755, 0x998877, 0xbbaa88, 0xddbb99, 0xee9966,
    0x887766, 0xccaa77, 0x99bbaa, 0xaabb99, 0xbb8888, 0x88aacc,
    0xddccaa, 0xccbbcc, 0x77aa88, 0xaacc99];
  const roofColors = [0x664433, 0x553322, 0x776655, 0x445544, 0x554444, 0x334455];

  for (let bx = 0; bx < GRID; bx++) {
    for (let bz = 0; bz < GRID; bz++) {
      const blockX = bx * BLOCK + ROAD_W / 2 + SIDEWALK;
      const blockZ = bz * BLOCK + ROAD_W / 2 + SIDEWALK;
      const inner = BLOCK - ROAD_W - SIDEWALK * 2;

      // place 2-5 buildings per block
      const count = 2 + Math.floor(rand() * 4);
      const placed: Array<{ x: number; z: number; w: number; d: number }> = [];

      for (let i = 0; i < count; i++) {
        const w = 4 + rand() * 8;
        const d = 4 + rand() * 8;
        const h = 4 + rand() * 20;

        // try to place without overlapping
        let px = 0, pz = 0, ok = false;
        for (let attempt = 0; attempt < 15; attempt++) {
          px = blockX + rand() * (inner - w);
          pz = blockZ + rand() * (inner - d);
          ok = true;
          for (const p of placed) {
            if (px < p.x + p.w + 1 && px + w > p.x - 1 && pz < p.z + p.d + 1 && pz + d > p.z - 1) {
              ok = false; break;
            }
          }
          if (ok) break;
        }
        if (!ok) continue;
        placed.push({ x: px, z: pz, w, d });

        buildings.push({
          x: px, z: pz, w, d, h,
          color: colors[Math.floor(rand() * colors.length)],
          roofColor: roofColors[Math.floor(rand() * roofColors.length)],
          hasAwning: rand() < 0.4,
        });
      }
    }
  }
  return buildings;
}

// ── traffic light state ─────────────────────────────────────
interface TrafficLight {
  x: number; z: number;
  nsGreen: boolean; // true=NS green, false=EW green
  timer: number;
  yellow: boolean;
}

function generateTrafficLights(): TrafficLight[] {
  const lights: TrafficLight[] = [];
  const rand = seededRng(99);
  for (let bx = 1; bx < GRID; bx++) {
    for (let bz = 1; bz < GRID; bz++) {
      lights.push({
        x: bx * BLOCK, z: bz * BLOCK,
        nsGreen: rand() < 0.5,
        timer: rand() * LIGHT_CYCLE,
        yellow: false,
      });
    }
  }
  return lights;
}

// ── AI car ──────────────────────────────────────────────────
export type PlayerCarType = 'sedan' | 'suv' | 'truck' | 'sports' | 'van';
type CarType = PlayerCarType;
interface AICar {
  x: number; z: number;
  angle: number;
  speed: number;
  targetSpeed: number;
  color: number;
  mesh?: THREE.Group;
  turnTimer: number;
  direction: 'n' | 's' | 'e' | 'w';
  carType: CarType;
  damage: number;        // 0-1
  turning: boolean;
  turnTarget: 'n' | 's' | 'e' | 'w';
  turnProgress: number;
  turnCenterX: number;
  turnCenterZ: number;
  currentRoad: number;   // which road index they're on
  blinkerLeft: boolean;
  blinkerRight: boolean;
  onHighway: boolean;
}

const CAR_COUNT = 60;

function generateAICars(): AICar[] {
  const rand = seededRng(777);
  const carColors = [0x3366cc, 0xcc3333, 0x33aa33, 0xffaa00, 0x8833aa, 0x33aaaa,
    0xaa6633, 0xeeeeee, 0x222222, 0x996644, 0x4488aa, 0xcc6688,
    0x44cc44, 0xddaa33, 0x7744aa, 0x44aaaa];
  const types: CarType[] = ['sedan', 'sedan', 'sedan', 'suv', 'suv', 'truck', 'sports', 'van'];
  const cars: AICar[] = [];
  const dirs: AICar['direction'][] = ['n', 's', 'e', 'w'];

  for (let i = 0; i < CAR_COUNT; i++) {
    const dir = dirs[Math.floor(rand() * 4)];
    let x: number, z: number;
    let road: number;
    if (dir === 'n' || dir === 's') {
      road = 1 + Math.floor(rand() * (GRID - 1));
      x = road * BLOCK + (dir === 'n' ? -LANE / 2 : LANE / 2);
      z = rand() * TOWN_SIZE;
    } else {
      road = 1 + Math.floor(rand() * (GRID - 1));
      z = road * BLOCK + (dir === 'e' ? LANE / 2 : -LANE / 2);
      x = rand() * TOWN_SIZE;
    }
    cars.push({
      x, z, angle: 0, speed: 6 + rand() * 6, targetSpeed: 7 + rand() * 5,
      color: carColors[Math.floor(rand() * carColors.length)],
      turnTimer: 8 + rand() * 15, direction: dir,
      carType: types[Math.floor(rand() * types.length)],
      damage: 0, turning: false, turnTarget: dir, turnProgress: 0,
      turnCenterX: 0, turnCenterZ: 0, currentRoad: road,
      blinkerLeft: false, blinkerRight: false, onHighway: false,
    });
  }

  // highway cars — faster, circle the loop
  const HWY_MARGIN_GEN = 20;
  const hwyIn = -HWY_MARGIN_GEN;
  const hwyOut = GRID * BLOCK + HWY_MARGIN_GEN;
  const hwySides: Array<{ x: number; z: number; dir: AICar['direction'] }[]> = [
    // south edge going east
    Array.from({ length: 10 }, (_, i) => ({ x: hwyIn + (hwyOut - hwyIn) * (i + 0.5) / 10, z: hwyIn - 2, dir: 'e' as const })),
    // east edge going north
    Array.from({ length: 10 }, (_, i) => ({ x: hwyOut + 2, z: hwyIn + (hwyOut - hwyIn) * (i + 0.5) / 10, dir: 'n' as const })),
    // north edge going west
    Array.from({ length: 10 }, (_, i) => ({ x: hwyIn + (hwyOut - hwyIn) * (i + 0.5) / 10, z: hwyOut + 2, dir: 'w' as const })),
    // west edge going south
    Array.from({ length: 10 }, (_, i) => ({ x: hwyIn - 2, z: hwyIn + (hwyOut - hwyIn) * (i + 0.5) / 10, dir: 's' as const })),
  ];
  for (const side of hwySides) {
    for (const sp of side) {
      const hwySpeed = 20 + rand() * 15;
      cars.push({
        x: sp.x, z: sp.z, angle: 0, speed: hwySpeed, targetSpeed: hwySpeed,
        color: carColors[Math.floor(rand() * carColors.length)],
        turnTimer: 999, direction: sp.dir,
        carType: types[Math.floor(rand() * types.length)],
        damage: 0, turning: false, turnTarget: sp.dir, turnProgress: 0,
        turnCenterX: 0, turnCenterZ: 0, currentRoad: 0,
        blinkerLeft: false, blinkerRight: false, onHighway: true,
      });
    }
  }

  return cars;
}

// ── fire event ──────────────────────────────────────────────
interface Fire {
  x: number; z: number;
  building: Building;
  active: boolean;
  timer: number;
  particles: THREE.Points | null;
  light: THREE.PointLight | null;
}

// ── street sign ─────────────────────────────────────────────
const STREET_NAMES_NS = ['Maple St', 'Oak Ave', 'Pine Rd', 'Cedar Ln', 'Elm Dr', 'Birch Way', 'Ash Blvd',
  'Willow Ln', 'Cherry Dr', 'Spruce Ave', 'Walnut St', 'Poplar Rd', 'Hickory Ct', 'Magnolia Way',
  'Redwood Blvd', 'Cypress Ln', 'Dogwood Ave', 'Holly St', 'Juniper Rd'];
const STREET_NAMES_EW = ['1st St', '2nd St', '3rd St', '4th St', '5th St', '6th St', '7th St',
  '8th St', '9th St', '10th St', '11th St', '12th St', '13th St', '14th St',
  '15th St', '16th St', '17th St', '18th St', '19th St'];

// ── main component ──────────────────────────────────────────
export function TownSim({ role, playerCar, onQuit }: { role: 'fire' | 'free'; playerCar?: PlayerCarType; onQuit: () => void }) {
  const mountRef = useRef<HTMLDivElement>(null);
  const keysRef = useRef<Keys>({ w: false, s: false, a: false, d: false, space: false, c: false });
  const cameraMode = useRef(0); // 0=chase, 1=hood, 2=top
  const hudRef = useRef<HTMLDivElement>(null);
  const minimapRef = useRef<HTMLCanvasElement>(null);

  const handleKey = useCallback((e: KeyboardEvent) => {
    const k = keysRef.current;
    const down = e.type === 'keydown';
    switch (e.key.toLowerCase()) {
      case 'w': case 'arrowup': k.w = down; break;
      case 's': case 'arrowdown': k.s = down; break;
      case 'a': case 'arrowleft': k.a = down; break;
      case 'd': case 'arrowright': k.d = down; break;
      case ' ': k.space = down; break;
      case 'c': if (down) cameraMode.current = (cameraMode.current + 1) % 3; break;
      case 'escape': if (down) onQuit(); break;
    }
    e.preventDefault();
  }, [onQuit]);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    // ── scene setup ─────────────────────────────────────────
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x6699cc);
    scene.fog = new THREE.Fog(0x6699cc, 100, 350);

    const camera = new THREE.PerspectiveCamera(60, mount.clientWidth / mount.clientHeight, 0.5, 500);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(mount.clientWidth, mount.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    mount.appendChild(renderer.domElement);

    // ── lighting ────────────────────────────────────────────
    const ambient = new THREE.AmbientLight(0xffffff, 0.5);
    scene.add(ambient);
    const sun = new THREE.DirectionalLight(0xffeedd, 1.0);
    sun.position.set(80, 120, 60);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.camera.left = -150;
    sun.shadow.camera.right = 150;
    sun.shadow.camera.top = 150;
    sun.shadow.camera.bottom = -150;
    sun.shadow.camera.far = 300;
    scene.add(sun);

    // hemisphere light for better ambient
    const hemi = new THREE.HemisphereLight(0x88aacc, 0x445533, 0.3);
    scene.add(hemi);

    // ── ground ──────────────────────────────────────────────
    const groundGeo = new THREE.PlaneGeometry(TOWN_SIZE + 40, TOWN_SIZE + 40);
    const groundMat = new THREE.MeshLambertMaterial({ color: 0x44aa44 });
    const ground = new THREE.Mesh(groundGeo, groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.position.set(TOWN_SIZE / 2, -0.01, TOWN_SIZE / 2);
    ground.receiveShadow = true;
    scene.add(ground);

    // ── roads ───────────────────────────────────────────────
    const roadMat = new THREE.MeshLambertMaterial({ color: 0x333333 });
    const sidewalkMat = new THREE.MeshLambertMaterial({ color: 0xaaaaaa });
    const lineMat = new THREE.MeshBasicMaterial({ color: 0xdddd44 });

    // NS roads
    for (let i = 1; i < GRID; i++) {
      const rx = i * BLOCK;
      // road surface
      const road = new THREE.Mesh(new THREE.BoxGeometry(ROAD_W, 0.05, TOWN_SIZE), roadMat);
      road.position.set(rx, 0.01, TOWN_SIZE / 2);
      road.receiveShadow = true;
      scene.add(road);
      // center line
      const line = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.06, TOWN_SIZE), lineMat);
      line.position.set(rx, 0.03, TOWN_SIZE / 2);
      scene.add(line);
      // sidewalks
      for (const side of [-1, 1]) {
        const sw = new THREE.Mesh(new THREE.BoxGeometry(SIDEWALK, 0.15, TOWN_SIZE), sidewalkMat);
        sw.position.set(rx + side * (ROAD_W / 2 + SIDEWALK / 2), 0.08, TOWN_SIZE / 2);
        sw.receiveShadow = true;
        scene.add(sw);
      }
    }
    // EW roads
    for (let i = 1; i < GRID; i++) {
      const rz = i * BLOCK;
      const road = new THREE.Mesh(new THREE.BoxGeometry(TOWN_SIZE, 0.05, ROAD_W), roadMat);
      road.position.set(TOWN_SIZE / 2, 0.01, rz);
      road.receiveShadow = true;
      scene.add(road);
      const line = new THREE.Mesh(new THREE.BoxGeometry(TOWN_SIZE, 0.06, 0.15), lineMat);
      line.position.set(TOWN_SIZE / 2, 0.03, rz);
      scene.add(line);
      for (const side of [-1, 1]) {
        const sw = new THREE.Mesh(new THREE.BoxGeometry(TOWN_SIZE, 0.15, SIDEWALK), sidewalkMat);
        sw.position.set(TOWN_SIZE / 2, 0.08, rz + side * (ROAD_W / 2 + SIDEWALK / 2));
        sw.receiveShadow = true;
        scene.add(sw);
      }
    }
    // intersection patches (cover gaps)
    for (let bx = 1; bx < GRID; bx++) {
      for (let bz = 1; bz < GRID; bz++) {
        const patch = new THREE.Mesh(new THREE.BoxGeometry(ROAD_W + 0.1, 0.05, ROAD_W + 0.1), roadMat);
        patch.position.set(bx * BLOCK, 0.012, bz * BLOCK);
        scene.add(patch);
      }
    }

    // ── I-265 highway loop ────────────────────────────────────
    const HWY_W = 14;          // highway width (3 lanes each way)
    const HWY_Y = 1.5;         // elevated
    const HWY_MARGIN = 20;     // distance from town edge
    const hwyMat = new THREE.MeshLambertMaterial({ color: 0x2a2a2a });
    const barrierMat = new THREE.MeshLambertMaterial({ color: 0x999999 });
    const hwyLineMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
    const hwyYellowMat = new THREE.MeshBasicMaterial({ color: 0xdddd44 });

    // highway is a rectangle loop just outside the main grid
    const hwyInner = -HWY_MARGIN;
    const hwyOuter = TOWN_SIZE + HWY_MARGIN;
    const segments: Array<{ x1: number; z1: number; x2: number; z2: number; dir: 'h' | 'v' }> = [
      { x1: hwyInner, z1: hwyInner, x2: hwyOuter, z2: hwyInner, dir: 'h' },   // south
      { x1: hwyOuter, z1: hwyInner, x2: hwyOuter, z2: hwyOuter, dir: 'v' },   // east
      { x1: hwyOuter, z1: hwyOuter, x2: hwyInner, z2: hwyOuter, dir: 'h' },   // north
      { x1: hwyInner, z1: hwyOuter, x2: hwyInner, z2: hwyInner, dir: 'v' },   // west
    ];

    for (const seg of segments) {
      const len = Math.sqrt((seg.x2 - seg.x1) ** 2 + (seg.z2 - seg.z1) ** 2);
      const mx = (seg.x1 + seg.x2) / 2;
      const mz = (seg.z1 + seg.z2) / 2;

      // road surface
      if (seg.dir === 'h') {
        const road = new THREE.Mesh(new THREE.BoxGeometry(len, 0.3, HWY_W), hwyMat);
        road.position.set(mx, HWY_Y, mz);
        road.receiveShadow = true;
        scene.add(road);
        // center divider (yellow double line)
        const divider = new THREE.Mesh(new THREE.BoxGeometry(len, 0.32, 0.3), hwyYellowMat);
        divider.position.set(mx, HWY_Y + 0.01, mz);
        scene.add(divider);
        // lane markings (white dashes)
        for (let d = 0; d < len; d += 8) {
          const dashX = seg.x1 + (seg.x2 - seg.x1) * d / len;
          for (const laneOff of [-HWY_W / 6, HWY_W / 6]) {
            const dash = new THREE.Mesh(new THREE.BoxGeometry(4, 0.02, 0.1), hwyLineMat);
            dash.position.set(dashX, HWY_Y + 0.16, mz + laneOff);
            scene.add(dash);
          }
        }
        // barriers
        for (const side of [-1, 1]) {
          const barrier = new THREE.Mesh(new THREE.BoxGeometry(len, 0.8, 0.3), barrierMat);
          barrier.position.set(mx, HWY_Y + 0.4, mz + side * (HWY_W / 2 + 0.15));
          scene.add(barrier);
        }
      } else {
        const road = new THREE.Mesh(new THREE.BoxGeometry(HWY_W, 0.3, len), hwyMat);
        road.position.set(mx, HWY_Y, mz);
        road.receiveShadow = true;
        scene.add(road);
        const divider = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.32, len), hwyYellowMat);
        divider.position.set(mx, HWY_Y + 0.01, mz);
        scene.add(divider);
        for (let d = 0; d < len; d += 8) {
          const dashZ = seg.z1 + (seg.z2 - seg.z1) * d / len;
          for (const laneOff of [-HWY_W / 6, HWY_W / 6]) {
            const dash = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.02, 4), hwyLineMat);
            dash.position.set(mx + laneOff, HWY_Y + 0.16, dashZ);
            scene.add(dash);
          }
        }
        for (const side of [-1, 1]) {
          const barrier = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.8, len), barrierMat);
          barrier.position.set(mx + side * (HWY_W / 2 + 0.15), HWY_Y + 0.4, mz);
          scene.add(barrier);
        }
      }

      // support pillars under the highway
      const pillarGeo = new THREE.BoxGeometry(1, HWY_Y, 1);
      const pillarMat = new THREE.MeshLambertMaterial({ color: 0x888888 });
      for (let d = 10; d < len; d += 25) {
        const px = seg.x1 + (seg.x2 - seg.x1) * d / len;
        const pz = seg.z1 + (seg.z2 - seg.z1) * d / len;
        const pillar = new THREE.Mesh(pillarGeo, pillarMat);
        pillar.position.set(px, HWY_Y / 2, pz);
        pillar.castShadow = true;
        scene.add(pillar);
      }
    }

    // corner pieces for highway
    for (const [cx, cz] of [[hwyInner, hwyInner], [hwyOuter, hwyInner], [hwyOuter, hwyOuter], [hwyInner, hwyOuter]]) {
      const corner = new THREE.Mesh(new THREE.BoxGeometry(HWY_W, 0.3, HWY_W), hwyMat);
      corner.position.set(cx, HWY_Y, cz);
      scene.add(corner);
    }

    // on/off ramps — 4 ramps connecting to nearest NS/EW road
    const rampMat = new THREE.MeshLambertMaterial({ color: 0x303030 });
    const rampPoints = [
      { hx: hwyInner, hz: 5 * BLOCK, tx: 1 * BLOCK, tz: 5 * BLOCK },   // west ramp
      { hx: hwyOuter, hz: 10 * BLOCK, tx: (GRID - 1) * BLOCK, tz: 10 * BLOCK }, // east ramp
      { hx: 5 * BLOCK, hz: hwyInner, tx: 5 * BLOCK, tz: 1 * BLOCK },   // south ramp
      { hx: 10 * BLOCK, hz: hwyOuter, tx: 10 * BLOCK, tz: (GRID - 1) * BLOCK }, // north ramp
    ];
    for (const rp of rampPoints) {
      const rampLen = Math.sqrt((rp.tx - rp.hx) ** 2 + (rp.tz - rp.hz) ** 2);
      const mx2 = (rp.hx + rp.tx) / 2;
      const mz2 = (rp.hz + rp.tz) / 2;
      const angle = Math.atan2(rp.tx - rp.hx, rp.tz - rp.hz);
      const ramp = new THREE.Mesh(new THREE.BoxGeometry(ROAD_W, 0.15, rampLen), rampMat);
      ramp.position.set(mx2, HWY_Y / 2, mz2);
      ramp.rotation.y = -angle;
      // slope the ramp
      const rampAngle = Math.atan2(HWY_Y, rampLen);
      if (Math.abs(rp.hx - rp.tx) > Math.abs(rp.hz - rp.tz)) {
        ramp.rotation.z = rp.hx < rp.tx ? rampAngle : -rampAngle;
      } else {
        ramp.rotation.x = rp.hz < rp.tz ? -rampAngle : rampAngle;
      }
      ramp.receiveShadow = true;
      scene.add(ramp);
    }

    // I-265 sign
    const signCanvas = document.createElement('canvas');
    signCanvas.width = 128; signCanvas.height = 64;
    const sc = signCanvas.getContext('2d')!;
    sc.fillStyle = '#226633'; sc.fillRect(0, 0, 128, 64);
    sc.fillStyle = '#fff'; sc.font = 'bold 20px sans-serif'; sc.textAlign = 'center';
    sc.fillText('I-265', 64, 28);
    sc.font = '14px sans-serif';
    sc.fillText('INTERSTATE', 64, 50);
    const hwySigns = new THREE.CanvasTexture(signCanvas);
    for (const rp of rampPoints) {
      const signGeo = new THREE.PlaneGeometry(4, 2);
      const signMesh = new THREE.Mesh(signGeo, new THREE.MeshBasicMaterial({ map: hwySigns }));
      signMesh.position.set(rp.tx + (rp.hx < rp.tx ? -3 : 3), 4, rp.tz + (rp.hz < rp.tz ? -3 : 3));
      signMesh.lookAt(rp.tx, 4, rp.tz);
      scene.add(signMesh);
    }

    // ── buildings ────────────────────────────────────────────
    const buildingData = generateBuildings();
    for (const b of buildingData) {
      // main body
      const geo = new THREE.BoxGeometry(b.w, b.h, b.d);
      const mat = new THREE.MeshLambertMaterial({ color: b.color });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(b.x + b.w / 2, b.h / 2, b.z + b.d / 2);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      scene.add(mesh);

      // windows with frames, sills, and curtains
      const winLitMat = new THREE.MeshBasicMaterial({ color: 0x88bbdd, transparent: true, opacity: 0.8 });
      const winDarkMat = new THREE.MeshBasicMaterial({ color: 0x334455 });
      const winFrameMat = new THREE.MeshLambertMaterial({ color: 0xddddcc });
      const sillMat = new THREE.MeshLambertMaterial({ color: 0xccccbb });
      const winRand = seededRng(Math.floor(b.x * 100 + b.z));
      const floors = Math.floor(b.h / 3.5);

      function addWindow(wx: number, wy: number, faceZ: number, rotY: number) {
        const lit = winRand() < 0.6;
        const glassMat = lit ? winLitMat : winDarkMat;
        // glass pane
        const glass = new THREE.Mesh(new THREE.PlaneGeometry(1, 1.2), glassMat);
        glass.position.set(wx, wy, faceZ);
        glass.rotation.y = rotY;
        scene.add(glass);
        // frame (4 edges)
        const frameColor = 0xddddcc;
        const fMat = new THREE.MeshLambertMaterial({ color: frameColor });
        const offset = rotY === 0 ? -0.02 : rotY === Math.PI ? 0.02 : 0;
        const faceDir = rotY === 0 ? -1 : 1;
        // top frame
        const ft = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.08, 0.06), fMat);
        ft.position.set(wx, wy + 0.64, faceZ + offset);
        scene.add(ft);
        // bottom frame / sill
        const sill = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.06, 0.15), sillMat);
        sill.position.set(wx, wy - 0.64, faceZ + faceDir * -0.05);
        scene.add(sill);
        // side frames
        for (const sx of [-0.55, 0.55]) {
          const fs = new THREE.Mesh(new THREE.BoxGeometry(0.06, 1.3, 0.06), fMat);
          fs.position.set(wx + sx, wy, faceZ + offset);
          scene.add(fs);
        }
        // cross divider
        const cross = new THREE.Mesh(new THREE.BoxGeometry(1, 0.04, 0.04), fMat);
        cross.position.set(wx, wy, faceZ + offset);
        scene.add(cross);
        // warm glow for lit windows at night
        if (lit && winRand() < 0.3) {
          const glow = new THREE.PointLight(0xffddaa, 0.3, 5);
          glow.position.set(wx, wy, faceZ + faceDir * -0.5);
          scene.add(glow);
        }
      }

      for (let f = 0; f < floors; f++) {
        const wy = 2 + f * 3.5;
        // front and back windows
        const winsPerSide = Math.max(1, Math.floor(b.w / 3));
        for (let wi = 0; wi < winsPerSide; wi++) {
          const wx = b.x + 1.5 + wi * (b.w - 2) / Math.max(winsPerSide, 1);
          addWindow(wx, wy, b.z - 0.01, 0);
          addWindow(wx, wy, b.z + b.d + 0.01, Math.PI);
        }
        // side windows
        const winsPerDepth = Math.max(1, Math.floor(b.d / 3));
        for (let wi = 0; wi < winsPerDepth; wi++) {
          const wz = b.z + 1.5 + wi * (b.d - 2) / Math.max(winsPerDepth, 1);
          // left side
          const glassL = new THREE.Mesh(new THREE.PlaneGeometry(1, 1.2), winRand() < 0.6 ? winLitMat : winDarkMat);
          glassL.position.set(b.x - 0.01, wy, wz);
          glassL.rotation.y = Math.PI / 2;
          scene.add(glassL);
          // right side
          const glassR = new THREE.Mesh(new THREE.PlaneGeometry(1, 1.2), winRand() < 0.6 ? winLitMat : winDarkMat);
          glassR.position.set(b.x + b.w + 0.01, wy, wz);
          glassR.rotation.y = -Math.PI / 2;
          scene.add(glassR);
        }
      }

      // door with frame and handle
      const doorColors = [0x553311, 0x664422, 0x443322, 0x882222, 0x224466];
      const dColor = doorColors[Math.floor(winRand() * doorColors.length)];
      const doorMat2 = new THREE.MeshLambertMaterial({ color: dColor });
      const door = new THREE.Mesh(new THREE.PlaneGeometry(1.2, 2.4), doorMat2);
      door.position.set(b.x + b.w / 2, 1.2, b.z - 0.01);
      scene.add(door);
      // door frame
      const dFrameMat = new THREE.MeshLambertMaterial({ color: 0x888877 });
      const dFrameT = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.1, 0.08), dFrameMat);
      dFrameT.position.set(b.x + b.w / 2, 2.45, b.z - 0.02);
      scene.add(dFrameT);
      for (const sx of [-0.7, 0.7]) {
        const dFrameS = new THREE.Mesh(new THREE.BoxGeometry(0.08, 2.5, 0.08), dFrameMat);
        dFrameS.position.set(b.x + b.w / 2 + sx, 1.2, b.z - 0.02);
        scene.add(dFrameS);
      }
      // door handle
      const handleMat = new THREE.MeshLambertMaterial({ color: 0xccaa44 });
      const dHandle = new THREE.Mesh(new THREE.SphereGeometry(0.06), handleMat);
      dHandle.position.set(b.x + b.w / 2 + 0.4, 1.1, b.z - 0.03);
      scene.add(dHandle);
      // door step
      const stepMat = new THREE.MeshLambertMaterial({ color: 0x999999 });
      const step = new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.12, 0.6), stepMat);
      step.position.set(b.x + b.w / 2, 0.06, b.z - 0.3);
      scene.add(step);

      // roof edge
      const roofGeo = new THREE.BoxGeometry(b.w + 0.3, 0.3, b.d + 0.3);
      const roofMat = new THREE.MeshLambertMaterial({ color: b.roofColor });
      const roof = new THREE.Mesh(roofGeo, roofMat);
      roof.position.set(b.x + b.w / 2, b.h + 0.15, b.z + b.d / 2);
      roof.castShadow = true;
      scene.add(roof);

      // awning on some buildings
      if (b.hasAwning) {
        const awnGeo = new THREE.BoxGeometry(b.w * 0.6, 0.1, 1.5);
        const awnColors = [0xcc4444, 0x4444cc, 0x44aa44, 0xccaa44, 0xcc8844];
        const awnColor = awnColors[Math.floor(winRand() * awnColors.length)];
        const awnMat = new THREE.MeshLambertMaterial({ color: awnColor });
        const awn = new THREE.Mesh(awnGeo, awnMat);
        awn.position.set(b.x + b.w / 2, 2.8, b.z - 0.75);
        awn.castShadow = true;
        scene.add(awn);
        // awning stripes
        const stripeMat = new THREE.MeshLambertMaterial({ color: 0xffffff });
        for (let si = 0; si < 3; si++) {
          const stripe = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.11, 1.5), stripeMat);
          stripe.position.set(b.x + b.w / 2 - b.w * 0.2 + si * b.w * 0.2, 2.81, b.z - 0.75);
          scene.add(stripe);
        }
      }
    }

    // ── street signs ────────────────────────────────────────
    const signMat = new THREE.MeshLambertMaterial({ color: 0x226633 });
    const poleMat = new THREE.MeshLambertMaterial({ color: 0x888888 });
    for (let bx = 1; bx < GRID; bx++) {
      for (let bz = 1; bz < GRID; bz++) {
        const sx = bx * BLOCK + ROAD_W / 2 + 1;
        const sz = bz * BLOCK + ROAD_W / 2 + 1;
        // pole
        const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 3.5), poleMat);
        pole.position.set(sx, 1.75, sz);
        scene.add(pole);
        // NS sign
        const nsSign = new THREE.Mesh(new THREE.BoxGeometry(2.5, 0.5, 0.08), signMat);
        nsSign.position.set(sx, 3.3, sz);
        scene.add(nsSign);
        // EW sign
        const ewSign = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.5, 2.5), signMat);
        ewSign.position.set(sx, 3.6, sz);
        scene.add(ewSign);

        // text via canvas texture
        for (const [isNS, yy] of [[true, 3.3], [false, 3.6]] as const) {
          const cv = document.createElement('canvas');
          cv.width = 128; cv.height = 32;
          const c = cv.getContext('2d')!;
          c.fillStyle = '#226633';
          c.fillRect(0, 0, 128, 32);
          c.fillStyle = '#fff';
          c.font = 'bold 18px sans-serif';
          c.textAlign = 'center';
          const idx = (isNS ? bx : bz) - 1;
          const names = isNS ? STREET_NAMES_NS : STREET_NAMES_EW;
          c.fillText(names[idx % names.length], 64, 22);
          const tex = new THREE.CanvasTexture(cv);
          const labelGeo = new THREE.PlaneGeometry(2.4, 0.45);
          const labelMat = new THREE.MeshBasicMaterial({ map: tex, transparent: true });
          const label = new THREE.Mesh(labelGeo, labelMat);
          if (isNS) {
            label.position.set(sx, yy as number, sz + 0.05);
          } else {
            label.position.set(sx + 0.05, yy as number, sz);
            label.rotation.y = Math.PI / 2;
          }
          scene.add(label);
        }
      }
    }

    // ── traffic lights ──────────────────────────────────────
    const trafficLights = generateTrafficLights();
    const tlMeshes: Array<{ group: THREE.Group; redNS: THREE.Mesh; yellowNS: THREE.Mesh; greenNS: THREE.Mesh;
      redEW: THREE.Mesh; yellowEW: THREE.Mesh; greenEW: THREE.Mesh }> = [];

    const tlOffMat = new THREE.MeshBasicMaterial({ color: 0x331111 });
    const tlRedMat = new THREE.MeshBasicMaterial({ color: 0xff0000 });
    const tlYellowMat = new THREE.MeshBasicMaterial({ color: 0xffcc00 });
    const tlGreenMat = new THREE.MeshBasicMaterial({ color: 0x00ff00 });
    const tlLightGeo = new THREE.SphereGeometry(0.22, 8, 8);

    for (const tl of trafficLights) {
      const group = new THREE.Group();

      // poles at corners
      for (const [ox, oz] of [[1, 1], [-1, 1], [-1, -1], [1, -1]] as const) {
        const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 4.5), poleMat);
        pole.position.set(tl.x + ox * (ROAD_W / 2 + 0.5), 2.25, tl.z + oz * (ROAD_W / 2 + 0.5));
        group.add(pole);
      }

      // make a traffic light box facing a direction
      function makeLightBox(px: number, pz: number, faceX: number, faceZ: number) {
        // housing
        const housing = new THREE.Mesh(new THREE.BoxGeometry(0.6, 1.5, 0.4), new THREE.MeshLambertMaterial({ color: 0x222222 }));
        housing.position.set(px, 4, pz);
        housing.lookAt(px + faceX, 4, pz + faceZ);
        group.add(housing);

        // light bulbs on the front face
        const rl = new THREE.Mesh(tlLightGeo, tlOffMat.clone());
        rl.position.set(px + faceX * 0.21, 4.4, pz + faceZ * 0.21);
        group.add(rl);
        const yl = new THREE.Mesh(tlLightGeo, tlOffMat.clone());
        yl.position.set(px + faceX * 0.21, 4, pz + faceZ * 0.21);
        group.add(yl);
        const gl = new THREE.Mesh(tlLightGeo, tlOffMat.clone());
        gl.position.set(px + faceX * 0.21, 3.6, pz + faceZ * 0.21);
        group.add(gl);
        return { red: rl, yellow: yl, green: gl };
      }

      // NS lights: face toward the road center from both sides
      const nsLights = makeLightBox(tl.x + ROAD_W / 2, tl.z, -1, 0);
      const nsLights2 = makeLightBox(tl.x - ROAD_W / 2, tl.z, 1, 0);
      // EW lights: face toward the road center from both sides
      const ewLights = makeLightBox(tl.x, tl.z + ROAD_W / 2, 0, -1);
      const ewLights2 = makeLightBox(tl.x, tl.z - ROAD_W / 2, 0, 1);

      // link the second set to the first (they show the same state)
      // we'll update them together in the loop via extra arrays
      (group as any)._extraNS = nsLights2;
      (group as any)._extraEW = ewLights2;

      scene.add(group);
      tlMeshes.push({
        group,
        redNS: nsLights.red, yellowNS: nsLights.yellow, greenNS: nsLights.green,
        redEW: ewLights.red, yellowEW: ewLights.yellow, greenEW: ewLights.green,
      });
    }

    // ── player vehicle ──────────────────────────────────────
    const wheelGeo = new THREE.CylinderGeometry(0.4, 0.4, 0.3, 12);
    const wheelMat = new THREE.MeshLambertMaterial({ color: 0x222222 });
    let sirenRed: THREE.Mesh | null = null;
    let sirenBlue: THREE.Mesh | null = null;
    let truck: THREE.Group;

    if (role === 'free' && playerCar) {
      const pCar: AICar = {
        x: 0, z: 0, angle: 0, speed: 0, targetSpeed: 0,
        color: playerCar === 'sports' ? 0xcc2222 : playerCar === 'suv' ? 0x336699 :
               playerCar === 'truck' ? 0x667744 : playerCar === 'van' ? 0xaa8844 : 0x2255aa,
        turnTimer: 0, direction: 'n', carType: playerCar,
        damage: 0, turning: false, turnTarget: 'n', turnProgress: 0,
        turnCenterX: 0, turnCenterZ: 0, currentRoad: 0,
        blinkerLeft: false, blinkerRight: false, onHighway: false,
        mesh: undefined,
      };
      truck = buildCarMesh(pCar);
      // headlight beams
      const spotL = new THREE.SpotLight(0xffffcc, 2, 40, 0.4, 0.5);
      spotL.position.set(-0.6, 0.6, -2);
      spotL.target.position.set(-0.6, 0, -22);
      truck.add(spotL); truck.add(spotL.target);
      const spotR = spotL.clone();
      spotR.position.set(0.6, 0.6, -2);
      truck.add(spotR);
    } else {
      truck = new THREE.Group();
      // body
      const bodyGeo = new THREE.BoxGeometry(TRUCK_W, TRUCK_H * 0.6, TRUCK_LEN);
      const bodyMat2 = new THREE.MeshLambertMaterial({ color: 0xcc2222 });
      const body = new THREE.Mesh(bodyGeo, bodyMat2);
      body.position.y = TRUCK_H * 0.3 + 0.5;
      body.castShadow = true;
      truck.add(body);
      // cab
      const cabGeo = new THREE.BoxGeometry(TRUCK_W - 0.2, TRUCK_H * 0.45, TRUCK_LEN * 0.4);
      const cabMat = new THREE.MeshLambertMaterial({ color: 0xdd3333 });
      const cab = new THREE.Mesh(cabGeo, cabMat);
      cab.position.set(0, TRUCK_H * 0.6 + 0.5, -TRUCK_LEN * 0.15);
      cab.castShadow = true;
      truck.add(cab);
      // windshield
      const windGeo = new THREE.PlaneGeometry(TRUCK_W - 0.5, TRUCK_H * 0.3);
      const windMat2 = new THREE.MeshBasicMaterial({ color: 0x88bbdd, transparent: true, opacity: 0.7 });
      const wind = new THREE.Mesh(windGeo, windMat2);
      wind.position.set(0, TRUCK_H * 0.6 + 0.5, -TRUCK_LEN * 0.35 - 0.01);
      truck.add(wind);
      // ladder
      const ladderMat = new THREE.MeshLambertMaterial({ color: 0xcccccc });
      const ladder = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.15, TRUCK_LEN * 0.7), ladderMat);
      ladder.position.set(0, TRUCK_H * 0.6 + TRUCK_H * 0.45 + 0.6, TRUCK_LEN * 0.1);
      truck.add(ladder);
      // wheels
      for (const [wx, wz] of [[-1, -1.3], [1, -1.3], [-1, 1.3], [1, 1.3]]) {
        const wheel = new THREE.Mesh(wheelGeo, wheelMat);
        wheel.rotation.z = Math.PI / 2;
        wheel.position.set(wx * (TRUCK_W / 2 + 0.1), 0.4, wz);
        truck.add(wheel);
      }
      // headlights
      const hlMat = new THREE.MeshBasicMaterial({ color: 0xffffaa });
      for (const side of [-0.6, 0.6]) {
        const hl = new THREE.Mesh(new THREE.SphereGeometry(0.15), hlMat);
        hl.position.set(side, TRUCK_H * 0.3 + 0.5, -TRUCK_LEN / 2 - 0.01);
        truck.add(hl);
      }
      // siren lights
      sirenRed = new THREE.Mesh(new THREE.SphereGeometry(0.2), new THREE.MeshBasicMaterial({ color: 0xff0000 }));
      sirenRed.position.set(-0.4, TRUCK_H + 0.6, -TRUCK_LEN * 0.15);
      truck.add(sirenRed);
      sirenBlue = new THREE.Mesh(new THREE.SphereGeometry(0.2), new THREE.MeshBasicMaterial({ color: 0x0044ff }));
      sirenBlue.position.set(0.4, TRUCK_H + 0.6, -TRUCK_LEN * 0.15);
      truck.add(sirenBlue);
      // headlight beams
      const spotL = new THREE.SpotLight(0xffffcc, 2, 40, 0.4, 0.5);
      spotL.position.set(-0.6, TRUCK_H * 0.3 + 0.5, -TRUCK_LEN / 2);
      spotL.target.position.set(-0.6, 0, -TRUCK_LEN / 2 - 20);
      truck.add(spotL); truck.add(spotL.target);
      const spotR = spotL.clone();
      spotR.position.set(0.6, TRUCK_H * 0.3 + 0.5, -TRUCK_LEN / 2);
      truck.add(spotR);
    }

    // start position (middle of a road)
    const truckState = {
      x: 2 * BLOCK, z: 1.5 * BLOCK,
      angle: 0, speed: 0, steer: 0,
      siren: false, sirenTime: 0,
      damage: 0,
    };
    truck.position.set(truckState.x, 0, truckState.z);
    scene.add(truck);

    // ── AI cars ─────────────────────────────────────────────
    const aiCars = generateAICars();
    const carWheelGeo = new THREE.CylinderGeometry(0.3, 0.3, 0.25, 10);
    const tailMat = new THREE.MeshBasicMaterial({ color: 0xcc0000 });
    const headlightMat = new THREE.MeshBasicMaterial({ color: 0xffffcc });
    const blinkerMatOff = new THREE.MeshBasicMaterial({ color: 0x664400 });

    function buildCarMesh(car: AICar): THREE.Group {
      const g = new THREE.Group();
      const cMat = new THREE.MeshLambertMaterial({ color: car.color });
      const darkerColor = new THREE.Color(car.color).multiplyScalar(0.7);
      const trimMat = new THREE.MeshLambertMaterial({ color: darkerColor });
      const ct = car.carType;

      // dimensions per type
      const w = ct === 'sports' ? 1.7 : ct === 'truck' ? 2 : ct === 'van' ? 1.9 : ct === 'suv' ? 1.9 : 1.8;
      const len = ct === 'sports' ? 3.8 : ct === 'truck' ? 4.5 : ct === 'van' ? 4 : ct === 'suv' ? 3.8 : 3.5;
      const bodyH = ct === 'sports' ? 0.7 : ct === 'truck' ? 1.1 : ct === 'van' ? 1.1 : ct === 'suv' ? 1.1 : 0.9;
      const cabH = ct === 'sports' ? 0.5 : ct === 'truck' ? 0.7 : ct === 'van' ? 0.9 : ct === 'suv' ? 0.75 : 0.65;
      const cabLen = ct === 'van' ? len * 0.65 : ct === 'truck' ? len * 0.35 : len * 0.5;
      const cabOffset = ct === 'truck' ? -len * 0.2 : ct === 'van' ? -len * 0.05 : -len * 0.08;

      // body
      const body = new THREE.Mesh(new THREE.BoxGeometry(w, bodyH, len), cMat);
      body.position.y = bodyH / 2 + 0.4;
      body.castShadow = true;
      g.add(body);

      // cabin / greenhouse
      const cabW = w - 0.3;
      const cab = new THREE.Mesh(new THREE.BoxGeometry(cabW, cabH, cabLen), cMat);
      cab.position.set(0, bodyH + cabH / 2 + 0.4, cabOffset);
      cab.castShadow = true;
      g.add(cab);

      // windshield (front glass - angled)
      const windH = cabH * 0.85;
      const windW = cabW - 0.2;
      const windGeo = new THREE.PlaneGeometry(windW, windH);
      const windMat2 = new THREE.MeshBasicMaterial({ color: 0x88bbdd, transparent: true, opacity: 0.7 });
      const wind = new THREE.Mesh(windGeo, windMat2);
      wind.position.set(0, bodyH + cabH * 0.5 + 0.4, cabOffset - cabLen / 2 - 0.01);
      g.add(wind);

      // rear window
      const rearWind = new THREE.Mesh(new THREE.PlaneGeometry(windW, windH * 0.8), windMat2);
      rearWind.position.set(0, bodyH + cabH * 0.5 + 0.4, cabOffset + cabLen / 2 + 0.01);
      rearWind.rotation.y = Math.PI;
      g.add(rearWind);

      // side windows
      for (const side of [-1, 1]) {
        const sideWin = new THREE.Mesh(new THREE.PlaneGeometry(cabLen * 0.7, windH * 0.7), windMat2);
        sideWin.position.set(side * (cabW / 2 + 0.01), bodyH + cabH * 0.5 + 0.4, cabOffset);
        sideWin.rotation.y = side * Math.PI / 2;
        g.add(sideWin);
      }

      // hood slope (front of car)
      const hoodLen = (len - cabLen) / 2 - 0.2;
      if (hoodLen > 0.3 && ct !== 'van') {
        const hood = new THREE.Mesh(new THREE.BoxGeometry(w - 0.1, bodyH * 0.3, hoodLen), trimMat);
        hood.position.set(0, bodyH + 0.4 + bodyH * 0.15, -len / 2 + hoodLen / 2 + 0.1);
        g.add(hood);
      }

      // trunk / bed
      if (ct === 'truck') {
        const bed = new THREE.Mesh(new THREE.BoxGeometry(w - 0.2, 0.15, len * 0.4), trimMat);
        bed.position.set(0, bodyH + 0.4, len * 0.25);
        g.add(bed);
        // bed walls
        for (const side of [-1, 1]) {
          const wall = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.5, len * 0.4), trimMat);
          wall.position.set(side * (w / 2 - 0.15), bodyH + 0.65, len * 0.25);
          g.add(wall);
        }
        const tailgate = new THREE.Mesh(new THREE.BoxGeometry(w - 0.3, 0.5, 0.1), trimMat);
        tailgate.position.set(0, bodyH + 0.65, len * 0.45);
        g.add(tailgate);
      }

      // bumpers
      const bumperMat = new THREE.MeshLambertMaterial({ color: 0x444444 });
      const fBump = new THREE.Mesh(new THREE.BoxGeometry(w + 0.1, 0.25, 0.2), bumperMat);
      fBump.position.set(0, 0.5, -len / 2 - 0.1);
      g.add(fBump);
      const rBump = new THREE.Mesh(new THREE.BoxGeometry(w + 0.1, 0.25, 0.2), bumperMat);
      rBump.position.set(0, 0.5, len / 2 + 0.1);
      g.add(rBump);

      // wheels with hubcaps
      const hubMat = new THREE.MeshLambertMaterial({ color: 0xaaaaaa });
      const hubGeo = new THREE.CylinderGeometry(0.18, 0.18, 0.26, 8);
      for (const [wx, wz] of [[-1, -0.9], [1, -0.9], [-1, 0.9], [1, 0.9]]) {
        const wh = new THREE.Mesh(carWheelGeo, wheelMat);
        wh.rotation.z = Math.PI / 2;
        wh.position.set(wx * (w / 2 + 0.05), 0.3, wz * (len / 2 - 0.5));
        g.add(wh);
        const hub = new THREE.Mesh(hubGeo, hubMat);
        hub.rotation.z = Math.PI / 2;
        hub.position.set(wx * (w / 2 + 0.06), 0.3, wz * (len / 2 - 0.5));
        g.add(hub);
      }

      // headlights
      for (const sx of [-w / 2 + 0.3, w / 2 - 0.3]) {
        const hl = new THREE.Mesh(new THREE.SphereGeometry(0.12), headlightMat);
        hl.position.set(sx, 0.65, -len / 2 - 0.05);
        g.add(hl);
      }

      // taillights
      for (const sx of [-w / 2 + 0.25, w / 2 - 0.25]) {
        const tl = new THREE.Mesh(new THREE.SphereGeometry(0.1), tailMat);
        tl.position.set(sx, 0.65, len / 2 + 0.05);
        g.add(tl);
      }

      // blinkers (turn signals)
      for (const sx of [-1, 1]) {
        const bl = new THREE.Mesh(new THREE.SphereGeometry(0.08), blinkerMatOff.clone());
        bl.position.set(sx * (w / 2 + 0.01), 0.55, -len / 2 + 0.1);
        bl.name = sx < 0 ? 'blinkerL' : 'blinkerR';
        g.add(bl);
      }

      // door lines
      const doorLineMat = new THREE.MeshBasicMaterial({ color: darkerColor });
      for (const side of [-1, 1]) {
        const doorLine = new THREE.Mesh(new THREE.PlaneGeometry(0.02, bodyH * 0.7), doorLineMat);
        doorLine.position.set(side * (w / 2 + 0.01), bodyH / 2 + 0.5, cabOffset - cabLen * 0.15);
        doorLine.rotation.y = side * Math.PI / 2;
        g.add(doorLine);
        // door handle
        const handle = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.05, 0.2), hubMat);
        handle.position.set(side * (w / 2 + 0.02), bodyH / 2 + 0.6, cabOffset - cabLen * 0.15);
        g.add(handle);
      }

      return g;
    }

    for (const car of aiCars) {
      const g = buildCarMesh(car);
      g.position.set(car.x, 0, car.z);
      g.rotation.y = Math.PI + car.angle;
      scene.add(g);
      car.mesh = g;
    }

    // ── fire system ─────────────────────────────────────────
    const fires: Fire[] = [];
    let nextFireTime = role === 'fire' ? 3 : 999999;
    let score = 0;
    let callsAnswered = 0;

    function spawnFire() {
      const rand = seededRng(Date.now());
      const b = buildingData[Math.floor(rand() * buildingData.length)];
      // fire particles
      const count = 40;
      const positions = new Float32Array(count * 3);
      const colors3 = new Float32Array(count * 3);
      for (let i = 0; i < count; i++) {
        positions[i * 3] = (Math.random() - 0.5) * b.w * 0.6;
        positions[i * 3 + 1] = Math.random() * b.h * 0.5;
        positions[i * 3 + 2] = (Math.random() - 0.5) * b.d * 0.6;
        colors3[i * 3] = 1; colors3[i * 3 + 1] = 0.3 + Math.random() * 0.4; colors3[i * 3 + 2] = 0;
      }
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      geo.setAttribute('color', new THREE.BufferAttribute(colors3, 3));
      const mat = new THREE.PointsMaterial({ size: 1.2, vertexColors: true, transparent: true, opacity: 0.8 });
      const pts = new THREE.Points(geo, mat);
      pts.position.set(b.x + b.w / 2, b.h * 0.5, b.z + b.d / 2);
      scene.add(pts);

      const fireLight = new THREE.PointLight(0xff4400, 3, 30);
      fireLight.position.set(b.x + b.w / 2, b.h * 0.6, b.z + b.d / 2);
      scene.add(fireLight);

      fires.push({ x: b.x + b.w / 2, z: b.z + b.d / 2, building: b, active: true, timer: 0, particles: pts, light: fireLight });
    }

    // ── trees / props ───────────────────────────────────────
    const treeRand = seededRng(123);
    const trunkMat = new THREE.MeshLambertMaterial({ color: 0x664422 });
    const leafMat = new THREE.MeshLambertMaterial({ color: 0x228833 });
    for (let i = 0; i < 400; i++) {
      const tx = treeRand() * TOWN_SIZE;
      const tz = treeRand() * TOWN_SIZE;
      // only place on sidewalks near roads
      const nearRoadNS = (() => { for (let r = 1; r < GRID; r++) if (Math.abs(tx - r * BLOCK) < ROAD_W / 2 + SIDEWALK + 1) return true; return false; })();
      const nearRoadEW = (() => { for (let r = 1; r < GRID; r++) if (Math.abs(tz - r * BLOCK) < ROAD_W / 2 + SIDEWALK + 1) return true; return false; })();
      if (!nearRoadNS && !nearRoadEW) continue;
      // don't place on road itself
      const onRoad = (() => { for (let r = 1; r < GRID; r++) { if (Math.abs(tx - r * BLOCK) < ROAD_W / 2) return true; if (Math.abs(tz - r * BLOCK) < ROAD_W / 2) return true; } return false; })();
      if (onRoad) continue;

      const th = 3 + treeRand() * 4;
      const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.3, th), trunkMat);
      trunk.position.set(tx, th / 2, tz);
      trunk.castShadow = true;
      scene.add(trunk);
      const crown = new THREE.Mesh(new THREE.SphereGeometry(1.5 + treeRand(), 8, 6), leafMat);
      crown.position.set(tx, th + 1, tz);
      crown.castShadow = true;
      scene.add(crown);
    }

    // ── pedestrians, pets, wildlife ────────────────────────
    interface Pedestrian {
      mesh: THREE.Group;
      x: number; z: number;
      targetX: number; targetZ: number;
      speed: number;
      type: 'person' | 'dog' | 'cat' | 'bird' | 'squirrel';
      waitTimer: number;
      state: 'walking' | 'waiting' | 'idle';
      bobPhase: number;
    }

    const pedRand = seededRng(999);
    const peds: Pedestrian[] = [];
    const skinColors = [0xf5d0a9, 0xd4a373, 0xa0785a, 0x7a5230, 0xf0c8a0, 0xc49a6c];
    const shirtColors = [0x3366cc, 0xcc3333, 0x33aa33, 0xffaa00, 0x8833aa, 0x33aaaa, 0xcc6688, 0xdddd44, 0xff6644, 0x2244aa];
    const pantsColors = [0x222244, 0x333366, 0x554422, 0x444444, 0x222222, 0x224422];
    const petColors = [0x885522, 0x664411, 0xddbb88, 0x333333, 0xeeeeee, 0xaa6633, 0xffaa55];

    function buildPersonMesh(): THREE.Group {
      const g = new THREE.Group();
      const skin = skinColors[Math.floor(pedRand() * skinColors.length)];
      const shirt = shirtColors[Math.floor(pedRand() * shirtColors.length)];
      const pants = pantsColors[Math.floor(pedRand() * pantsColors.length)];
      const skinMat = new THREE.MeshLambertMaterial({ color: skin });
      const shirtMat = new THREE.MeshLambertMaterial({ color: shirt });
      const pantsMat = new THREE.MeshLambertMaterial({ color: pants });
      const shoeMat = new THREE.MeshLambertMaterial({ color: 0x222222 });
      // head
      const head = new THREE.Mesh(new THREE.SphereGeometry(0.18, 8, 6), skinMat);
      head.position.y = 1.6;
      g.add(head);
      // hair
      const hairMat = new THREE.MeshLambertMaterial({ color: pedRand() < 0.5 ? 0x332211 : pedRand() < 0.5 ? 0x665533 : 0x111111 });
      const hair = new THREE.Mesh(new THREE.SphereGeometry(0.19, 8, 6, 0, Math.PI * 2, 0, Math.PI * 0.6), hairMat);
      hair.position.y = 1.65;
      g.add(hair);
      // torso
      const torso = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.5, 0.2), shirtMat);
      torso.position.y = 1.2;
      g.add(torso);
      // arms
      for (const side of [-1, 1]) {
        const arm = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.45, 0.1), shirtMat);
        arm.position.set(side * 0.23, 1.15, 0);
        arm.name = side < 0 ? 'armL' : 'armR';
        g.add(arm);
        // hand
        const hand = new THREE.Mesh(new THREE.SphereGeometry(0.06), skinMat);
        hand.position.set(side * 0.23, 0.9, 0);
        g.add(hand);
      }
      // legs
      for (const side of [-1, 1]) {
        const leg = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.45, 0.13), pantsMat);
        leg.position.set(side * 0.1, 0.65, 0);
        leg.name = side < 0 ? 'legL' : 'legR';
        g.add(leg);
        const shoe = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.1, 0.2), shoeMat);
        shoe.position.set(side * 0.1, 0.4, 0.03);
        g.add(shoe);
      }
      g.castShadow = true;
      return g;
    }

    function buildAnimalMesh(type: 'dog' | 'cat' | 'bird' | 'squirrel'): THREE.Group {
      const g = new THREE.Group();
      const fur = petColors[Math.floor(pedRand() * petColors.length)];
      const furMat = new THREE.MeshLambertMaterial({ color: fur });
      const eyeMat = new THREE.MeshBasicMaterial({ color: 0x111111 });

      if (type === 'dog' || type === 'cat') {
        const bodyLen = type === 'dog' ? 0.6 : 0.45;
        const bodyH = type === 'dog' ? 0.25 : 0.2;
        const legH = type === 'dog' ? 0.3 : 0.25;
        // body
        const bod = new THREE.Mesh(new THREE.BoxGeometry(0.25, bodyH, bodyLen), furMat);
        bod.position.y = legH + bodyH / 2;
        g.add(bod);
        // head
        const headSize = type === 'dog' ? 0.18 : 0.16;
        const hd = new THREE.Mesh(new THREE.SphereGeometry(headSize, 6, 5), furMat);
        hd.position.set(0, legH + bodyH * 0.8, -bodyLen / 2 - headSize * 0.6);
        g.add(hd);
        // eyes
        for (const sx of [-0.06, 0.06]) {
          const eye = new THREE.Mesh(new THREE.SphereGeometry(0.025), eyeMat);
          eye.position.set(sx, legH + bodyH * 0.9, -bodyLen / 2 - headSize * 1.1);
          g.add(eye);
        }
        // ears
        if (type === 'dog') {
          for (const sx of [-0.1, 0.1]) {
            const ear = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.1, 0.04), furMat);
            ear.position.set(sx, legH + bodyH * 1.1, -bodyLen / 2 - headSize * 0.3);
            g.add(ear);
          }
        } else {
          for (const sx of [-0.08, 0.08]) {
            const ear = new THREE.Mesh(new THREE.ConeGeometry(0.04, 0.08, 4), furMat);
            ear.position.set(sx, legH + bodyH * 1.15, -bodyLen / 2 - headSize * 0.3);
            g.add(ear);
          }
        }
        // legs
        for (const [lx, lz] of [[-0.08, -0.2], [0.08, -0.2], [-0.08, 0.2], [0.08, 0.2]]) {
          const leg = new THREE.Mesh(new THREE.BoxGeometry(0.06, legH, 0.06), furMat);
          leg.position.set(lx, legH / 2, lz);
          g.add(leg);
        }
        // tail
        const tail = new THREE.Mesh(new THREE.BoxGeometry(0.05, type === 'dog' ? 0.2 : 0.3, 0.05), furMat);
        tail.position.set(0, legH + bodyH * 0.7, bodyLen / 2 + 0.05);
        tail.rotation.x = type === 'cat' ? -0.5 : 0.5;
        g.add(tail);
      } else if (type === 'bird') {
        const birdColors = [0x444444, 0x2244aa, 0xcc2222, 0x666666, 0x885522];
        const bFur = new THREE.MeshLambertMaterial({ color: birdColors[Math.floor(pedRand() * birdColors.length)] });
        const bod = new THREE.Mesh(new THREE.SphereGeometry(0.08, 6, 5), bFur);
        bod.position.y = 0.12;
        g.add(bod);
        const hd = new THREE.Mesh(new THREE.SphereGeometry(0.055, 6, 5), bFur);
        hd.position.set(0, 0.18, -0.07);
        g.add(hd);
        // beak
        const beakMat = new THREE.MeshLambertMaterial({ color: 0xdd8800 });
        const beak = new THREE.Mesh(new THREE.ConeGeometry(0.02, 0.05, 4), beakMat);
        beak.position.set(0, 0.17, -0.13);
        beak.rotation.x = Math.PI / 2;
        g.add(beak);
        // eye
        const eye = new THREE.Mesh(new THREE.SphereGeometry(0.012), eyeMat);
        eye.position.set(0.03, 0.19, -0.1);
        g.add(eye);
        // legs
        const legMat = new THREE.MeshLambertMaterial({ color: 0x886644 });
        for (const sx of [-0.025, 0.025]) {
          const leg = new THREE.Mesh(new THREE.BoxGeometry(0.015, 0.08, 0.015), legMat);
          leg.position.set(sx, 0.04, 0);
          g.add(leg);
        }
      } else {
        // squirrel
        const sqMat = new THREE.MeshLambertMaterial({ color: 0x885533 });
        const bod = new THREE.Mesh(new THREE.SphereGeometry(0.08, 6, 5), sqMat);
        bod.position.y = 0.15;
        g.add(bod);
        const hd = new THREE.Mesh(new THREE.SphereGeometry(0.06, 6, 5), sqMat);
        hd.position.set(0, 0.22, -0.06);
        g.add(hd);
        const eye = new THREE.Mesh(new THREE.SphereGeometry(0.015), eyeMat);
        eye.position.set(0.03, 0.23, -0.1);
        g.add(eye);
        // ears
        for (const sx of [-0.035, 0.035]) {
          const ear = new THREE.Mesh(new THREE.SphereGeometry(0.02), sqMat);
          ear.position.set(sx, 0.28, -0.04);
          g.add(ear);
        }
        // bushy tail
        const tail = new THREE.Mesh(new THREE.SphereGeometry(0.07, 6, 5), sqMat);
        tail.position.set(0, 0.22, 0.1);
        g.add(tail);
        // legs
        for (const [lx, lz] of [[-0.04, -0.04], [0.04, -0.04], [-0.04, 0.04], [0.04, 0.04]]) {
          const leg = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.1, 0.03), sqMat);
          leg.position.set(lx, 0.05, lz);
          g.add(leg);
        }
      }
      return g;
    }

    // find sidewalk positions near crosswalks for spawning
    function randomSidewalkPos(): { x: number; z: number } {
      // place on a sidewalk — near a road but not on it
      const road = 1 + Math.floor(pedRand() * (GRID - 1));
      const side = pedRand() < 0.5 ? -1 : 1;
      const along = pedRand() * TOWN_SIZE;
      if (pedRand() < 0.5) {
        return { x: road * BLOCK + side * (ROAD_W / 2 + 0.8), z: along };
      } else {
        return { x: along, z: road * BLOCK + side * (ROAD_W / 2 + 0.8) };
      }
    }

    function nearestCrosswalk(x: number, z: number): { x: number; z: number } {
      let bestD = Infinity, bx = x, bz = z;
      for (let ix = 1; ix < GRID; ix++) {
        for (let iz = 1; iz < GRID; iz++) {
          const d = Math.abs(x - ix * BLOCK) + Math.abs(z - iz * BLOCK);
          if (d < bestD) { bestD = d; bx = ix * BLOCK; bz = iz * BLOCK; }
        }
      }
      return { x: bx, z: bz };
    }

    // spawn people
    for (let i = 0; i < 120; i++) {
      const pos = randomSidewalkPos();
      const mesh = buildPersonMesh();
      mesh.position.set(pos.x, 0, pos.z);
      scene.add(mesh);
      peds.push({
        mesh, x: pos.x, z: pos.z,
        targetX: pos.x, targetZ: pos.z,
        speed: 1.2 + pedRand() * 0.8,
        type: 'person', waitTimer: pedRand() * 5,
        state: 'idle', bobPhase: pedRand() * Math.PI * 2,
      });
    }
    // spawn pets (dogs and cats)
    for (let i = 0; i < 30; i++) {
      const pos = randomSidewalkPos();
      const type = pedRand() < 0.6 ? 'dog' as const : 'cat' as const;
      const mesh = buildAnimalMesh(type);
      mesh.position.set(pos.x, 0, pos.z);
      scene.add(mesh);
      peds.push({
        mesh, x: pos.x, z: pos.z,
        targetX: pos.x, targetZ: pos.z,
        speed: type === 'dog' ? 1.8 + pedRand() * 1.2 : 1.0 + pedRand() * 0.8,
        type, waitTimer: pedRand() * 8,
        state: 'idle', bobPhase: pedRand() * Math.PI * 2,
      });
    }
    // birds and squirrels
    for (let i = 0; i < 50; i++) {
      const type = pedRand() < 0.6 ? 'bird' as const : 'squirrel' as const;
      const pos = randomSidewalkPos();
      const mesh = buildAnimalMesh(type);
      mesh.position.set(pos.x, 0, pos.z);
      scene.add(mesh);
      peds.push({
        mesh, x: pos.x, z: pos.z,
        targetX: pos.x, targetZ: pos.z,
        speed: type === 'bird' ? 0.8 + pedRand() * 0.6 : 1.5 + pedRand() * 1,
        type, waitTimer: pedRand() * 6,
        state: 'idle', bobPhase: pedRand() * Math.PI * 2,
      });
    }

    // ── game loop ───────────────────────────────────────────
    let lastTime = performance.now();
    let animId = 0;
    let elapsed = 0;

    function loop(now: number) {
      animId = requestAnimationFrame(loop);
      const dt = Math.min((now - lastTime) / 1000, 0.05);
      lastTime = now;
      elapsed += dt;
      const keys = keysRef.current;

      // ── update truck ──────────────────────────────────────
      if (keys.w) truckState.speed += ACCEL * dt;
      if (keys.s) truckState.speed -= BRAKE * dt;
      if (!keys.w && !keys.s) {
        if (truckState.speed > 0) truckState.speed = Math.max(0, truckState.speed - FRICTION * dt);
        else truckState.speed = Math.min(0, truckState.speed + FRICTION * dt);
      }
      truckState.speed = Math.max(-MAX_SPEED * 0.3, Math.min(MAX_SPEED, truckState.speed));

      const steerInput = (keys.a ? 1 : 0) - (keys.d ? 1 : 0);
      const speedFactor = Math.min(1, Math.abs(truckState.speed) / 3);
      truckState.angle += steerInput * STEER_RATE * speedFactor * Math.sign(truckState.speed) * dt;

      truckState.x += Math.sin(truckState.angle) * truckState.speed * dt;
      truckState.z += Math.cos(truckState.angle) * truckState.speed * dt;

      // clamp to town
      truckState.x = Math.max(2, Math.min(TOWN_SIZE - 2, truckState.x));
      truckState.z = Math.max(2, Math.min(TOWN_SIZE - 2, truckState.z));

      // simple building collision
      for (const b of buildingData) {
        const margin = 1.5;
        if (truckState.x > b.x - margin && truckState.x < b.x + b.w + margin &&
            truckState.z > b.z - margin && truckState.z < b.z + b.d + margin) {
          // push out
          const cx = b.x + b.w / 2, cz = b.z + b.d / 2;
          const dx = truckState.x - cx, dz = truckState.z - cz;
          if (Math.abs(dx) / (b.w / 2 + margin) > Math.abs(dz) / (b.d / 2 + margin)) {
            truckState.x = dx > 0 ? b.x + b.w + margin : b.x - margin;
          } else {
            truckState.z = dz > 0 ? b.z + b.d + margin : b.z - margin;
          }
          const wallDmg = Math.min(0.2, Math.abs(truckState.speed) * 0.01);
          truckState.damage = Math.min(1, truckState.damage + wallDmg);
          truckState.speed *= 0.3;
        }
      }

      // truck-to-car collision with damage
      for (const car of aiCars) {
        const cdx = truckState.x - car.x;
        const cdz = truckState.z - car.z;
        const cDist = Math.sqrt(cdx * cdx + cdz * cdz);
        if (cDist < 3 && cDist > 0.01) {
          const impactSpeed = Math.abs(truckState.speed - car.speed);
          const pushX = cdx / cDist * 3;
          const pushZ = cdz / cDist * 3;
          truckState.x = car.x + pushX;
          truckState.z = car.z + pushZ;
          truckState.speed *= 0.4;
          car.speed *= 0.2;
          // damage based on impact speed
          const dmg = Math.min(0.3, impactSpeed * 0.015);
          truckState.damage = Math.min(1, truckState.damage + dmg);
          car.damage = Math.min(1, car.damage + dmg * 1.5);
          // visual damage — darken car mesh
          if (car.mesh && car.damage > 0.1) {
            car.mesh.traverse((child) => {
              if (child instanceof THREE.Mesh && child.material instanceof THREE.MeshLambertMaterial) {
                child.material.color.multiplyScalar(0.97);
              }
            });
          }
        }
      }
      // building collision also causes damage
      truckState.damage = Math.min(1, truckState.damage); // already set by building hits

      truck.position.set(truckState.x, 0, truckState.z);
      truck.rotation.y = Math.PI + truckState.angle;

      // siren toggle
      if (keys.space) {
        truckState.siren = !truckState.siren;
        keys.space = false;
      }
      truckState.sirenTime += dt;
      if (sirenRed && sirenBlue) {
        if (truckState.siren) {
          const phase = Math.sin(truckState.sirenTime * 6) > 0;
          (sirenRed.material as THREE.MeshBasicMaterial).color.setHex(phase ? 0xff0000 : 0x440000);
          (sirenBlue.material as THREE.MeshBasicMaterial).color.setHex(phase ? 0x000044 : 0x0044ff);
        } else {
          (sirenRed.material as THREE.MeshBasicMaterial).color.setHex(0x440000);
          (sirenBlue.material as THREE.MeshBasicMaterial).color.setHex(0x001144);
        }
      }

      // ── update traffic lights ─────────────────────────────
      for (let i = 0; i < trafficLights.length; i++) {
        const tl = trafficLights[i];
        const m = tlMeshes[i];
        tl.timer += dt;
        if (tl.timer > LIGHT_CYCLE) {
          tl.timer = 0;
          tl.nsGreen = !tl.nsGreen;
          tl.yellow = false;
        } else if (tl.timer > LIGHT_CYCLE - YELLOW_TIME && !tl.yellow) {
          tl.yellow = true;
        }

        // get extra light pairs from group
        const extraNS = (m.group as any)._extraNS as { red: THREE.Mesh; yellow: THREE.Mesh; green: THREE.Mesh } | undefined;
        const extraEW = (m.group as any)._extraEW as { red: THREE.Mesh; yellow: THREE.Mesh; green: THREE.Mesh } | undefined;

        function setLights(r: THREE.Mesh, y: THREE.Mesh, g: THREE.Mesh,
                           r2: THREE.Mesh | undefined, y2: THREE.Mesh | undefined, g2: THREE.Mesh | undefined,
                           state: 'red' | 'yellow' | 'green') {
          r.material = state === 'red' ? tlRedMat : tlOffMat;
          y.material = state === 'yellow' ? tlYellowMat : tlOffMat;
          g.material = state === 'green' ? tlGreenMat : tlOffMat;
          if (r2) r2.material = r.material;
          if (y2) y2.material = y.material;
          if (g2) g2.material = g.material;
        }

        const nsState = tl.nsGreen ? (tl.yellow ? 'yellow' : 'green') : (tl.yellow && !tl.nsGreen ? 'red' : 'red');
        const ewState = !tl.nsGreen ? (tl.yellow ? 'yellow' : 'green') : (tl.yellow && tl.nsGreen ? 'red' : 'red');
        setLights(m.redNS, m.yellowNS, m.greenNS, extraNS?.red, extraNS?.yellow, extraNS?.green, nsState as 'red' | 'yellow' | 'green');
        setLights(m.redEW, m.yellowEW, m.greenEW, extraEW?.red, extraEW?.yellow, extraEW?.green, ewState as 'red' | 'yellow' | 'green');
      }

      // ── update AI cars ────────────────────────────────────
      const dirAngle: Record<string, number> = { n: 0, s: Math.PI, e: Math.PI / 2, w: -Math.PI / 2 };
      const blinkerOn = new THREE.MeshBasicMaterial({ color: 0xffaa00 });
      const hwyMargin = 20;
      const hwyCorners = [
        { x: -hwyMargin, z: -hwyMargin, fromDir: 'e' as const, toDir: 'n' as const },
        { x: TOWN_SIZE + hwyMargin, z: -hwyMargin, fromDir: 'n' as const, toDir: 'w' as const },
        { x: TOWN_SIZE + hwyMargin, z: TOWN_SIZE + hwyMargin, fromDir: 'w' as const, toDir: 's' as const },
        { x: -hwyMargin, z: TOWN_SIZE + hwyMargin, fromDir: 's' as const, toDir: 'e' as const },
      ];
      for (const car of aiCars) {
        const ca = dirAngle[car.direction];

        // highway cars — follow the loop, turn at corners
        if (car.onHighway) {
          // check for cars ahead on highway
          let hwyShouldStop = false;
          for (const other of aiCars) {
            if (other === car || !other.onHighway) continue;
            const dx = other.x - car.x, dz = other.z - car.z;
            const dist = Math.sqrt(dx * dx + dz * dz);
            if (dist < 8 && dist > 0.5) {
              const ahead = Math.sin(ca) * dx + Math.cos(ca) * dz;
              if (ahead > 0 && ahead < 8) hwyShouldStop = true;
            }
          }
          // also check player truck
          const ptdx = truckState.x - car.x, ptdz = truckState.z - car.z;
          const ptDist = Math.sqrt(ptdx * ptdx + ptdz * ptdz);
          if (ptDist < 8) {
            const ptAhead = Math.sin(ca) * ptdx + Math.cos(ca) * ptdz;
            if (ptAhead > 0 && ptAhead < 8) hwyShouldStop = true;
          }

          const hwyTarget = hwyShouldStop ? 0 : car.targetSpeed;
          if (car.speed < hwyTarget) car.speed = Math.min(hwyTarget, car.speed + 8 * dt);
          else car.speed = Math.max(hwyTarget, car.speed - 15 * dt);

          car.x += Math.sin(ca) * car.speed * dt;
          car.z += Math.cos(ca) * car.speed * dt;

          // turn at corners
          for (const corner of hwyCorners) {
            const dist = Math.sqrt((car.x - corner.x) ** 2 + (car.z - corner.z) ** 2);
            if (dist < 10 && car.direction === corner.fromDir) {
              car.direction = corner.toDir;
            }
          }

          if (car.mesh) {
            car.mesh.position.set(car.x, 1.5, car.z);
            car.mesh.rotation.y = Math.PI + dirAngle[car.direction];
          }
          continue;
        }

        // check for intersection — maybe turn
        if (!car.turning) {
          car.turnTimer -= dt;
          for (let ix = 1; ix < GRID; ix++) {
            for (let iz = 1; iz < GRID; iz++) {
              const intX = ix * BLOCK, intZ = iz * BLOCK;
              const dist = Math.sqrt((car.x - intX) ** 2 + (car.z - intZ) ** 2);
              if (dist < 2 && car.turnTimer <= 0) {
                // decide: go straight (60%), turn left (20%), turn right (20%)
                const roll = Math.random();
                if (roll < 0.4) {
                  const isNS = car.direction === 'n' || car.direction === 's';
                  const turnDirs: AICar['direction'][] = isNS ? ['e', 'w'] : ['n', 's'];
                  car.turnTarget = turnDirs[Math.floor(Math.random() * 2)];
                  car.turning = true;
                  car.turnProgress = 0;
                  car.turnCenterX = intX;
                  car.turnCenterZ = intZ;
                  car.turnTimer = 10 + Math.random() * 15;
                }
              }
            }
          }
        }

        // check traffic light — stop on red
        let shouldStop = false;
        for (const tl of trafficLights) {
          const dx2 = car.x - tl.x, dz2 = car.z - tl.z;
          const dist = Math.sqrt(dx2 * dx2 + dz2 * dz2);
          if (dist < ROAD_W + 3) {
            const ahead = Math.sin(ca) * (-dx2) + Math.cos(ca) * (-dz2);
            if (ahead > 0 && ahead < ROAD_W + 3) {
              const isNS = car.direction === 'n' || car.direction === 's';
              if ((isNS && !tl.nsGreen) || (!isNS && tl.nsGreen)) shouldStop = true;
            }
          }
        }

        // check for cars/truck ahead
        const checkAhead = (ox: number, oz: number) => {
          const dx = ox - car.x, dz = oz - car.z;
          const dist = Math.sqrt(dx * dx + dz * dz);
          if (dist < 6 && dist > 0.5) {
            const ahead = Math.sin(ca) * dx + Math.cos(ca) * dz;
            if (ahead > 0 && ahead < 6) return true;
          }
          return false;
        };
        for (const other of aiCars) {
          if (other !== car && checkAhead(other.x, other.z)) shouldStop = true;
        }
        if (checkAhead(truckState.x, truckState.z)) shouldStop = true;

        const target = shouldStop ? 0 : car.targetSpeed;
        if (car.speed < target) car.speed = Math.min(target, car.speed + 5 * dt);
        else car.speed = Math.max(target, car.speed - 10 * dt);

        // movement — turning or straight
        if (car.turning) {
          car.turnProgress += car.speed * dt / (ROAD_W * 0.8);
          if (car.turnProgress >= 1) {
            car.direction = car.turnTarget;
            car.turning = false;
            // snap to lane
            const isNS = car.direction === 'n' || car.direction === 's';
            if (isNS) {
              const nearestRoad = Math.round(car.x / BLOCK);
              car.x = nearestRoad * BLOCK + (car.direction === 'n' ? -LANE / 2 : LANE / 2);
            } else {
              const nearestRoad = Math.round(car.z / BLOCK);
              car.z = nearestRoad * BLOCK + (car.direction === 'e' ? LANE / 2 : -LANE / 2);
            }
          } else {
            // arc through intersection
            const t = car.turnProgress;
            const fromAngle = dirAngle[car.direction];
            const toAngle = dirAngle[car.turnTarget];
            let angleDiff = toAngle - fromAngle;
            if (angleDiff > Math.PI) angleDiff -= Math.PI * 2;
            if (angleDiff < -Math.PI) angleDiff += Math.PI * 2;
            const curAngle = fromAngle + angleDiff * t;
            car.x += Math.sin(curAngle) * car.speed * dt;
            car.z += Math.cos(curAngle) * car.speed * dt;
            car.angle = curAngle;
          }
        } else {
          car.x += Math.sin(ca) * car.speed * dt;
          car.z += Math.cos(ca) * car.speed * dt;
          car.angle = ca;
        }

        // wrap around town
        if (car.x < 0) car.x += TOWN_SIZE;
        if (car.x > TOWN_SIZE) car.x -= TOWN_SIZE;
        if (car.z < 0) car.z += TOWN_SIZE;
        if (car.z > TOWN_SIZE) car.z -= TOWN_SIZE;

        // blinker animation
        if (car.mesh) {
          car.mesh.position.set(car.x, 0, car.z);
          car.mesh.rotation.y = Math.PI + (car.turning ? car.angle : ca);
          const blL = car.mesh.getObjectByName('blinkerL');
          const blR = car.mesh.getObjectByName('blinkerR');
          const blinkPhase = Math.sin(elapsed * 8) > 0;
          if (blL) (blL as THREE.Mesh).material = car.turning && blinkPhase ? blinkerOn : blinkerMatOff;
          if (blR) (blR as THREE.Mesh).material = car.turning && blinkPhase ? blinkerOn : blinkerMatOff;
        }
      }

      // ── update fires ──────────────────────────────────────
      if (role === 'fire') {
        nextFireTime -= dt;
        if (nextFireTime <= 0 && fires.filter(f => f.active).length < 3) {
          spawnFire();
          nextFireTime = 15 + Math.random() * 20;
        }

        for (const fire of fires) {
          if (!fire.active) continue;
          fire.timer += dt;

          // animate fire particles
          if (fire.particles) {
            const pos = fire.particles.geometry.attributes.position as THREE.BufferAttribute;
            for (let i = 0; i < pos.count; i++) {
              pos.setY(i, pos.getY(i) + (1 + Math.random() * 2) * dt);
              if (pos.getY(i) > fire.building.h * 0.6) {
                pos.setY(i, 0);
                pos.setX(i, (Math.random() - 0.5) * fire.building.w * 0.6);
                pos.setZ(i, (Math.random() - 0.5) * fire.building.d * 0.6);
              }
            }
            pos.needsUpdate = true;
          }
          if (fire.light) {
            fire.light.intensity = 2 + Math.sin(elapsed * 10) * 1.5;
          }

          // check if truck is near fire
          const dist = Math.sqrt((truckState.x - fire.x) ** 2 + (truckState.z - fire.z) ** 2);
          if (dist < 8 && Math.abs(truckState.speed) < 2) {
            // extinguish!
            fire.active = false;
            if (fire.particles) { scene.remove(fire.particles); fire.particles = null; }
            if (fire.light) { scene.remove(fire.light); fire.light = null; }
            const timeBonus = Math.max(0, 100 - Math.floor(fire.timer * 2));
            score += 500 + timeBonus;
            callsAnswered++;
          }
        }
      }

      // ── update pedestrians / animals ─────────────────────
      for (const ped of peds) {
        ped.waitTimer -= dt;
        if (ped.waitTimer <= 0 && ped.state === 'idle') {
          // pick new target — stay on sidewalks, cross at crosswalks
          const rnd = Math.random;
          if (rnd() < 0.3) {
            // cross to other side of road via crosswalk
            const cw = nearestCrosswalk(ped.x, ped.z);
            ped.targetX = cw.x + (rnd() < 0.5 ? -1 : 1) * (ROAD_W / 2 + 0.8);
            ped.targetZ = cw.z + (rnd() < 0.5 ? -1 : 1) * (ROAD_W / 2 + 0.8);
          } else {
            // walk along sidewalk
            ped.targetX = ped.x + (rnd() - 0.5) * 30;
            ped.targetZ = ped.z + (rnd() - 0.5) * 30;
            // keep on sidewalk side
            for (let r = 1; r < GRID; r++) {
              if (Math.abs(ped.targetX - r * BLOCK) < ROAD_W / 2) {
                ped.targetX = r * BLOCK + (ped.targetX > r * BLOCK ? 1 : -1) * (ROAD_W / 2 + 0.8);
              }
              if (Math.abs(ped.targetZ - r * BLOCK) < ROAD_W / 2) {
                ped.targetZ = r * BLOCK + (ped.targetZ > r * BLOCK ? 1 : -1) * (ROAD_W / 2 + 0.8);
              }
            }
          }
          ped.targetX = Math.max(1, Math.min(TOWN_SIZE - 1, ped.targetX));
          ped.targetZ = Math.max(1, Math.min(TOWN_SIZE - 1, ped.targetZ));
          ped.state = 'walking';
        }
        if (ped.state === 'walking') {
          const dx = ped.targetX - ped.x;
          const dz = ped.targetZ - ped.z;
          const dist = Math.sqrt(dx * dx + dz * dz);
          if (dist < 0.5) {
            ped.state = 'idle';
            ped.waitTimer = 2 + Math.random() * (ped.type === 'bird' ? 8 : 5);
          } else {
            const moveX = (dx / dist) * ped.speed * dt;
            const moveZ = (dz / dist) * ped.speed * dt;
            ped.x += moveX;
            ped.z += moveZ;
            // face direction of movement
            ped.mesh.rotation.y = Math.atan2(dx, dz);
            // walking bob
            ped.bobPhase += dt * ped.speed * 5;
            if (ped.type === 'person') {
              const bob = Math.sin(ped.bobPhase) * 0.08;
              ped.mesh.position.y = Math.abs(bob) * 0.3;
              const legL = ped.mesh.getObjectByName('legL');
              const legR = ped.mesh.getObjectByName('legR');
              const armL = ped.mesh.getObjectByName('armL');
              const armR = ped.mesh.getObjectByName('armR');
              if (legL) legL.rotation.x = bob;
              if (legR) legR.rotation.x = -bob;
              if (armL) armL.rotation.x = -bob * 0.6;
              if (armR) armR.rotation.x = bob * 0.6;
            }
          }
          ped.mesh.position.x = ped.x;
          ped.mesh.position.z = ped.z;
        }
        // birds occasionally hop
        if (ped.type === 'bird' && ped.state === 'idle') {
          ped.mesh.position.y = Math.abs(Math.sin(elapsed * 3 + ped.bobPhase)) * 0.02;
        }
      }

      // ── camera ────────────────────────────────────────────
      const camDist = cameraMode.current === 0 ? 12 : cameraMode.current === 1 ? 0 : 60;
      const camHeight = cameraMode.current === 0 ? 6 : cameraMode.current === 1 ? TRUCK_H + 0.3 : 60;
      const lookAhead = cameraMode.current === 0 ? 8 : cameraMode.current === 1 ? 20 : 0;

      if (cameraMode.current === 2) {
        // top-down
        camera.position.set(truckState.x, 60, truckState.z + 5);
        camera.lookAt(truckState.x, 0, truckState.z);
      } else if (cameraMode.current === 1) {
        // hood cam — on the truck, looking forward
        const hoodX = truckState.x + Math.sin(truckState.angle) * (TRUCK_LEN * 0.3);
        const hoodZ = truckState.z + Math.cos(truckState.angle) * (TRUCK_LEN * 0.3);
        camera.position.set(hoodX, TRUCK_H + 0.5, hoodZ);
        const lookX = truckState.x + Math.sin(truckState.angle) * 30;
        const lookZ = truckState.z + Math.cos(truckState.angle) * 30;
        camera.lookAt(lookX, TRUCK_H * 0.3, lookZ);
      } else {
        // chase cam — behind and above, follows truck rotation
        const targetCamX = truckState.x - Math.sin(truckState.angle) * 14;
        const targetCamZ = truckState.z - Math.cos(truckState.angle) * 14;
        const lerpSpeed = 1 - Math.pow(0.02, dt);
        camera.position.lerp(new THREE.Vector3(targetCamX, 7, targetCamZ), lerpSpeed);
        const lookX = truckState.x + Math.sin(truckState.angle) * 10;
        const lookZ = truckState.z + Math.cos(truckState.angle) * 10;
        camera.lookAt(lookX, 1.5, lookZ);
      }

      // move sun shadow with player
      sun.position.set(truckState.x + 80, 120, truckState.z + 60);
      sun.target.position.set(truckState.x, 0, truckState.z);
      sun.target.updateMatrixWorld();

      renderer.render(scene, camera);

      // ── HUD ───────────────────────────────────────────────
      if (hudRef.current) {
        const mph = Math.abs(truckState.speed * 2.237).toFixed(0);
        const activeFire = fires.find(f => f.active);
        let fireInfo = '';
        if (role === 'fire' && activeFire) {
          const dist = Math.sqrt((truckState.x - activeFire.x) ** 2 + (truckState.z - activeFire.z) ** 2);
          const dx = activeFire.x - truckState.x;
          const dz = activeFire.z - truckState.z;
          const dirAngle = Math.atan2(dx, dz);
          const relAngle = dirAngle - truckState.angle;
          const arrow = relAngle > 0.3 ? '→' : relAngle < -0.3 ? '←' : '↑';
          fireInfo = `<div style="color:#ff4400;font-size:16px">🔥 FIRE! ${dist.toFixed(0)}m ${arrow}</div>`;
        }
        const dmgPct = Math.round(truckState.damage * 100);
        const dmgColor = dmgPct > 60 ? '#ff4444' : dmgPct > 30 ? '#ffaa44' : '#44ff44';
        hudRef.current.innerHTML = `
          <div style="font-size:24px;font-weight:bold">${mph} mph</div>
          ${role === 'fire' ? `<div>Score: ${score} | Calls: ${callsAnswered}</div>` : ''}
          ${fireInfo}
          ${truckState.siren ? '<div style="color:#ff4444">🚨 SIREN ON</div>' : ''}
          ${dmgPct > 0 ? `<div style="color:${dmgColor}">Damage: ${dmgPct}%</div>` : ''}
        `;
      }

      // ── minimap ───────────────────────────────────────────
      const mc = minimapRef.current?.getContext('2d');
      if (mc) {
        const ms = 150;
        const mapMargin = 25;
        const totalSize = TOWN_SIZE + mapMargin * 2;
        const scale = ms / totalSize;
        const off = mapMargin * scale;
        mc.fillStyle = '#1a3a1a';
        mc.fillRect(0, 0, ms, ms);
        // highway loop
        mc.strokeStyle = '#666';
        mc.lineWidth = 3;
        mc.strokeRect((-20 + mapMargin) * scale, (-20 + mapMargin) * scale,
          (TOWN_SIZE + 40) * scale, (TOWN_SIZE + 40) * scale);
        // roads
        mc.fillStyle = '#444';
        for (let r = 1; r < GRID; r++) {
          mc.fillRect(r * BLOCK * scale + off - 1, off, 3, TOWN_SIZE * scale);
          mc.fillRect(off, r * BLOCK * scale + off - 1, TOWN_SIZE * scale, 3);
        }
        // buildings
        mc.fillStyle = '#886';
        for (const b of buildingData) {
          mc.fillRect(b.x * scale + off, b.z * scale + off, Math.max(1, b.w * scale), Math.max(1, b.d * scale));
        }
        // fires
        for (const f of fires) {
          if (f.active) {
            mc.fillStyle = '#f40';
            mc.beginPath();
            mc.arc(f.x * scale + off, f.z * scale + off, 4, 0, Math.PI * 2);
            mc.fill();
          }
        }
        // AI cars on minimap
        mc.fillStyle = '#5577cc';
        for (const car of aiCars) {
          mc.fillRect(car.x * scale + off - 1, car.z * scale + off - 1, 2, 2);
        }
        // truck
        mc.fillStyle = '#f00';
        mc.beginPath();
        mc.arc(truckState.x * scale + off, truckState.z * scale + off, 3, 0, Math.PI * 2);
        mc.fill();
        // direction indicator
        mc.strokeStyle = '#fff';
        mc.lineWidth = 1.5;
        mc.beginPath();
        mc.moveTo(truckState.x * scale + off, truckState.z * scale + off);
        mc.lineTo(
          truckState.x * scale + off + Math.sin(truckState.angle) * 8,
          truckState.z * scale + off + Math.cos(truckState.angle) * 8
        );
        mc.stroke();
      }
    }

    animId = requestAnimationFrame(loop);

    // ── resize ──────────────────────────────────────────────
    function onResize() {
      if (!mount) return;
      camera.aspect = mount.clientWidth / mount.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(mount.clientWidth, mount.clientHeight);
    }
    window.addEventListener('resize', onResize);
    window.addEventListener('keydown', handleKey);
    window.addEventListener('keyup', handleKey);

    return () => {
      cancelAnimationFrame(animId);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('keydown', handleKey);
      window.removeEventListener('keyup', handleKey);
      renderer.dispose();
      mount.removeChild(renderer.domElement);
    };
  }, [role, handleKey]);

  return (
    <div style={{ position: 'relative', width: '100%', height: '100vh', background: '#000' }}>
      <div ref={mountRef} style={{ width: '100%', height: '100%' }} />
      {/* HUD overlay */}
      <div ref={hudRef} style={{
        position: 'absolute', top: 10, left: 10, color: '#fff',
        fontFamily: 'monospace', textShadow: '0 0 4px #000',
        pointerEvents: 'none',
      }} />
      {/* minimap */}
      <canvas ref={minimapRef} width={150} height={150} style={{
        position: 'absolute', bottom: 10, right: 10,
        border: '2px solid #fff', borderRadius: 4, opacity: 0.85,
      }} />
      {/* quit button */}
      <button onClick={onQuit} style={{
        position: 'absolute', top: 10, right: 10,
        padding: '6px 12px', borderRadius: 6, border: 'none',
        background: 'rgba(0,0,0,0.6)', color: '#fff', cursor: 'pointer',
        fontSize: 14,
      }}>✕ Quit (Esc)</button>
    </div>
  );
}
