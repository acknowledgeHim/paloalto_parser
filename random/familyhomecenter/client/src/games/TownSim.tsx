import { useEffect, useRef, useCallback } from 'react';
import * as THREE from 'three';

// ── constants ───────────────────────────────────────────────
const GRID = 8;          // NxN city blocks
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
interface AICar {
  x: number; z: number;
  angle: number;
  speed: number;
  targetSpeed: number;
  color: number;
  mesh?: THREE.Group;
  turnTimer: number;
  direction: 'n' | 's' | 'e' | 'w';
}

function generateAICars(): AICar[] {
  const rand = seededRng(777);
  const carColors = [0x3366cc, 0xcc3333, 0x33aa33, 0xffaa00, 0x8833aa, 0x33aaaa, 0xaa6633, 0xeeeeee, 0x222222];
  const cars: AICar[] = [];
  const dirs: AICar['direction'][] = ['n', 's', 'e', 'w'];

  for (let i = 0; i < 20; i++) {
    const dir = dirs[Math.floor(rand() * 4)];
    let x: number, z: number, angle: number;
    if (dir === 'n' || dir === 's') {
      const col = 1 + Math.floor(rand() * (GRID - 1));
      x = col * BLOCK + (dir === 'n' ? -LANE / 2 : LANE / 2);
      z = rand() * TOWN_SIZE;
      angle = dir === 'n' ? 0 : Math.PI;
    } else {
      const row = 1 + Math.floor(rand() * (GRID - 1));
      z = row * BLOCK + (dir === 'e' ? LANE / 2 : -LANE / 2);
      x = rand() * TOWN_SIZE;
      angle = dir === 'e' ? Math.PI / 2 : -Math.PI / 2;
    }
    cars.push({
      x, z, angle, speed: 6 + rand() * 6, targetSpeed: 8 + rand() * 4,
      color: carColors[Math.floor(rand() * carColors.length)],
      turnTimer: 5 + rand() * 10, direction: dir,
    });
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
const STREET_NAMES_NS = ['Maple St', 'Oak Ave', 'Pine Rd', 'Cedar Ln', 'Elm Dr', 'Birch Way', 'Ash Blvd'];
const STREET_NAMES_EW = ['1st St', '2nd St', '3rd St', '4th St', '5th St', '6th St', '7th St'];

// ── main component ──────────────────────────────────────────
export function TownSim({ role, onQuit }: { role: 'fire' | 'free'; onQuit: () => void }) {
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

      // windows
      const winMat = new THREE.MeshBasicMaterial({ color: 0x88bbdd });
      const winDarkMat = new THREE.MeshBasicMaterial({ color: 0x334455 });
      const winRand = seededRng(Math.floor(b.x * 100 + b.z));
      const floors = Math.floor(b.h / 3.5);
      for (let f = 0; f < floors; f++) {
        const wy = 2 + f * 3.5;
        const winsPerSide = Math.max(1, Math.floor(b.w / 3));
        for (let wi = 0; wi < winsPerSide; wi++) {
          const wx = b.x + 1.5 + wi * (b.w - 2) / Math.max(winsPerSide, 1);
          const lit = winRand() < 0.6;
          // front face
          const wg = new THREE.PlaneGeometry(1, 1.2);
          const wm = new THREE.Mesh(wg, lit ? winMat : winDarkMat);
          wm.position.set(wx, wy, b.z - 0.01);
          scene.add(wm);
          // back face
          const wm2 = new THREE.Mesh(wg, lit ? winMat : winDarkMat);
          wm2.position.set(wx, wy, b.z + b.d + 0.01);
          wm2.rotation.y = Math.PI;
          scene.add(wm2);
        }
      }

      // door
      const doorMat = new THREE.MeshLambertMaterial({ color: 0x553311 });
      const door = new THREE.Mesh(new THREE.PlaneGeometry(1.2, 2.2), doorMat);
      door.position.set(b.x + b.w / 2, 1.1, b.z - 0.01);
      scene.add(door);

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
        const awnMat = new THREE.MeshLambertMaterial({ color: 0xcc4444 });
        const awn = new THREE.Mesh(awnGeo, awnMat);
        awn.position.set(b.x + b.w / 2, 2.8, b.z - 0.75);
        awn.castShadow = true;
        scene.add(awn);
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

    // ── fire truck ──────────────────────────────────────────
    const truck = new THREE.Group();

    // body
    const bodyGeo = new THREE.BoxGeometry(TRUCK_W, TRUCK_H * 0.6, TRUCK_LEN);
    const bodyMat = new THREE.MeshLambertMaterial({ color: 0xcc2222 });
    const body = new THREE.Mesh(bodyGeo, bodyMat);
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
    const windMat = new THREE.MeshBasicMaterial({ color: 0x88bbdd, transparent: true, opacity: 0.7 });
    const wind = new THREE.Mesh(windGeo, windMat);
    wind.position.set(0, TRUCK_H * 0.6 + 0.5, -TRUCK_LEN * 0.35 - 0.01);
    truck.add(wind);

    // ladder on top
    const ladderMat = new THREE.MeshLambertMaterial({ color: 0xcccccc });
    const ladder = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.15, TRUCK_LEN * 0.7), ladderMat);
    ladder.position.set(0, TRUCK_H * 0.6 + TRUCK_H * 0.45 + 0.6, TRUCK_LEN * 0.1);
    truck.add(ladder);

    // wheels
    const wheelGeo = new THREE.CylinderGeometry(0.4, 0.4, 0.3, 12);
    const wheelMat = new THREE.MeshLambertMaterial({ color: 0x222222 });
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
    const sirenRed = new THREE.Mesh(new THREE.SphereGeometry(0.2), new THREE.MeshBasicMaterial({ color: 0xff0000 }));
    sirenRed.position.set(-0.4, TRUCK_H + 0.6, -TRUCK_LEN * 0.15);
    truck.add(sirenRed);
    const sirenBlue = new THREE.Mesh(new THREE.SphereGeometry(0.2), new THREE.MeshBasicMaterial({ color: 0x0044ff }));
    sirenBlue.position.set(0.4, TRUCK_H + 0.6, -TRUCK_LEN * 0.15);
    truck.add(sirenBlue);

    // headlight beams
    const spotL = new THREE.SpotLight(0xffffcc, 2, 40, 0.4, 0.5);
    spotL.position.set(-0.6, TRUCK_H * 0.3 + 0.5, -TRUCK_LEN / 2);
    spotL.target.position.set(-0.6, 0, -TRUCK_LEN / 2 - 20);
    truck.add(spotL);
    truck.add(spotL.target);
    const spotR = spotL.clone();
    spotR.position.set(0.6, TRUCK_H * 0.3 + 0.5, -TRUCK_LEN / 2);
    truck.add(spotR);

    // start position (middle of a road)
    const truckState = {
      x: 2 * BLOCK, z: 1.5 * BLOCK,
      angle: 0, speed: 0, steer: 0,
      siren: false, sirenTime: 0,
    };
    truck.position.set(truckState.x, 0, truckState.z);
    scene.add(truck);

    // ── AI cars ─────────────────────────────────────────────
    const aiCars = generateAICars();
    const carBodyGeo = new THREE.BoxGeometry(1.8, 1, 3.5);
    const carTopGeo = new THREE.BoxGeometry(1.4, 0.7, 2);
    const carWheelGeo = new THREE.CylinderGeometry(0.3, 0.3, 0.2, 8);

    for (const car of aiCars) {
      const g = new THREE.Group();
      const cMat = new THREE.MeshLambertMaterial({ color: car.color });
      const cBody = new THREE.Mesh(carBodyGeo, cMat);
      cBody.position.y = 0.7;
      cBody.castShadow = true;
      g.add(cBody);
      const cTop = new THREE.Mesh(carTopGeo, cMat);
      cTop.position.set(0, 1.3, -0.2);
      cTop.castShadow = true;
      g.add(cTop);
      // windshield
      const cWind = new THREE.Mesh(new THREE.PlaneGeometry(1.3, 0.6), windMat);
      cWind.position.set(0, 1.2, -1.21);
      g.add(cWind);
      // wheels
      for (const [wx, wz] of [[-0.8, -1], [0.8, -1], [-0.8, 1], [0.8, 1]]) {
        const wh = new THREE.Mesh(carWheelGeo, wheelMat);
        wh.rotation.z = Math.PI / 2;
        wh.position.set(wx, 0.3, wz);
        g.add(wh);
      }
      // taillights
      const tailMat = new THREE.MeshBasicMaterial({ color: 0xcc0000 });
      for (const sx of [-0.6, 0.6]) {
        const tl2 = new THREE.Mesh(new THREE.SphereGeometry(0.1), tailMat);
        tl2.position.set(sx, 0.7, 1.76);
        g.add(tl2);
      }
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
    for (let i = 0; i < 100; i++) {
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
          truckState.speed *= 0.3;
        }
      }

      // truck-to-car collision
      for (const car of aiCars) {
        const cdx = truckState.x - car.x;
        const cdz = truckState.z - car.z;
        const cDist = Math.sqrt(cdx * cdx + cdz * cdz);
        if (cDist < 3 && cDist > 0.01) {
          const pushX = cdx / cDist * 3;
          const pushZ = cdz / cDist * 3;
          truckState.x = car.x + pushX;
          truckState.z = car.z + pushZ;
          truckState.speed *= 0.5;
          car.speed *= 0.3;
        }
      }

      truck.position.set(truckState.x, 0, truckState.z);
      truck.rotation.y = Math.PI + truckState.angle;

      // siren toggle
      if (keys.space) {
        truckState.siren = !truckState.siren;
        keys.space = false;
      }
      truckState.sirenTime += dt;
      if (truckState.siren) {
        const phase = Math.sin(truckState.sirenTime * 6) > 0;
        (sirenRed.material as THREE.MeshBasicMaterial).color.setHex(phase ? 0xff0000 : 0x440000);
        (sirenBlue.material as THREE.MeshBasicMaterial).color.setHex(phase ? 0x000044 : 0x0044ff);
      } else {
        (sirenRed.material as THREE.MeshBasicMaterial).color.setHex(0x440000);
        (sirenBlue.material as THREE.MeshBasicMaterial).color.setHex(0x001144);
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
      for (const car of aiCars) {
        // check traffic light
        let shouldStop = false;
        for (const tl of trafficLights) {
          const dist = Math.sqrt((car.x - tl.x) ** 2 + (car.z - tl.z) ** 2);
          if (dist < ROAD_W + 2) {
            const isNS = car.direction === 'n' || car.direction === 's';
            if ((isNS && !tl.nsGreen) || (!isNS && tl.nsGreen)) {
              shouldStop = true;
            }
          }
        }

        // check for cars ahead — slow down to avoid collision
        for (const other of aiCars) {
          if (other === car) continue;
          const dx = other.x - car.x;
          const dz = other.z - car.z;
          const dist = Math.sqrt(dx * dx + dz * dz);
          if (dist < 5) {
            // check if other car is ahead of us
            const ahead = Math.sin(dirAngle[car.direction]) * dx + Math.cos(dirAngle[car.direction]) * dz;
            if (ahead > 0 && ahead < 5) shouldStop = true;
          }
        }

        // check for truck ahead
        const tdx = truckState.x - car.x;
        const tdz = truckState.z - car.z;
        const tDist = Math.sqrt(tdx * tdx + tdz * tdz);
        if (tDist < 5) {
          const tAhead = Math.sin(dirAngle[car.direction]) * tdx + Math.cos(dirAngle[car.direction]) * tdz;
          if (tAhead > 0 && tAhead < 5) shouldStop = true;
        }

        const target = shouldStop ? 0 : car.targetSpeed;
        if (car.speed < target) car.speed = Math.min(target, car.speed + 5 * dt);
        else car.speed = Math.max(target, car.speed - 8 * dt);

        car.x += Math.sin(dirAngle[car.direction]) * car.speed * dt;
        car.z += Math.cos(dirAngle[car.direction]) * car.speed * dt;

        // wrap around town
        if (car.x < 0) car.x += TOWN_SIZE;
        if (car.x > TOWN_SIZE) car.x -= TOWN_SIZE;
        if (car.z < 0) car.z += TOWN_SIZE;
        if (car.z > TOWN_SIZE) car.z -= TOWN_SIZE;

        if (car.mesh) {
          car.mesh.position.set(car.x, 0, car.z);
          car.mesh.rotation.y = Math.PI + dirAngle[car.direction];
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
        hudRef.current.innerHTML = `
          <div style="font-size:24px;font-weight:bold">${mph} mph</div>
          ${role === 'fire' ? `<div>Score: ${score} | Calls: ${callsAnswered}</div>` : ''}
          ${fireInfo}
          ${truckState.siren ? '<div style="color:#ff4444">🚨 SIREN ON</div>' : ''}
        `;
      }

      // ── minimap ───────────────────────────────────────────
      const mc = minimapRef.current?.getContext('2d');
      if (mc) {
        const ms = 150;
        const scale = ms / TOWN_SIZE;
        mc.fillStyle = '#1a3a1a';
        mc.fillRect(0, 0, ms, ms);
        // roads
        mc.fillStyle = '#444';
        for (let r = 1; r < GRID; r++) {
          mc.fillRect(r * BLOCK * scale - 1, 0, 3, ms);
          mc.fillRect(0, r * BLOCK * scale - 1, ms, 3);
        }
        // buildings
        mc.fillStyle = '#886';
        for (const b of buildingData) {
          mc.fillRect(b.x * scale, b.z * scale, Math.max(1, b.w * scale), Math.max(1, b.d * scale));
        }
        // fires
        for (const f of fires) {
          if (f.active) {
            mc.fillStyle = '#f40';
            mc.beginPath();
            mc.arc(f.x * scale, f.z * scale, 4, 0, Math.PI * 2);
            mc.fill();
          }
        }
        // truck
        mc.fillStyle = '#f00';
        mc.beginPath();
        mc.arc(truckState.x * scale, truckState.z * scale, 3, 0, Math.PI * 2);
        mc.fill();
        // direction indicator
        mc.strokeStyle = '#fff';
        mc.lineWidth = 1.5;
        mc.beginPath();
        mc.moveTo(truckState.x * scale, truckState.z * scale);
        mc.lineTo(
          truckState.x * scale + Math.sin(truckState.angle) * 8,
          truckState.z * scale + Math.cos(truckState.angle) * 8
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
