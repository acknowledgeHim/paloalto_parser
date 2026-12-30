// raccoonSprites.ts — Smooth high-res sprites drawn directly on the game canvas

type C = CanvasRenderingContext2D;

function circ(c: C, x: number, y: number, r: number) {
  c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fill();
}
function elli(c: C, x: number, y: number, rx: number, ry: number) {
  c.beginPath(); c.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2); c.fill();
}
function tri(c: C, x1: number, y1: number, x2: number, y2: number, x3: number, y3: number) {
  c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.lineTo(x3, y3); c.closePath(); c.fill();
}

function expandHex(h: string): [number, number, number] {
  let s = h.startsWith('#') ? h.slice(1) : h;
  if (s.length === 3) s = s[0]+s[0]+s[1]+s[1]+s[2]+s[2];
  return [parseInt(s.slice(0,2),16), parseInt(s.slice(2,4),16), parseInt(s.slice(4,6),16)];
}
function darken(hex: string, amt: number): string {
  const [r,g,b] = expandHex(hex);
  return `rgb(${Math.max(0,r-amt)},${Math.max(0,g-amt)},${Math.max(0,b-amt)})`;
}
function lighten(hex: string, amt: number): string {
  const [r,g,b] = expandHex(hex);
  return `rgb(${Math.min(255,r+amt)},${Math.min(255,g+amt)},${Math.min(255,b+amt)})`;
}

// ── Raccoon player ──────────────────────────────────────────────

export type RaccoonFrame = 'stand' | 'walk1' | 'walk2' | 'jump' | 'duck';

export function drawRaccoonSprite(
  c: C, gx: number, gy: number, gw: number, gh: number,
  color: string, frame: RaccoonFrame, flip: boolean,
) {
  c.save();
  if (flip) {
    c.translate(gx + gw, gy);
    c.scale(-1, 1);
  } else {
    c.translate(gx, gy);
  }
  // draw in normalized space: 0,0 to gw,gh
  const w = gw, h = gh;
  const cx = w * 0.5;
  const fur = color;
  const furDark = darken(fur, 45);
  const furLight = lighten(fur, 55);
  const belly = lighten(fur, 90);
  const mask = '#1e1e28';
  const muzzle = lighten(fur, 100);

  const big = gh > 20;
  const isDuck = frame === 'duck';

  if (isDuck) {
    // squished duck pose: compress body downward
    const headR = w * 0.34;
    const headCY = h * 0.55;
    // tail (behind)
    c.fillStyle = furLight; elli(c, w * 0.85, h * 0.6, w * 0.08, h * 0.06);
    c.fillStyle = '#303038'; elli(c, w * 0.9, h * 0.58, w * 0.06, h * 0.05);
    // body — wide and flat
    c.fillStyle = fur; elli(c, cx, h * 0.7, w * 0.38, h * 0.18);
    c.fillStyle = belly; elli(c, cx, h * 0.72, w * 0.22, h * 0.12);
    // head — lowered
    c.fillStyle = fur; circ(c, cx, headCY, headR);
    c.fillStyle = furLight; circ(c, cx, headCY + headR * 0.1, headR * 0.75);
    // ears
    tri(c, cx - headR * 0.65, headCY - headR * 0.3, cx - headR * 0.85, headCY - headR - headR * 0.3, cx - headR * 0.1, headCY - headR * 0.5);
    tri(c, cx + headR * 0.65, headCY - headR * 0.3, cx + headR * 0.85, headCY - headR - headR * 0.3, cx + headR * 0.1, headCY - headR * 0.5);
    c.fillStyle = '#c88';
    tri(c, cx - headR * 0.6, headCY - headR * 0.35, cx - headR * 0.75, headCY - headR - headR * 0.15, cx - headR * 0.2, headCY - headR * 0.5);
    tri(c, cx + headR * 0.6, headCY - headR * 0.35, cx + headR * 0.75, headCY - headR - headR * 0.15, cx + headR * 0.2, headCY - headR * 0.5);
    // mask
    c.fillStyle = mask; elli(c, cx, headCY - headR * 0.15, headR * 0.95, headR * 0.32);
    // eyes
    const eyeSpacing = headR * 0.4, eyeR = headR * 0.22;
    c.fillStyle = '#fff';
    elli(c, cx - eyeSpacing, headCY - headR * 0.15, eyeR * 1.1, eyeR * 1.3);
    elli(c, cx + eyeSpacing, headCY - headR * 0.15, eyeR * 1.1, eyeR * 1.3);
    c.fillStyle = '#111';
    circ(c, cx - eyeSpacing + eyeR * 0.15, headCY - headR * 0.15 + eyeR * 0.15, eyeR * 0.55);
    circ(c, cx + eyeSpacing + eyeR * 0.15, headCY - headR * 0.15 + eyeR * 0.15, eyeR * 0.55);
    // muzzle & nose
    c.fillStyle = muzzle; elli(c, cx, headCY + headR * 0.35, headR * 0.45, headR * 0.3);
    c.fillStyle = '#222'; elli(c, cx, headCY + headR * 0.18, headR * 0.12, headR * 0.09);
    // feet poking out
    c.fillStyle = '#353540';
    elli(c, cx - w * 0.2, h * 0.88, w * 0.1, h * 0.05);
    elli(c, cx + w * 0.2, h * 0.88, w * 0.1, h * 0.05);
    c.restore();
    return;
  }

  const headR = w * 0.36;
  const headCY = big ? h * 0.18 : h * 0.28;

  // ── tail (behind body) ──
  const tailBaseX = w * 0.82;
  const tailBaseY = big ? h * 0.55 : h * 0.5;
  c.lineWidth = w * 0.08;
  c.lineCap = 'round';
  for (let i = 5; i >= 0; i--) {
    c.strokeStyle = i % 2 === 0 ? furLight : '#303038';
    const seg = i / 5;
    const tx = tailBaseX + seg * w * 0.25;
    const ty = tailBaseY - seg * h * 0.2 + Math.sin(seg * 3) * h * 0.04;
    c.beginPath();
    c.arc(tx, ty, w * 0.04 + (5 - i) * w * 0.005, 0, Math.PI * 2);
    c.fill();
  }

  // ── body ──
  c.fillStyle = fur;
  elli(c, cx, big ? h * 0.52 : h * 0.55, w * 0.34, big ? h * 0.25 : h * 0.2);
  // belly highlight
  c.fillStyle = belly;
  elli(c, cx, big ? h * 0.55 : h * 0.58, w * 0.2, big ? h * 0.18 : h * 0.14);
  // body shadow
  c.fillStyle = furDark;
  elli(c, cx + w * 0.15, big ? h * 0.52 : h * 0.55, w * 0.08, big ? h * 0.2 : h * 0.15);

  // ── legs ──
  const legY = big ? h * 0.72 : h * 0.7;
  const footY = big ? h * 0.85 : h * 0.82;
  const legSpread = w * 0.18;
  const walk1 = frame === 'walk1';
  const walk2 = frame === 'walk2';
  const jumping = frame === 'jump';

  const lOff = walk1 ? -h * 0.04 : walk2 ? h * 0.03 : 0;
  const rOff = walk1 ? h * 0.03 : walk2 ? -h * 0.04 : 0;

  if (jumping) {
    // tucked legs
    c.fillStyle = fur;
    elli(c, cx - legSpread, legY + h * 0.02, w * 0.1, h * 0.06);
    elli(c, cx + legSpread, legY + h * 0.02, w * 0.1, h * 0.06);
    c.fillStyle = '#353540';
    elli(c, cx - legSpread, legY + h * 0.06, w * 0.1, h * 0.04);
    elli(c, cx + legSpread, legY + h * 0.06, w * 0.1, h * 0.04);
  } else {
    // left leg
    c.fillStyle = fur;
    c.fillRect(cx - legSpread - w * 0.06, legY + lOff, w * 0.13, footY - legY);
    c.fillStyle = '#353540';
    elli(c, cx - legSpread, footY + lOff, w * 0.09, h * 0.04);
    // right leg
    c.fillStyle = fur;
    c.fillRect(cx + legSpread - w * 0.06, legY + rOff, w * 0.13, footY - legY);
    c.fillStyle = '#353540';
    elli(c, cx + legSpread, footY + rOff, w * 0.09, h * 0.04);
  }

  // ── arms ──
  if (jumping) {
    c.fillStyle = fur;
    // arms up
    c.fillRect(cx - w * 0.38, h * 0.25, w * 0.1, h * 0.12);
    c.fillRect(cx + w * 0.28, h * 0.25, w * 0.1, h * 0.12);
    c.fillStyle = '#353540';
    circ(c, cx - w * 0.33, h * 0.24, w * 0.05);
    circ(c, cx + w * 0.33, h * 0.24, w * 0.05);
  } else {
    c.fillStyle = fur;
    const aOff1 = walk1 ? h * 0.02 : walk2 ? -h * 0.02 : 0;
    const aOff2 = walk1 ? -h * 0.02 : walk2 ? h * 0.02 : 0;
    c.fillRect(cx - w * 0.38, h * 0.38 + aOff1, w * 0.09, h * 0.15);
    c.fillRect(cx + w * 0.29, h * 0.38 + aOff2, w * 0.09, h * 0.15);
    c.fillStyle = '#353540';
    circ(c, cx - w * 0.34, h * 0.54 + aOff1, w * 0.04);
    circ(c, cx + w * 0.34, h * 0.54 + aOff2, w * 0.04);
  }

  // ── head ──
  c.fillStyle = fur;
  circ(c, cx, headCY, headR);

  // lighter face area
  c.fillStyle = furLight;
  circ(c, cx, headCY + headR * 0.1, headR * 0.75);

  // ears
  const earW = headR * 0.5;
  const earH = headR * 0.7;
  c.fillStyle = fur;
  tri(c, cx - headR * 0.65, headCY - headR * 0.3, cx - headR * 0.85, headCY - headR - earH * 0.4, cx - headR * 0.1, headCY - headR * 0.5);
  tri(c, cx + headR * 0.65, headCY - headR * 0.3, cx + headR * 0.85, headCY - headR - earH * 0.4, cx + headR * 0.1, headCY - headR * 0.5);
  c.fillStyle = '#c88';
  tri(c, cx - headR * 0.6, headCY - headR * 0.35, cx - headR * 0.75, headCY - headR - earH * 0.25, cx - headR * 0.2, headCY - headR * 0.5);
  tri(c, cx + headR * 0.6, headCY - headR * 0.35, cx + headR * 0.75, headCY - headR - earH * 0.25, cx + headR * 0.2, headCY - headR * 0.5);

  // mask band across eyes
  c.fillStyle = mask;
  const maskY = headCY - headR * 0.15;
  elli(c, cx, maskY, headR * 0.95, headR * 0.32);

  // eyes (in mask)
  const eyeSpacing = headR * 0.4;
  const eyeR = headR * 0.22;
  c.fillStyle = '#fff';
  elli(c, cx - eyeSpacing, maskY, eyeR * 1.1, eyeR * 1.3);
  elli(c, cx + eyeSpacing, maskY, eyeR * 1.1, eyeR * 1.3);
  // pupils
  c.fillStyle = '#111';
  circ(c, cx - eyeSpacing + eyeR * 0.15, maskY + eyeR * 0.15, eyeR * 0.55);
  circ(c, cx + eyeSpacing + eyeR * 0.15, maskY + eyeR * 0.15, eyeR * 0.55);
  // eye shine
  c.fillStyle = '#fff';
  circ(c, cx - eyeSpacing - eyeR * 0.25, maskY - eyeR * 0.3, eyeR * 0.25);
  circ(c, cx + eyeSpacing - eyeR * 0.25, maskY - eyeR * 0.3, eyeR * 0.25);

  // muzzle
  c.fillStyle = muzzle;
  elli(c, cx, headCY + headR * 0.35, headR * 0.45, headR * 0.3);

  // nose
  c.fillStyle = '#222';
  elli(c, cx, headCY + headR * 0.18, headR * 0.12, headR * 0.09);

  // mouth
  c.strokeStyle = '#555';
  c.lineWidth = headR * 0.04;
  c.beginPath();
  c.moveTo(cx, headCY + headR * 0.26);
  c.lineTo(cx - headR * 0.12, headCY + headR * 0.4);
  c.moveTo(cx, headCY + headR * 0.26);
  c.lineTo(cx + headR * 0.12, headCY + headR * 0.4);
  c.stroke();

  // forehead highlight
  c.fillStyle = 'rgba(255,255,255,0.15)';
  elli(c, cx, headCY - headR * 0.45, headR * 0.3, headR * 0.15);

  c.restore();
}

// ── Enemy drawing ───────────────────────────────────────────────

export function drawEnemySprite(
  c: C, gx: number, gy: number, ew: number, eh: number,
  subKind: string, flip: boolean, frame = 0, vy = 0,
) {
  c.save();
  if (flip) {
    c.translate(gx + ew, gy);
    c.scale(-1, 1);
  } else {
    c.translate(gx, gy);
  }
  const w = ew, h = eh;

  switch (subKind) {
    case 'rat': drawRat(c, w, h); break;
    case 'cat': drawCat(c, w, h, vy !== 0); break;
    case 'possum': drawPossum(c, w, h); break;
    case 'crow': drawCrow(c, w, h); break;
    case 'snake': drawSnake(c, w, h); break;
    case 'bat': drawBat(c, w, h); break;
    case 'crab': drawCrab(c, w, h); break;
    case 'scorpion': drawScorpion(c, w, h); break;
    case 'yeti': drawYeti(c, w, h); break;
    case 'monkey': drawMonkey(c, w, h); break;
    case 'fish': drawFish(c, w, h); break;
    case 'eagle': drawEagle(c, w, h); break;
    case 'turtle': drawTurtle(c, w, h); break;
    case 'shell': drawShell(c, w, h); break;
    case 'skunk': drawSkunk(c, w, h); break;
    case 'garbage': drawGarbage(c, w, h, frame); break;
    case 'snowball': drawProjectile(c, w, h, '#dde8f0'); break;
    case 'coconut': drawProjectile(c, w, h, '#a07040'); break;
    default:
      if (subKind.startsWith('boss_')) drawBoss(c, w, h, subKind);
      else drawRat(c, w, h);
  }
  c.restore();
}

function drawRat(c: C, w: number, h: number) {
  const cx = w * 0.45, cy = h * 0.55;
  // body
  c.fillStyle = '#8a8a8a';
  elli(c, cx, cy, w * 0.35, h * 0.25);
  c.fillStyle = '#777';
  elli(c, cx, cy + h * 0.05, w * 0.28, h * 0.18);
  // head
  c.fillStyle = '#999';
  circ(c, w * 0.2, h * 0.4, w * 0.2);
  // snout
  c.fillStyle = '#aaa';
  elli(c, w * 0.08, h * 0.45, w * 0.1, h * 0.07);
  c.fillStyle = '#d88';
  circ(c, w * 0.02, h * 0.42, w * 0.035);
  // ears
  c.fillStyle = '#daa';
  circ(c, w * 0.15, h * 0.22, w * 0.1);
  circ(c, w * 0.32, h * 0.18, w * 0.1);
  // eyes
  c.fillStyle = '#f33';
  circ(c, w * 0.18, h * 0.37, w * 0.05);
  c.fillStyle = '#fff';
  circ(c, w * 0.16, h * 0.35, w * 0.02);
  // teeth
  c.fillStyle = '#ffe';
  c.fillRect(w * 0.07, h * 0.5, w * 0.04, h * 0.08);
  c.fillRect(w * 0.12, h * 0.5, w * 0.04, h * 0.08);
  // tail
  c.strokeStyle = '#c89';
  c.lineWidth = w * 0.03;
  c.lineCap = 'round';
  c.beginPath(); c.moveTo(w * 0.8, h * 0.55);
  c.quadraticCurveTo(w, h * 0.3, w * 0.9, h * 0.15);
  c.stroke();
  // feet
  c.fillStyle = '#c89';
  elli(c, w * 0.3, h * 0.78, w * 0.07, h * 0.04);
  elli(c, w * 0.6, h * 0.78, w * 0.07, h * 0.04);
}

function drawCat(c: C, w: number, h: number, jumping: boolean) {
  const cx = w * 0.5, cy = h * 0.55;
  if (jumping) {
    // DANGER STATE: puffed up, red-tinted, claws out, fur spiked
    // puffed body (bigger)
    c.fillStyle = '#e06030';
    elli(c, cx, cy, w * 0.42, h * 0.3);
    // fur spikes around body
    c.fillStyle = '#c04020';
    for (let a = 0; a < 8; a++) {
      const angle = (a / 8) * Math.PI * 2;
      const sx = cx + Math.cos(angle) * w * 0.38;
      const sy = cy + Math.sin(angle) * h * 0.26;
      tri(c, sx, sy, sx + Math.cos(angle) * w * 0.12, sy + Math.sin(angle) * h * 0.1,
          sx + Math.cos(angle + 0.5) * w * 0.06, sy + Math.sin(angle + 0.5) * h * 0.06);
    }
    // angry head
    c.fillStyle = '#e06030'; circ(c, cx, h * 0.28, w * 0.27);
    // pointy ears
    c.fillStyle = '#e06030';
    tri(c, w * 0.26, h * 0.18, w * 0.18, h * -0.02, w * 0.38, h * 0.08);
    tri(c, w * 0.74, h * 0.18, w * 0.82, h * -0.02, w * 0.62, h * 0.08);
    c.fillStyle = '#f44';
    tri(c, w * 0.28, h * 0.18, w * 0.22, h * 0.04, w * 0.36, h * 0.1);
    tri(c, w * 0.72, h * 0.18, w * 0.78, h * 0.04, w * 0.64, h * 0.1);
    // angry eyes — wide, red
    c.fillStyle = '#ff0'; elli(c, w * 0.38, h * 0.26, w * 0.09, h * 0.09);
    elli(c, w * 0.62, h * 0.26, w * 0.09, h * 0.09);
    c.fillStyle = '#f00'; elli(c, w * 0.38, h * 0.26, w * 0.04, h * 0.08);
    elli(c, w * 0.62, h * 0.26, w * 0.04, h * 0.08);
    // angry eyebrows
    c.strokeStyle = '#811'; c.lineWidth = w * 0.04;
    c.beginPath(); c.moveTo(w * 0.28, h * 0.2); c.lineTo(w * 0.44, h * 0.17); c.stroke();
    c.beginPath(); c.moveTo(w * 0.72, h * 0.2); c.lineTo(w * 0.56, h * 0.17); c.stroke();
    // open mouth with fangs
    c.fillStyle = '#811'; elli(c, cx, h * 0.38, w * 0.1, h * 0.06);
    c.fillStyle = '#fff'; tri(c, w * 0.44, h * 0.35, w * 0.46, h * 0.42, w * 0.48, h * 0.35);
    tri(c, w * 0.56, h * 0.35, w * 0.54, h * 0.42, w * 0.52, h * 0.35);
    // extended claws
    c.strokeStyle = '#fff'; c.lineWidth = w * 0.02;
    c.beginPath(); c.moveTo(w * 0.15, h * 0.75); c.lineTo(w * 0.08, h * 0.88); c.moveTo(w * 0.2, h * 0.75); c.lineTo(w * 0.15, h * 0.88);
    c.moveTo(w * 0.85, h * 0.75); c.lineTo(w * 0.92, h * 0.88); c.moveTo(w * 0.8, h * 0.75); c.lineTo(w * 0.85, h * 0.88); c.stroke();
    // puffed tail
    c.fillStyle = '#c04020'; c.lineWidth = w * 0.08;
    c.beginPath(); c.moveTo(w * 0.82, h * 0.55);
    c.quadraticCurveTo(w * 1.1, h * 0.2, w * 0.95, h * 0.05); c.quadraticCurveTo(w * 0.85, h * 0.3, w * 0.78, h * 0.5); c.closePath(); c.fill();
  } else {
    // NORMAL STATE
    c.fillStyle = '#d88040'; elli(c, cx, cy, w * 0.35, h * 0.25);
    c.fillStyle = '#b06028';
    for (let i = 0; i < 3; i++) c.fillRect(w * 0.25 + i * w * 0.15, h * 0.38, w * 0.06, h * 0.2);
    c.fillStyle = '#d88040'; circ(c, cx, h * 0.3, w * 0.25);
    c.fillStyle = '#d88040';
    tri(c, w * 0.28, h * 0.2, w * 0.22, h * 0.02, w * 0.38, h * 0.1);
    tri(c, w * 0.72, h * 0.2, w * 0.78, h * 0.02, w * 0.62, h * 0.1);
    c.fillStyle = '#eaa';
    tri(c, w * 0.3, h * 0.2, w * 0.24, h * 0.06, w * 0.37, h * 0.12);
    tri(c, w * 0.7, h * 0.2, w * 0.76, h * 0.06, w * 0.63, h * 0.12);
    c.fillStyle = '#8f8'; elli(c, w * 0.4, h * 0.28, w * 0.07, h * 0.08); elli(c, w * 0.6, h * 0.28, w * 0.07, h * 0.08);
    c.fillStyle = '#111'; elli(c, w * 0.4, h * 0.28, w * 0.025, h * 0.07); elli(c, w * 0.6, h * 0.28, w * 0.025, h * 0.07);
    c.fillStyle = '#d88'; tri(c, w * 0.47, h * 0.35, w * 0.53, h * 0.35, w * 0.5, h * 0.38);
    c.strokeStyle = '#ccc'; c.lineWidth = w * 0.015;
    c.beginPath();
    c.moveTo(w * 0.3, h * 0.34); c.lineTo(w * 0.05, h * 0.3); c.moveTo(w * 0.3, h * 0.37); c.lineTo(w * 0.05, h * 0.4);
    c.moveTo(w * 0.7, h * 0.34); c.lineTo(w * 0.95, h * 0.3); c.moveTo(w * 0.7, h * 0.37); c.lineTo(w * 0.95, h * 0.4);
    c.stroke();
    c.fillStyle = '#b06028'; elli(c, w * 0.32, h * 0.82, w * 0.08, h * 0.05); elli(c, w * 0.68, h * 0.82, w * 0.08, h * 0.05);
    c.strokeStyle = '#d88040'; c.lineWidth = w * 0.06; c.lineCap = 'round';
    c.beginPath(); c.moveTo(w * 0.82, h * 0.6); c.quadraticCurveTo(w, h * 0.35, w * 0.9, h * 0.2); c.stroke();
  }
}

function drawPossum(c: C, w: number, h: number) {
  c.fillStyle = '#b0b0b0';
  elli(c, w * 0.5, h * 0.55, w * 0.35, h * 0.25);
  c.fillStyle = '#ccc';
  circ(c, w * 0.25, h * 0.4, w * 0.2);
  c.fillStyle = '#ddd';
  elli(c, w * 0.1, h * 0.45, w * 0.12, h * 0.06);
  c.fillStyle = '#d88'; circ(c, w * 0.02, h * 0.43, w * 0.04);
  c.fillStyle = '#222'; circ(c, w * 0.22, h * 0.35, w * 0.04);
  c.fillStyle = '#daa'; circ(c, w * 0.15, h * 0.2, w * 0.08); circ(c, w * 0.35, h * 0.17, w * 0.08);
  c.strokeStyle = '#d8b'; c.lineWidth = w * 0.03; c.lineCap = 'round';
  c.beginPath(); c.moveTo(w * 0.8, h * 0.55); c.quadraticCurveTo(w, h * 0.2, w * 0.85, h * 0.05); c.stroke();
  c.fillStyle = '#888'; elli(c, w * 0.3, h * 0.78, w * 0.06, h * 0.04); elli(c, w * 0.6, h * 0.78, w * 0.06, h * 0.04);
}

function drawCrow(c: C, w: number, h: number) {
  c.fillStyle = '#1a1a2a';
  elli(c, w * 0.5, h * 0.55, w * 0.2, h * 0.25);
  c.fillStyle = '#252538';
  tri(c, w * 0.35, h * 0.4, w * 0.02, h * 0.15, w * 0.1, h * 0.65);
  tri(c, w * 0.65, h * 0.4, w * 0.98, h * 0.15, w * 0.9, h * 0.65);
  c.fillStyle = '#333';
  tri(c, w * 0.35, h * 0.42, w * 0.06, h * 0.2, w * 0.15, h * 0.6);
  tri(c, w * 0.65, h * 0.42, w * 0.94, h * 0.2, w * 0.85, h * 0.6);
  c.fillStyle = '#1a1a2a'; circ(c, w * 0.5, h * 0.28, w * 0.17);
  c.fillStyle = '#e8a800'; tri(c, w * 0.38, h * 0.3, w * 0.28, h * 0.38, w * 0.38, h * 0.4);
  c.fillStyle = '#ff0'; circ(c, w * 0.55, h * 0.22, w * 0.05);
  c.fillStyle = '#111'; circ(c, w * 0.55, h * 0.22, w * 0.025);
  c.fillStyle = '#e8a800';
  c.fillRect(w * 0.42, h * 0.75, w * 0.03, h * 0.15);
  c.fillRect(w * 0.52, h * 0.75, w * 0.03, h * 0.15);
}

function drawSnake(c: C, w: number, h: number) {
  c.strokeStyle = '#3a8030'; c.lineWidth = h * 0.3; c.lineCap = 'round';
  c.beginPath(); c.moveTo(w * 0.05, h * 0.6);
  c.bezierCurveTo(w * 0.2, h * 0.2, w * 0.35, h * 0.9, w * 0.55, h * 0.4);
  c.bezierCurveTo(w * 0.7, h * 0.1, w * 0.8, h * 0.8, w * 0.85, h * 0.4);
  c.stroke();
  c.strokeStyle = '#286020'; c.lineWidth = h * 0.12;
  c.beginPath(); c.moveTo(w * 0.05, h * 0.6);
  c.bezierCurveTo(w * 0.2, h * 0.2, w * 0.35, h * 0.9, w * 0.55, h * 0.4);
  c.bezierCurveTo(w * 0.7, h * 0.1, w * 0.8, h * 0.8, w * 0.85, h * 0.4);
  c.stroke();
  c.fillStyle = '#3a8030'; circ(c, w * 0.9, h * 0.4, w * 0.1);
  c.fillStyle = '#ff0'; circ(c, w * 0.92, h * 0.35, w * 0.03);
  c.fillStyle = '#111'; elli(c, w * 0.92, h * 0.35, w * 0.01, w * 0.025);
  c.strokeStyle = '#f44'; c.lineWidth = w * 0.015;
  c.beginPath(); c.moveTo(w * 0.98, h * 0.42); c.lineTo(w, h * 0.5); c.moveTo(w * 0.98, h * 0.42); c.lineTo(w * 0.96, h * 0.48); c.stroke();
}

function drawBat(c: C, w: number, h: number) {
  c.fillStyle = '#553355';
  tri(c, w * 0.35, h * 0.4, w * 0.02, h * 0.1, w * 0.08, h * 0.7);
  tri(c, w * 0.65, h * 0.4, w * 0.98, h * 0.1, w * 0.92, h * 0.7);
  c.fillStyle = '#442244';
  tri(c, w * 0.35, h * 0.42, w * 0.06, h * 0.15, w * 0.12, h * 0.6);
  tri(c, w * 0.65, h * 0.42, w * 0.94, h * 0.15, w * 0.88, h * 0.6);
  c.fillStyle = '#553355'; elli(c, w * 0.5, h * 0.45, w * 0.18, h * 0.25);
  circ(c, w * 0.5, h * 0.25, w * 0.14);
  c.fillStyle = '#664466';
  tri(c, w * 0.38, h * 0.2, w * 0.35, h * 0.02, w * 0.45, h * 0.1);
  tri(c, w * 0.62, h * 0.2, w * 0.65, h * 0.02, w * 0.55, h * 0.1);
  c.fillStyle = '#f44'; circ(c, w * 0.43, h * 0.24, w * 0.04); circ(c, w * 0.57, h * 0.24, w * 0.04);
  c.fillStyle = '#ff8'; circ(c, w * 0.42, h * 0.22, w * 0.015); circ(c, w * 0.56, h * 0.22, w * 0.015);
  c.fillStyle = '#fff'; c.fillRect(w * 0.46, h * 0.32, w * 0.025, h * 0.06); c.fillRect(w * 0.5, h * 0.32, w * 0.025, h * 0.06);
}

function drawCrab(c: C, w: number, h: number) {
  c.fillStyle = '#d44'; elli(c, w * 0.5, h * 0.55, w * 0.33, h * 0.25);
  c.fillStyle = '#f66'; elli(c, w * 0.5, h * 0.5, w * 0.25, h * 0.15);
  c.fillStyle = '#d44'; circ(c, w * 0.08, h * 0.3, w * 0.12); circ(c, w * 0.92, h * 0.3, w * 0.12);
  c.fillStyle = '#a22'; c.fillRect(w * 0.02, h * 0.26, w * 0.08, h * 0.03); c.fillRect(w * 0.88, h * 0.26, w * 0.08, h * 0.03);
  c.strokeStyle = '#c33'; c.lineWidth = w * 0.03;
  c.beginPath(); c.moveTo(w * 0.2, h * 0.35); c.lineTo(w * 0.12, h * 0.35); c.moveTo(w * 0.8, h * 0.35); c.lineTo(w * 0.88, h * 0.35); c.stroke();
  c.strokeStyle = '#c33'; c.lineWidth = w * 0.02;
  c.beginPath(); c.moveTo(w * 0.35, h * 0.35); c.lineTo(w * 0.3, h * 0.08); c.moveTo(w * 0.65, h * 0.35); c.lineTo(w * 0.7, h * 0.08); c.stroke();
  c.fillStyle = '#111'; circ(c, w * 0.3, h * 0.08, w * 0.04); circ(c, w * 0.7, h * 0.08, w * 0.04);
  c.fillStyle = '#fff'; circ(c, w * 0.29, h * 0.07, w * 0.015); circ(c, w * 0.69, h * 0.07, w * 0.015);
  c.strokeStyle = '#c33'; c.lineWidth = w * 0.015;
  for (let i = 0; i < 3; i++) {
    c.beginPath(); c.moveTo(w * (0.25 + i * 0.08), h * 0.75); c.lineTo(w * (0.2 + i * 0.06), h * 0.95); c.stroke();
    c.beginPath(); c.moveTo(w * (0.75 - i * 0.08), h * 0.75); c.lineTo(w * (0.8 - i * 0.06), h * 0.95); c.stroke();
  }
}

function drawScorpion(c: C, w: number, h: number) {
  c.fillStyle = '#a06030'; elli(c, w * 0.35, h * 0.6, w * 0.2, h * 0.15); elli(c, w * 0.5, h * 0.6, w * 0.15, h * 0.14);
  c.fillStyle = '#b87040'; circ(c, w * 0.2, h * 0.55, w * 0.13);
  c.fillStyle = '#a06030'; circ(c, w * 0.05, h * 0.3, w * 0.08); circ(c, w * 0.22, h * 0.25, w * 0.08);
  c.strokeStyle = '#a06030'; c.lineWidth = w * 0.04; c.lineCap = 'round';
  c.beginPath(); c.moveTo(w * 0.1, h * 0.4); c.lineTo(w * 0.05, h * 0.3); c.stroke();
  c.beginPath(); c.moveTo(w * 0.25, h * 0.4); c.lineTo(w * 0.22, h * 0.25); c.stroke();
  c.strokeStyle = '#a06030'; c.lineWidth = w * 0.05;
  c.beginPath(); c.moveTo(w * 0.6, h * 0.6); c.quadraticCurveTo(w * 0.8, h * 0.6, w * 0.88, h * 0.3); c.quadraticCurveTo(w * 0.9, h * 0.1, w * 0.82, h * 0.05); c.stroke();
  c.fillStyle = '#f44'; circ(c, w * 0.82, h * 0.05, w * 0.05);
  c.fillStyle = '#f44'; circ(c, w * 0.15, h * 0.5, w * 0.03); circ(c, w * 0.26, h * 0.48, w * 0.03);
  c.strokeStyle = '#886040'; c.lineWidth = w * 0.015;
  for (let i = 0; i < 4; i++) { c.beginPath(); c.moveTo(w * (0.28 + i * 0.1), h * 0.72); c.lineTo(w * (0.24 + i * 0.1), h * 0.92); c.stroke(); }
}

function drawYeti(c: C, w: number, h: number) {
  c.fillStyle = '#e0e8f0'; elli(c, w * 0.5, h * 0.55, w * 0.35, h * 0.3);
  c.fillStyle = '#c8d4e0';
  for (let i = 0; i < 5; i++) c.fillRect(w * (0.22 + i * 0.1), h * (0.4 + (i % 3) * 0.03), w * 0.06, h * 0.08);
  c.fillStyle = '#d8e0ec'; elli(c, w * 0.5, h * 0.6, w * 0.22, h * 0.2);
  c.fillStyle = '#e0e8f0'; circ(c, w * 0.5, h * 0.22, w * 0.24);
  c.fillStyle = '#a0a8b0';
  tri(c, w * 0.3, h * 0.15, w * 0.2, h * 0.0, w * 0.37, h * 0.06);
  tri(c, w * 0.7, h * 0.15, w * 0.8, h * 0.0, w * 0.63, h * 0.06);
  c.fillStyle = '#48f'; circ(c, w * 0.4, h * 0.21, w * 0.06); circ(c, w * 0.6, h * 0.21, w * 0.06);
  c.fillStyle = '#112'; circ(c, w * 0.4, h * 0.21, w * 0.03); circ(c, w * 0.6, h * 0.21, w * 0.03);
  c.fillStyle = '#446'; elli(c, w * 0.5, h * 0.3, w * 0.1, h * 0.04);
  c.fillStyle = '#fff';
  tri(c, w * 0.42, h * 0.3, w * 0.45, h * 0.28, w * 0.44, h * 0.3);
  tri(c, w * 0.58, h * 0.3, w * 0.55, h * 0.28, w * 0.56, h * 0.3);
  c.fillStyle = '#d8e0ec';
  elli(c, w * 0.12, h * 0.5, w * 0.08, h * 0.2); elli(c, w * 0.88, h * 0.5, w * 0.08, h * 0.2);
  c.fillStyle = '#445';
  for (let i = 0; i < 3; i++) { c.fillRect(w * (0.07 + i * 0.03), h * 0.68, w * 0.02, h * 0.04); c.fillRect(w * (0.84 + i * 0.03), h * 0.68, w * 0.02, h * 0.04); }
  c.fillStyle = '#d0d8e8'; elli(c, w * 0.32, h * 0.82, w * 0.1, h * 0.07); elli(c, w * 0.68, h * 0.82, w * 0.1, h * 0.07);
}

function drawMonkey(c: C, w: number, h: number) {
  c.fillStyle = '#8b5e3c'; elli(c, w * 0.5, h * 0.6, w * 0.3, h * 0.25);
  c.fillStyle = '#d8b888'; elli(c, w * 0.5, h * 0.6, w * 0.18, h * 0.18);
  c.fillStyle = '#8b5e3c'; circ(c, w * 0.5, h * 0.28, w * 0.24);
  c.fillStyle = '#d8b888'; circ(c, w * 0.5, h * 0.33, w * 0.17);
  c.fillStyle = '#fff'; circ(c, w * 0.4, h * 0.25, w * 0.06); circ(c, w * 0.6, h * 0.25, w * 0.06);
  c.fillStyle = '#311'; circ(c, w * 0.4, h * 0.25, w * 0.03); circ(c, w * 0.6, h * 0.25, w * 0.03);
  c.fillStyle = '#654'; circ(c, w * 0.46, h * 0.37, w * 0.025); circ(c, w * 0.54, h * 0.37, w * 0.025);
  c.strokeStyle = '#654'; c.lineWidth = w * 0.02;
  c.beginPath(); c.arc(w * 0.5, h * 0.37, w * 0.08, 0.2, Math.PI - 0.2); c.stroke();
  c.fillStyle = '#8b5e3c'; circ(c, w * 0.26, h * 0.28, w * 0.08); circ(c, w * 0.74, h * 0.28, w * 0.08);
  c.fillStyle = '#d8b888'; circ(c, w * 0.26, h * 0.28, w * 0.04); circ(c, w * 0.74, h * 0.28, w * 0.04);
  c.fillStyle = '#6b4e2c'; elli(c, w * 0.35, h * 0.85, w * 0.08, h * 0.04); elli(c, w * 0.65, h * 0.85, w * 0.08, h * 0.04);
  c.strokeStyle = '#8b5e3c'; c.lineWidth = w * 0.04; c.lineCap = 'round';
  c.beginPath(); c.moveTo(w * 0.78, h * 0.65); c.quadraticCurveTo(w * 0.95, h * 0.4, w * 0.88, h * 0.2); c.quadraticCurveTo(w * 0.85, h * 0.15, w * 0.82, h * 0.18); c.stroke();
}

function drawFish(c: C, w: number, h: number) {
  c.fillStyle = '#4488cc'; elli(c, w * 0.5, h * 0.5, w * 0.38, h * 0.3);
  c.fillStyle = '#3366aa'; elli(c, w * 0.5, h * 0.4, w * 0.3, h * 0.15);
  c.fillStyle = '#88bbee'; elli(c, w * 0.5, h * 0.6, w * 0.25, h * 0.12);
  c.fillStyle = '#3366aa'; tri(c, w * 0.82, h * 0.5, w * 0.98, h * 0.2, w * 0.98, h * 0.8);
  tri(c, w * 0.35, h * 0.22, w * 0.55, h * 0.02, w * 0.6, h * 0.22);
  c.fillStyle = '#5599cc'; tri(c, w * 0.35, h * 0.6, w * 0.22, h * 0.78, w * 0.42, h * 0.78);
  c.fillStyle = '#fff'; circ(c, w * 0.28, h * 0.42, w * 0.08);
  c.fillStyle = '#111'; circ(c, w * 0.28, h * 0.42, w * 0.035);
  c.fillStyle = '#fff'; circ(c, w * 0.26, h * 0.4, w * 0.015);
  c.strokeStyle = 'rgba(255,255,255,0.2)'; c.lineWidth = w * 0.015;
  for (let i = 0; i < 4; i++) { c.beginPath(); c.arc(w * (0.35 + i * 0.1), h * 0.5, w * 0.07, 0, Math.PI); c.stroke(); }
}

function drawEagle(c: C, w: number, h: number) {
  c.fillStyle = '#5c3c20';
  tri(c, w * 0.35, h * 0.4, w * 0.02, h * 0.08, w * 0.1, h * 0.7);
  tri(c, w * 0.65, h * 0.4, w * 0.98, h * 0.08, w * 0.9, h * 0.7);
  c.fillStyle = '#6b4c30';
  tri(c, w * 0.35, h * 0.42, w * 0.06, h * 0.14, w * 0.15, h * 0.6);
  tri(c, w * 0.65, h * 0.42, w * 0.94, h * 0.14, w * 0.85, h * 0.6);
  c.fillStyle = '#5c3c20'; elli(c, w * 0.5, h * 0.52, w * 0.2, h * 0.25);
  c.fillStyle = '#f0f0f0'; circ(c, w * 0.5, h * 0.25, w * 0.17);
  c.fillStyle = '#e8a800'; tri(c, w * 0.38, h * 0.28, w * 0.28, h * 0.35, w * 0.38, h * 0.4);
  c.fillStyle = '#cc8800'; c.fillRect(w * 0.28, h * 0.33, w * 0.1, h * 0.025);
  c.fillStyle = '#ff8'; circ(c, w * 0.56, h * 0.22, w * 0.045);
  c.fillStyle = '#111'; circ(c, w * 0.56, h * 0.22, w * 0.02);
  c.fillStyle = '#e8a800';
  for (let i = 0; i < 3; i++) { c.fillRect(w * (0.4 + i * 0.04), h * 0.78, w * 0.02, h * 0.12); c.fillRect(w * (0.56 + i * 0.04), h * 0.78, w * 0.02, h * 0.12); }
  c.fillStyle = '#f0f0f0'; tri(c, w * 0.44, h * 0.72, w * 0.4, h * 0.92, w * 0.6, h * 0.92);
}

function drawTurtle(c: C, w: number, h: number) {
  const cx = w * 0.5;
  // shell (big dome)
  c.fillStyle = '#2a9a2a'; elli(c, cx, h * 0.45, w * 0.4, h * 0.35);
  // shell pattern — hexagonal plates
  c.fillStyle = '#1a7a1a'; elli(c, cx, h * 0.4, w * 0.22, h * 0.18);
  c.strokeStyle = '#0a6a0a'; c.lineWidth = w * 0.02;
  c.beginPath(); c.ellipse(cx, h * 0.45, w * 0.38, h * 0.33, 0, 0, Math.PI * 2); c.stroke();
  c.beginPath(); c.ellipse(cx, h * 0.4, w * 0.22, h * 0.18, 0, 0, Math.PI * 2); c.stroke();
  // shell highlight
  c.fillStyle = 'rgba(255,255,255,0.15)'; elli(c, cx - w * 0.08, h * 0.3, w * 0.12, h * 0.1);
  // shell rim
  c.fillStyle = '#f0d060'; elli(c, cx, h * 0.72, w * 0.38, h * 0.06);
  // head (big, round, cute)
  c.fillStyle = '#3ab83a'; circ(c, w * 0.12, h * 0.5, w * 0.16);
  // big cartoon eyes
  c.fillStyle = '#fff'; circ(c, w * 0.08, h * 0.44, w * 0.08); circ(c, w * 0.18, h * 0.44, w * 0.06);
  c.fillStyle = '#111'; circ(c, w * 0.08, h * 0.45, w * 0.04); circ(c, w * 0.18, h * 0.45, w * 0.03);
  c.fillStyle = '#fff'; circ(c, w * 0.07, h * 0.42, w * 0.015); circ(c, w * 0.17, h * 0.42, w * 0.012);
  // cute smile
  c.strokeStyle = '#1a7a1a'; c.lineWidth = w * 0.02;
  c.beginPath(); c.arc(w * 0.12, h * 0.52, w * 0.06, 0.1, Math.PI - 0.1); c.stroke();
  // stubby legs
  c.fillStyle = '#3ab83a';
  elli(c, w * 0.26, h * 0.78, w * 0.08, h * 0.07);
  elli(c, w * 0.72, h * 0.78, w * 0.08, h * 0.07);
  // little tail
  c.fillStyle = '#3ab83a'; tri(c, w * 0.88, h * 0.55, w * 0.98, h * 0.5, w * 0.92, h * 0.6);
}

function drawShell(c: C, w: number, h: number) {
  const cx = w * 0.5;
  // shell on its side — spinning
  c.fillStyle = '#2a9a2a'; elli(c, cx, h * 0.5, w * 0.44, h * 0.4);
  // shell pattern
  c.fillStyle = '#1a7a1a'; elli(c, cx, h * 0.45, w * 0.25, h * 0.2);
  c.strokeStyle = '#0a6a0a'; c.lineWidth = w * 0.025;
  c.beginPath(); c.ellipse(cx, h * 0.5, w * 0.42, h * 0.38, 0, 0, Math.PI * 2); c.stroke();
  c.beginPath(); c.ellipse(cx, h * 0.45, w * 0.25, h * 0.2, 0, 0, Math.PI * 2); c.stroke();
  // shell rim
  c.fillStyle = '#f0d060'; elli(c, cx, h * 0.82, w * 0.4, h * 0.06);
  // highlight
  c.fillStyle = 'rgba(255,255,255,0.18)'; elli(c, cx - w * 0.1, h * 0.3, w * 0.14, h * 0.12);
}

function drawSkunk(c: C, w: number, h: number) {
  const cx = w * 0.4;
  // big bushy tail — the signature feature, curves up and over the body
  c.fillStyle = '#1a1a1a';
  c.beginPath();
  c.moveTo(w * 0.55, h * 0.65);
  c.bezierCurveTo(w * 0.9, h * 0.5, w * 0.95, h * 0.05, w * 0.55, h * 0.02);
  c.bezierCurveTo(w * 0.75, h * 0.15, w * 0.7, h * 0.55, w * 0.45, h * 0.6);
  c.closePath(); c.fill();
  // tail white stripe
  c.fillStyle = '#f0f0f0';
  c.beginPath();
  c.moveTo(w * 0.52, h * 0.62);
  c.bezierCurveTo(w * 0.82, h * 0.48, w * 0.85, h * 0.1, w * 0.58, h * 0.06);
  c.bezierCurveTo(w * 0.72, h * 0.18, w * 0.68, h * 0.5, w * 0.47, h * 0.58);
  c.closePath(); c.fill();
  // body — low and hunched
  c.fillStyle = '#1a1a1a'; elli(c, cx, h * 0.7, w * 0.32, h * 0.22);
  // white back stripes (two V-shaped stripes from head down back)
  c.fillStyle = '#f0f0f0';
  c.beginPath(); c.moveTo(cx, h * 0.38);
  c.lineTo(cx - w * 0.12, h * 0.88); c.lineTo(cx - w * 0.06, h * 0.88);
  c.lineTo(cx, h * 0.5);
  c.lineTo(cx, h * 0.88); c.lineTo(cx + w * 0.06, h * 0.88);
  c.closePath(); c.fill();
  // head — small, pointy snout
  c.fillStyle = '#1a1a1a'; elli(c, cx, h * 0.42, w * 0.18, h * 0.14);
  // white face stripe (triangle from forehead to nose)
  c.fillStyle = '#f0f0f0';
  c.beginPath(); c.moveTo(cx - w * 0.06, h * 0.3); c.lineTo(cx + w * 0.06, h * 0.3);
  c.lineTo(cx + w * 0.02, h * 0.5); c.lineTo(cx - w * 0.02, h * 0.5); c.closePath(); c.fill();
  // beady eyes
  c.fillStyle = '#ff3333'; circ(c, cx - w * 0.09, h * 0.39, w * 0.04);
  circ(c, cx + w * 0.09, h * 0.39, w * 0.04);
  c.fillStyle = '#fff'; circ(c, cx - w * 0.1, h * 0.38, w * 0.015);
  circ(c, cx + w * 0.08, h * 0.38, w * 0.015);
  // pink nose at tip of snout
  c.fillStyle = '#ff8899'; circ(c, cx, h * 0.5, w * 0.035);
  // little ears
  c.fillStyle = '#1a1a1a';
  tri(c, cx - w * 0.15, h * 0.35, cx - w * 0.08, h * 0.35, cx - w * 0.12, h * 0.25);
  tri(c, cx + w * 0.15, h * 0.35, cx + w * 0.08, h * 0.35, cx + w * 0.12, h * 0.25);
  // feet
  c.fillStyle = '#111';
  elli(c, cx - w * 0.18, h * 0.9, w * 0.08, h * 0.06);
  elli(c, cx + w * 0.18, h * 0.9, w * 0.08, h * 0.06);
}

function drawGarbage(c: C, w: number, h: number, frame: number) {
  c.save();
  c.translate(w * 0.5, h * 0.5);
  c.rotate(frame * 6);
  c.translate(-w * 0.5, -h * 0.5);
  // crumpled brown bag
  c.fillStyle = '#8a7a50';
  c.beginPath();
  c.moveTo(w * 0.15, h * 0.3); c.lineTo(w * 0.3, h * 0.1);
  c.lineTo(w * 0.7, h * 0.15); c.lineTo(w * 0.85, h * 0.35);
  c.lineTo(w * 0.8, h * 0.75); c.lineTo(w * 0.55, h * 0.9);
  c.lineTo(w * 0.2, h * 0.8); c.closePath(); c.fill();
  // crumple lines
  c.strokeStyle = '#6a5a30'; c.lineWidth = 0.5;
  c.beginPath(); c.moveTo(w * 0.3, h * 0.3); c.lineTo(w * 0.6, h * 0.5); c.stroke();
  c.beginPath(); c.moveTo(w * 0.4, h * 0.6); c.lineTo(w * 0.7, h * 0.4); c.stroke();
  // green splotch (old food)
  c.fillStyle = '#6a8a40'; circ(c, w * 0.45, h * 0.45, w * 0.12);
  c.restore();
}

function drawProjectile(c: C, w: number, h: number, color: string) {
  c.fillStyle = color; circ(c, w * 0.5, h * 0.5, w * 0.4);
  c.fillStyle = lighten(color, 60); circ(c, w * 0.35, h * 0.35, w * 0.15);
}

// ── Boss sprites ────────────────────────────────────────────────

function drawBoss(c: C, w: number, h: number, name: string) {
  const cx = w * 0.5;
  switch (name) {
    case 'boss_trash': {
      c.fillStyle = '#556'; elli(c, cx, h * 0.55, w * 0.38, h * 0.3);
      c.fillStyle = '#445'; elli(c, cx, h * 0.57, w * 0.3, h * 0.22);
      c.fillStyle = '#667'; elli(c, cx, h * 0.2, w * 0.42, h * 0.1);
      c.fillStyle = '#f44'; circ(c, w * 0.35, h * 0.45, w * 0.06); circ(c, w * 0.65, h * 0.45, w * 0.06);
      c.fillStyle = '#fff'; circ(c, w * 0.35, h * 0.45, w * 0.03); circ(c, w * 0.65, h * 0.45, w * 0.03);
      c.fillStyle = '#445'; elli(c, cx, h * 0.6, w * 0.12, h * 0.04);
      c.fillStyle = '#fff';
      for (let i = 0; i < 4; i++) tri(c, w * (0.4 + i * 0.05), h * 0.58, w * (0.42 + i * 0.05), h * 0.56, w * (0.41 + i * 0.05), h * 0.6);
      c.fillStyle = '#556'; elli(c, w * 0.12, h * 0.5, w * 0.07, h * 0.18); elli(c, w * 0.88, h * 0.5, w * 0.07, h * 0.18);
      c.fillStyle = '#445'; elli(c, w * 0.3, h * 0.85, w * 0.1, h * 0.06); elli(c, w * 0.7, h * 0.85, w * 0.1, h * 0.06);
      break;
    }
    case 'boss_scrap': {
      c.fillStyle = '#998866'; elli(c, cx, h * 0.2, w * 0.3, h * 0.15);
      c.fillStyle = '#bbaa88'; elli(c, cx, h * 0.2, w * 0.22, h * 0.1);
      c.fillStyle = '#f44'; circ(c, w * 0.4, h * 0.2, w * 0.04); circ(c, w * 0.6, h * 0.2, w * 0.04);
      c.fillStyle = '#887766'; elli(c, cx, h * 0.55, w * 0.38, h * 0.25);
      c.fillStyle = '#776655'; elli(c, cx, h * 0.57, w * 0.25, h * 0.15);
      c.fillStyle = '#aaa'; circ(c, w * 0.3, h * 0.48, w * 0.025); circ(c, w * 0.7, h * 0.48, w * 0.025);
      c.fillStyle = '#888'; elli(c, w * 0.12, h * 0.5, w * 0.06, h * 0.15); elli(c, w * 0.88, h * 0.5, w * 0.06, h * 0.15);
      c.fillStyle = '#555'; elli(c, w * 0.3, h * 0.85, w * 0.1, h * 0.06); elli(c, w * 0.68, h * 0.85, w * 0.1, h * 0.06);
      break;
    }
    case 'boss_pharaoh': {
      c.fillStyle = '#daa520'; tri(c, w * 0.15, h * 0.3, cx, h * 0.0, w * 0.85, h * 0.3); elli(c, cx, h * 0.32, w * 0.4, h * 0.08);
      c.fillStyle = '#c89060'; elli(c, cx, h * 0.3, w * 0.22, h * 0.15);
      c.fillStyle = '#fff'; elli(c, w * 0.42, h * 0.28, w * 0.04, h * 0.03); elli(c, w * 0.58, h * 0.28, w * 0.04, h * 0.03);
      c.fillStyle = '#0a8'; circ(c, w * 0.42, h * 0.28, w * 0.02); circ(c, w * 0.58, h * 0.28, w * 0.02);
      c.fillStyle = '#daa520'; elli(c, cx, h * 0.6, w * 0.35, h * 0.22);
      c.fillStyle = '#2255aa'; c.fillRect(w * 0.18, h * 0.52, w * 0.64, h * 0.025); c.fillRect(w * 0.18, h * 0.62, w * 0.64, h * 0.025);
      c.fillStyle = '#daa520'; c.fillRect(w * 0.06, h * 0.2, w * 0.03, h * 0.65);
      c.fillStyle = '#ff0'; circ(c, w * 0.075, h * 0.18, w * 0.05);
      c.fillStyle = '#daa520'; elli(c, w * 0.35, h * 0.85, w * 0.08, h * 0.05); elli(c, w * 0.65, h * 0.85, w * 0.08, h * 0.05);
      break;
    }
    case 'boss_bear': {
      c.fillStyle = '#e0e8f0'; elli(c, cx, h * 0.55, w * 0.38, h * 0.28);
      c.fillStyle = '#d0d8e8'; elli(c, cx, h * 0.58, w * 0.22, h * 0.18);
      c.fillStyle = '#e0e8f0'; circ(c, cx, h * 0.22, w * 0.22);
      c.fillStyle = '#e0e8f0'; circ(c, w * 0.32, h * 0.1, w * 0.08); circ(c, w * 0.68, h * 0.1, w * 0.08);
      c.fillStyle = '#d0a0a0'; circ(c, w * 0.32, h * 0.1, w * 0.04); circ(c, w * 0.68, h * 0.1, w * 0.04);
      c.fillStyle = '#44f'; circ(c, w * 0.42, h * 0.2, w * 0.045); circ(c, w * 0.58, h * 0.2, w * 0.045);
      c.fillStyle = '#111'; circ(c, w * 0.42, h * 0.2, w * 0.02); circ(c, w * 0.58, h * 0.2, w * 0.02);
      c.fillStyle = '#222'; elli(c, cx, h * 0.28, w * 0.05, h * 0.025);
      c.fillStyle = '#d8e0ec'; elli(c, w * 0.12, h * 0.5, w * 0.07, h * 0.18); elli(c, w * 0.88, h * 0.5, w * 0.07, h * 0.18);
      c.fillStyle = '#d0d8e8'; elli(c, w * 0.32, h * 0.85, w * 0.1, h * 0.06); elli(c, w * 0.68, h * 0.85, w * 0.1, h * 0.06);
      break;
    }
    case 'boss_ape': {
      c.fillStyle = '#6b4428'; elli(c, cx, h * 0.55, w * 0.4, h * 0.28);
      c.fillStyle = '#d8b888'; elli(c, cx, h * 0.58, w * 0.22, h * 0.18);
      c.fillStyle = '#6b4428'; circ(c, cx, h * 0.2, w * 0.22);
      c.fillStyle = '#d8b888'; circ(c, cx, h * 0.25, w * 0.15);
      c.fillStyle = '#5a3418'; elli(c, cx, h * 0.1, w * 0.2, h * 0.03);
      c.fillStyle = '#fff'; circ(c, w * 0.42, h * 0.18, w * 0.05); circ(c, w * 0.58, h * 0.18, w * 0.05);
      c.fillStyle = '#311'; circ(c, w * 0.42, h * 0.18, w * 0.025); circ(c, w * 0.58, h * 0.18, w * 0.025);
      c.fillStyle = '#654'; circ(c, w * 0.47, h * 0.26, w * 0.015); circ(c, w * 0.53, h * 0.26, w * 0.015);
      c.fillStyle = '#6b4428'; elli(c, w * 0.08, h * 0.48, w * 0.06, h * 0.22); elli(c, w * 0.92, h * 0.48, w * 0.06, h * 0.22);
      c.fillStyle = '#5a3418'; circ(c, w * 0.08, h * 0.72, w * 0.06); circ(c, w * 0.92, h * 0.72, w * 0.06);
      c.fillStyle = '#5a3418'; elli(c, w * 0.32, h * 0.85, w * 0.1, h * 0.06); elli(c, w * 0.68, h * 0.85, w * 0.1, h * 0.06);
      break;
    }
    case 'boss_kraken': {
      c.fillStyle = '#334466'; circ(c, cx, h * 0.28, w * 0.28);
      c.fillStyle = '#445588'; circ(c, cx, h * 0.26, w * 0.22);
      c.fillStyle = '#ff0'; circ(c, w * 0.4, h * 0.25, w * 0.07); circ(c, w * 0.6, h * 0.25, w * 0.07);
      c.fillStyle = '#111'; elli(c, w * 0.4, h * 0.25, w * 0.02, w * 0.05); elli(c, w * 0.6, h * 0.25, w * 0.02, w * 0.05);
      c.strokeStyle = '#445588'; c.lineWidth = w * 0.04; c.lineCap = 'round';
      const angles = [-0.8, -0.4, 0, 0.4, 0.8];
      for (const a of angles) {
        const sx = cx + Math.sin(a) * w * 0.2;
        c.beginPath(); c.moveTo(sx, h * 0.45);
        c.quadraticCurveTo(sx + Math.sin(a) * w * 0.1, h * 0.65, sx + Math.sin(a + 0.3) * w * 0.08, h * 0.85);
        c.stroke();
      }
      c.fillStyle = '#556699'; tri(c, cx, h * 0.0, w * 0.38, h * 0.12, w * 0.62, h * 0.12);
      break;
    }
    case 'boss_storm': {
      c.fillStyle = '#556';
      circ(c, w * 0.35, h * 0.3, w * 0.2); circ(c, w * 0.65, h * 0.3, w * 0.2); circ(c, cx, h * 0.25, w * 0.25);
      c.fillStyle = '#667'; circ(c, w * 0.42, h * 0.22, w * 0.14); circ(c, w * 0.58, h * 0.22, w * 0.14);
      c.fillStyle = '#fff'; circ(c, w * 0.4, h * 0.3, w * 0.06); circ(c, w * 0.6, h * 0.3, w * 0.06);
      c.fillStyle = '#f44'; circ(c, w * 0.4, h * 0.3, w * 0.03); circ(c, w * 0.6, h * 0.3, w * 0.03);
      c.strokeStyle = '#334'; c.lineWidth = w * 0.025;
      c.beginPath(); c.moveTo(w * 0.32, h * 0.24); c.lineTo(w * 0.46, h * 0.27); c.stroke();
      c.beginPath(); c.moveTo(w * 0.68, h * 0.24); c.lineTo(w * 0.54, h * 0.27); c.stroke();
      c.fillStyle = '#ff0';
      tri(c, w * 0.3, h * 0.5, w * 0.38, h * 0.5, w * 0.33, h * 0.65);
      tri(c, w * 0.33, h * 0.62, w * 0.4, h * 0.62, w * 0.28, h * 0.85);
      tri(c, w * 0.65, h * 0.5, w * 0.72, h * 0.5, w * 0.68, h * 0.65);
      tri(c, w * 0.68, h * 0.62, w * 0.74, h * 0.62, w * 0.63, h * 0.85);
      c.fillStyle = '#8af';
      for (let i = 0; i < 4; i++) elli(c, w * (0.25 + i * 0.15), h * (0.82 + (i % 2) * 0.06), w * 0.015, h * 0.04);
      break;
    }
  }
}

// ── Item sprites ────────────────────────────────────────────────

export function drawItemSprite(c: C, gx: number, gy: number, gw: number, gh: number, type: string) {
  c.save();
  c.translate(gx, gy);
  const w = gw, h = gh;
  switch (type) {
    case 'pizza': {
      // pizza slice — grow big
      c.fillStyle = '#e8c040';
      c.beginPath(); c.moveTo(w * 0.5, h * 0.1); c.lineTo(w * 0.1, h * 0.85); c.lineTo(w * 0.9, h * 0.85); c.closePath(); c.fill();
      // crust
      c.fillStyle = '#c89830';
      c.beginPath(); c.moveTo(w * 0.1, h * 0.85); c.quadraticCurveTo(w * 0.5, h * 0.95, w * 0.9, h * 0.85); c.lineTo(w * 0.1, h * 0.85); c.closePath(); c.fill();
      // cheese
      c.fillStyle = '#f0d050'; elli(c, w * 0.5, h * 0.55, w * 0.25, h * 0.2);
      // pepperoni
      c.fillStyle = '#c03020'; circ(c, w * 0.4, h * 0.45, w * 0.07);
      circ(c, w * 0.6, h * 0.55, w * 0.06); circ(c, w * 0.45, h * 0.68, w * 0.07);
      break;
    }
    case 'hot_dog': {
      // hot dog — laser power
      // bun
      c.fillStyle = '#d8a848';
      c.beginPath(); c.moveTo(w * 0.1, h * 0.5);
      c.quadraticCurveTo(w * 0.1, h * 0.25, w * 0.3, h * 0.25);
      c.lineTo(w * 0.7, h * 0.25); c.quadraticCurveTo(w * 0.9, h * 0.25, w * 0.9, h * 0.5);
      c.quadraticCurveTo(w * 0.9, h * 0.75, w * 0.7, h * 0.75);
      c.lineTo(w * 0.3, h * 0.75); c.quadraticCurveTo(w * 0.1, h * 0.75, w * 0.1, h * 0.5);
      c.closePath(); c.fill();
      // sausage poking out
      c.fillStyle = '#c06040'; elli(c, w * 0.5, h * 0.5, w * 0.42, h * 0.15);
      c.fillStyle = '#d87050'; elli(c, w * 0.5, h * 0.47, w * 0.38, h * 0.08);
      // mustard zigzag
      c.strokeStyle = '#f0d020'; c.lineWidth = w * 0.04;
      c.beginPath(); c.moveTo(w * 0.2, h * 0.48);
      for (let i = 0; i < 5; i++) c.lineTo(w * (0.25 + i * 0.12), h * (i % 2 === 0 ? 0.42 : 0.54));
      c.stroke();
      break;
    }
    case 'cake': {
      // cake slice — invincibility
      c.fillStyle = '#f0a0b0'; c.fillRect(w * 0.15, h * 0.3, w * 0.7, h * 0.5);
      // layers
      c.fillStyle = '#fff'; c.fillRect(w * 0.15, h * 0.45, w * 0.7, h * 0.04);
      c.fillRect(w * 0.15, h * 0.6, w * 0.7, h * 0.04);
      // frosting on top
      c.fillStyle = '#fff';
      c.beginPath(); c.moveTo(w * 0.1, h * 0.3);
      c.quadraticCurveTo(w * 0.25, h * 0.2, w * 0.35, h * 0.3);
      c.quadraticCurveTo(w * 0.5, h * 0.18, w * 0.65, h * 0.3);
      c.quadraticCurveTo(w * 0.75, h * 0.2, w * 0.9, h * 0.3);
      c.lineTo(w * 0.1, h * 0.3); c.closePath(); c.fill();
      // cherry on top
      c.fillStyle = '#e03030'; circ(c, w * 0.5, h * 0.18, w * 0.08);
      c.fillStyle = '#ff5050'; circ(c, w * 0.48, h * 0.15, w * 0.03);
      // cherry stem
      c.strokeStyle = '#2a8a2a'; c.lineWidth = w * 0.02;
      c.beginPath(); c.moveTo(w * 0.5, h * 0.12); c.quadraticCurveTo(w * 0.55, h * 0.05, w * 0.58, h * 0.08); c.stroke();
      break;
    }
    case 'taco': {
      // taco — tail power
      c.fillStyle = '#d8a040';
      c.beginPath(); c.moveTo(w * 0.1, h * 0.75);
      c.quadraticCurveTo(w * 0.5, h * 0.1, w * 0.9, h * 0.75);
      c.closePath(); c.fill();
      // shell edge
      c.strokeStyle = '#b88030'; c.lineWidth = w * 0.03;
      c.beginPath(); c.moveTo(w * 0.1, h * 0.75);
      c.quadraticCurveTo(w * 0.5, h * 0.1, w * 0.9, h * 0.75); c.stroke();
      // fillings — lettuce
      c.fillStyle = '#44aa44';
      c.beginPath(); c.moveTo(w * 0.2, h * 0.6);
      c.quadraticCurveTo(w * 0.3, h * 0.45, w * 0.4, h * 0.55);
      c.quadraticCurveTo(w * 0.5, h * 0.4, w * 0.6, h * 0.55);
      c.quadraticCurveTo(w * 0.7, h * 0.45, w * 0.8, h * 0.6);
      c.lineTo(w * 0.8, h * 0.7); c.lineTo(w * 0.2, h * 0.7); c.closePath(); c.fill();
      // meat
      c.fillStyle = '#b06040'; elli(c, w * 0.5, h * 0.62, w * 0.25, h * 0.08);
      // cheese
      c.fillStyle = '#f0d040'; elli(c, w * 0.45, h * 0.55, w * 0.15, h * 0.06);
      // tomato bits
      c.fillStyle = '#e04040'; circ(c, w * 0.38, h * 0.5, w * 0.04); circ(c, w * 0.6, h * 0.52, w * 0.035);
      break;
    }
    case 'oneup': {
      // 1UP apple
      c.fillStyle = '#44dd44'; circ(c, w * 0.5, h * 0.55, w * 0.35);
      c.fillStyle = '#66ff66'; circ(c, w * 0.42, h * 0.45, w * 0.15);
      // stem
      c.fillStyle = '#885522'; c.fillRect(w * 0.47, h * 0.12, w * 0.06, h * 0.2);
      // leaf
      c.fillStyle = '#228822'; elli(c, w * 0.6, h * 0.18, w * 0.1, h * 0.06);
      // 1UP text
      c.fillStyle = '#fff'; c.font = `bold ${w * 0.3}px sans-serif`; c.fillText('1UP', w * 0.18, h * 0.65);
      break;
    }
    default:
      c.fillStyle = '#888'; circ(c, w * 0.5, h * 0.5, w * 0.38);
      c.fillStyle = '#aaa'; circ(c, w * 0.42, h * 0.4, w * 0.18);
  }
  c.restore();
}

export function walkFrame(time: number, vx: number, onGround: boolean, _vy: number, ducking = false): RaccoonFrame {
  if (ducking && onGround) return 'duck';
  if (!onGround) return 'jump';
  if (Math.abs(vx) < 0.3) return 'stand';
  // speed-proportional walk cycle: faster movement = faster legs, but capped
  const speed = Math.abs(vx);
  const rate = 1.5 + Math.min(speed / 80, 2.5); // 1.5–4 cycles/sec instead of fixed 6
  return Math.floor(time * rate) % 2 === 0 ? 'walk1' : 'walk2';
}
