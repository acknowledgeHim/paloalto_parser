// raccoonSprites.ts — High-quality SNES+ sprites for Raccoon Bandits
// Pre-rendered to offscreen canvases for fast blitting

type C = CanvasRenderingContext2D;
type CV = HTMLCanvasElement;

function mk(w: number, h: number, draw: (c: C) => void): CV {
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  const c = cv.getContext('2d')!;
  draw(c);
  return cv;
}

function circ(c: C, x: number, y: number, r: number) {
  c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fill();
}
function elli(c: C, x: number, y: number, rx: number, ry: number) {
  c.beginPath(); c.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2); c.fill();
}
function tri(c: C, x1: number, y1: number, x2: number, y2: number, x3: number, y3: number) {
  c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.lineTo(x3, y3); c.closePath(); c.fill();
}
function rrect(c: C, x: number, y: number, w: number, h: number, r: number) {
  c.beginPath();
  if (c.roundRect) { c.roundRect(x, y, w, h, r); }
  else { c.rect(x, y, w, h); }
  c.fill();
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

function raccoonHead(c: C, cx: number, cy: number, rad: number, baseColor: string) {
  const fur = baseColor;
  const furDark = darken(fur, 40);
  const furLight = lighten(fur, 50);
  const mask = '#1e1e28';
  const muzzle = lighten(fur, 80);

  // head shape
  c.fillStyle = fur;
  circ(c, cx, cy, rad);

  // darker sides
  c.fillStyle = furDark;
  circ(c, cx - rad + 1, cy, rad * 0.5);
  circ(c, cx + rad - 1, cy, rad * 0.5);

  // ears
  c.fillStyle = fur;
  tri(c, cx - rad + 1.5, cy - rad * 0.3, cx - rad * 0.6, cy - rad - rad * 0.6, cx - 1, cy - rad * 0.3);
  tri(c, cx + rad - 1.5, cy - rad * 0.3, cx + rad * 0.6, cy - rad - rad * 0.6, cx + 1, cy - rad * 0.3);
  c.fillStyle = '#c07878';
  tri(c, cx - rad + 2, cy - rad * 0.2, cx - rad * 0.6, cy - rad - rad * 0.5, cx - 1.5, cy - rad * 0.2);
  tri(c, cx + rad - 2, cy - rad * 0.2, cx + rad * 0.6, cy - rad - rad * 0.5, cx + 1.5, cy - rad * 0.2);

  // mask band
  c.fillStyle = mask;
  rrect(c, cx - rad + 1, cy - rad * 0.3, rad * 2 - 2, rad * 0.65, 1);

  // eyes in mask
  c.fillStyle = '#fff';
  elli(c, cx - rad * 0.37, cy - 0.1, rad * 0.24, rad * 0.28);
  elli(c, cx + rad * 0.37, cy - 0.1, rad * 0.24, rad * 0.28);
  c.fillStyle = '#111';
  circ(c, cx - rad * 0.32, cy + 0.1, rad * 0.11);
  circ(c, cx + rad * 0.42, cy + 0.1, rad * 0.11);
  c.fillStyle = '#fff';
  circ(c, cx - rad * 0.38, cy - 0.3, rad * 0.06);
  circ(c, cx + rad * 0.36, cy - 0.3, rad * 0.06);

  // light muzzle area
  c.fillStyle = muzzle;
  elli(c, cx, cy + rad * 0.35, rad * 0.5, rad * 0.35);

  // nose
  c.fillStyle = '#222';
  elli(c, cx, cy + rad * 0.12, rad * 0.14, rad * 0.1);

  // mouth lines
  c.strokeStyle = '#444';
  c.lineWidth = 0.4;
  c.beginPath();
  c.moveTo(cx, cy + rad * 0.22);
  c.lineTo(cx - rad * 0.2, cy + rad * 0.42);
  c.moveTo(cx, cy + rad * 0.22);
  c.lineTo(cx + rad * 0.2, cy + rad * 0.42);
  c.stroke();

  // forehead highlight
  c.fillStyle = furLight;
  elli(c, cx, cy - rad * 0.5, rad * 0.35, rad * 0.15);
}

function raccoonTail(c: C, x: number, y: number, len: number, baseColor: string, up: boolean) {
  const bandLight = lighten(baseColor, 20);
  const bandDark = '#252530';
  for (let i = 0; i < len; i++) {
    c.fillStyle = i % 2 === 0 ? bandLight : bandDark;
    const dx = i * 1.2;
    const dy = up ? -i * 0.8 : i * 0.3;
    circ(c, x + dx, y + dy, 1.5 - i * 0.1);
  }
}

function raccoonBody(c: C, cx: number, y: number, w: number, h: number, baseColor: string) {
  const fur = baseColor;
  const belly = lighten(fur, 85);
  const furDark = darken(fur, 30);

  // body
  c.fillStyle = fur;
  rrect(c, cx - w/2, y, w, h, 2);
  // shadow right side
  c.fillStyle = furDark;
  rrect(c, cx + w/2 - 2, y + 1, 2, h - 2, 1);
  // belly
  c.fillStyle = belly;
  elli(c, cx, y + h * 0.5, w * 0.3, h * 0.4);
}

function raccoonLegs(c: C, cx: number, y: number, spread: number, baseColor: string, frame: number) {
  const fur = baseColor;
  const paw = '#353540';
  const off1 = frame === 1 ? -1 : frame === 2 ? 1 : 0;
  const off2 = frame === 1 ? 1 : frame === 2 ? -1 : 0;

  // left leg
  c.fillStyle = fur;
  rrect(c, cx - spread - 1, y + off1, 2.5, 3, 0.5);
  c.fillStyle = paw;
  rrect(c, cx - spread - 1.5, y + 2.5 + off1, 3.5, 1.5, 0.8);

  // right leg
  c.fillStyle = fur;
  rrect(c, cx + spread - 1.5, y + off2, 2.5, 3, 0.5);
  c.fillStyle = paw;
  rrect(c, cx + spread - 2, y + 2.5 + off2, 3.5, 1.5, 0.8);
}

type RaccoonFrame = 'stand' | 'walk1' | 'walk2' | 'jump';

function drawRaccoonSmall(color: string, frame: RaccoonFrame): CV {
  return mk(16, 16, c => {
    const cx = 7;
    raccoonHead(c, cx, 4.5, 4, color);
    raccoonBody(c, cx, 8, 8, 4.5, color);
    const legY = 12;
    if (frame === 'jump') {
      raccoonLegs(c, cx, legY - 1, 2.5, color, 0);
      // arms up indicator
      c.fillStyle = color;
      c.fillRect(cx - 5, 7, 2, 2);
      c.fillRect(cx + 3, 7, 2, 2);
    } else {
      const f = frame === 'walk1' ? 1 : frame === 'walk2' ? 2 : 0;
      raccoonLegs(c, cx, legY, 2.5, color, f);
    }
    raccoonTail(c, 11, 10, 4, color, frame === 'jump');
  });
}

function drawRaccoonBig(color: string, frame: RaccoonFrame): CV {
  return mk(16, 24, c => {
    const cx = 7;
    raccoonHead(c, cx, 5, 4.5, color);
    raccoonBody(c, cx, 9, 10, 9, color);
    const legY = 18;
    if (frame === 'jump') {
      raccoonLegs(c, cx, legY - 1, 3, color, 0);
      c.fillStyle = color;
      c.fillRect(cx - 6, 9, 2, 3);
      c.fillRect(cx + 4, 9, 2, 3);
    } else {
      const f = frame === 'walk1' ? 1 : frame === 'walk2' ? 2 : 0;
      raccoonLegs(c, cx, legY, 3, color, f);
    }
    raccoonTail(c, 12, 14, 5, color, frame === 'jump');

    // power-up glow ring on body
    c.strokeStyle = lighten(color, 60);
    c.lineWidth = 0.4;
    c.beginPath(); c.ellipse(cx, 14, 4, 5, 0, 0, Math.PI * 2); c.stroke();
  });
}

// ── Enemy sprites ───────────────────────────────────────────────

function drawRat(): CV {
  return mk(14, 12, c => {
    // body
    c.fillStyle = '#888';
    elli(c, 7, 7, 5, 3.5);
    c.fillStyle = '#666';
    elli(c, 7, 8, 4, 2.5);
    // head
    c.fillStyle = '#999';
    circ(c, 3, 5, 3);
    // snout
    c.fillStyle = '#aaa';
    elli(c, 1.5, 5.5, 1.5, 1);
    c.fillStyle = '#d88';
    circ(c, 0.5, 5, 0.5);
    // ears
    c.fillStyle = '#d8a0a0';
    circ(c, 2, 2.5, 1.5);
    circ(c, 5, 2, 1.5);
    c.fillStyle = '#888';
    circ(c, 2, 2.5, 0.8);
    circ(c, 5, 2, 0.8);
    // eyes
    c.fillStyle = '#f33';
    circ(c, 2.5, 4.5, 0.8);
    c.fillStyle = '#fff';
    circ(c, 2.2, 4.2, 0.3);
    // teeth
    c.fillStyle = '#ffe';
    c.fillRect(1, 6.5, 0.8, 1.5);
    c.fillRect(2, 6.5, 0.8, 1.5);
    // tail
    c.strokeStyle = '#c89';
    c.lineWidth = 0.6;
    c.beginPath(); c.moveTo(12, 7); c.quadraticCurveTo(14, 4, 13, 2); c.stroke();
    // feet
    c.fillStyle = '#c89';
    circ(c, 4, 10, 1);
    circ(c, 9, 10, 1);
  });
}

function drawCat(): CV {
  return mk(14, 14, c => {
    // body
    c.fillStyle = '#d8863c';
    elli(c, 7, 9, 5, 4);
    // darker stripes
    c.fillStyle = '#b06428';
    c.fillRect(4, 7, 1.5, 4);
    c.fillRect(7, 7, 1.5, 4);
    c.fillRect(10, 7, 1.5, 4);
    // head
    c.fillStyle = '#d8863c';
    circ(c, 7, 4, 3.5);
    // ears
    c.fillStyle = '#d8863c';
    tri(c, 3.5, 3, 3, 0, 5, 1.5);
    tri(c, 10.5, 3, 11, 0, 9, 1.5);
    c.fillStyle = '#e8a8a8';
    tri(c, 3.8, 2.8, 3.3, 0.8, 4.8, 1.8);
    tri(c, 10.2, 2.8, 10.7, 0.8, 9.2, 1.8);
    // eyes
    c.fillStyle = '#8f8';
    elli(c, 5.5, 3.8, 1, 1.2);
    elli(c, 8.5, 3.8, 1, 1.2);
    c.fillStyle = '#111';
    elli(c, 5.5, 3.8, 0.3, 1);
    elli(c, 8.5, 3.8, 0.3, 1);
    // nose
    c.fillStyle = '#d88';
    tri(c, 6.5, 5, 7.5, 5, 7, 5.6);
    // whiskers
    c.strokeStyle = '#ccc';
    c.lineWidth = 0.3;
    c.beginPath();
    c.moveTo(3, 5); c.lineTo(0, 4);
    c.moveTo(3, 5.5); c.lineTo(0, 6);
    c.moveTo(11, 5); c.lineTo(14, 4);
    c.moveTo(11, 5.5); c.lineTo(14, 6);
    c.stroke();
    // feet
    c.fillStyle = '#b06428';
    rrect(c, 3, 12, 3, 2, 1);
    rrect(c, 8, 12, 3, 2, 1);
    // tail
    c.strokeStyle = '#d8863c';
    c.lineWidth = 1.5;
    c.beginPath(); c.moveTo(12, 10); c.quadraticCurveTo(15, 6, 13, 3); c.stroke();
  });
}

function drawPossum(): CV {
  return mk(14, 12, c => {
    c.fillStyle = '#b0b0b0';
    elli(c, 7, 7, 5, 3.5);
    c.fillStyle = '#d0d0d0';
    elli(c, 7, 8, 3.5, 2);
    // head
    c.fillStyle = '#c0c0c0';
    circ(c, 3, 5, 3);
    // pointed snout
    c.fillStyle = '#d0c0c0';
    elli(c, 1, 6, 2, 1);
    c.fillStyle = '#d88';
    circ(c, 0, 5.5, 0.6);
    // eyes
    c.fillStyle = '#222';
    circ(c, 3, 4, 0.8);
    c.fillStyle = '#fff';
    circ(c, 2.7, 3.7, 0.3);
    // ears
    c.fillStyle = '#d8a0a0';
    circ(c, 2, 2, 1.3);
    circ(c, 5, 1.5, 1.3);
    // tail
    c.strokeStyle = '#d8b0b0';
    c.lineWidth = 0.8;
    c.beginPath(); c.moveTo(12, 7); c.quadraticCurveTo(14, 2, 12, 0); c.stroke();
    // feet
    c.fillStyle = '#888';
    circ(c, 4, 10, 1.2);
    circ(c, 9, 10, 1.2);
  });
}

function drawCrow(): CV {
  return mk(16, 12, c => {
    // body
    c.fillStyle = '#1a1a2a';
    elli(c, 8, 6, 3, 3.5);
    // wings spread
    c.fillStyle = '#252538';
    tri(c, 5, 5, 0, 2, 3, 7);
    tri(c, 11, 5, 16, 2, 13, 7);
    // wing feather detail
    c.fillStyle = '#333';
    tri(c, 4, 5.5, 1, 3, 3, 6.5);
    tri(c, 12, 5.5, 15, 3, 13, 6.5);
    // head
    c.fillStyle = '#1a1a2a';
    circ(c, 8, 3, 2.5);
    // beak
    c.fillStyle = '#e8a800';
    tri(c, 6, 3.5, 4.5, 4.5, 6, 5);
    // eye
    c.fillStyle = '#ff0';
    circ(c, 8.5, 2.5, 0.8);
    c.fillStyle = '#111';
    circ(c, 8.5, 2.5, 0.4);
    // feet
    c.fillStyle = '#e8a800';
    c.fillRect(6.5, 9, 0.5, 2);
    c.fillRect(8, 9, 0.5, 2);
    c.fillRect(9.5, 9, 0.5, 2);
  });
}

function drawSnake(): CV {
  return mk(16, 8, c => {
    // body coils
    c.strokeStyle = '#3a8030';
    c.lineWidth = 3;
    c.beginPath();
    c.moveTo(1, 5);
    c.bezierCurveTo(3, 2, 5, 7, 7, 4);
    c.bezierCurveTo(9, 1, 11, 7, 13, 4);
    c.stroke();
    // pattern on body
    c.strokeStyle = '#286020';
    c.lineWidth = 1;
    c.beginPath();
    c.moveTo(1, 5);
    c.bezierCurveTo(3, 2, 5, 7, 7, 4);
    c.bezierCurveTo(9, 1, 11, 7, 13, 4);
    c.stroke();
    // head
    c.fillStyle = '#3a8030';
    circ(c, 14, 4, 2);
    c.fillStyle = '#286020';
    circ(c, 14.5, 4, 1.5);
    // eye
    c.fillStyle = '#ff0';
    circ(c, 14.5, 3.3, 0.6);
    c.fillStyle = '#111';
    elli(c, 14.5, 3.3, 0.2, 0.5);
    // tongue
    c.strokeStyle = '#f44';
    c.lineWidth = 0.4;
    c.beginPath(); c.moveTo(16, 4.5); c.lineTo(16, 5.5);
    c.moveTo(16, 4.5); c.lineTo(15.5, 5);
    c.stroke();
  });
}

function drawBat(): CV {
  return mk(16, 10, c => {
    // wings
    c.fillStyle = '#553355';
    tri(c, 5, 4, 0, 1, 1, 7);
    tri(c, 11, 4, 16, 1, 15, 7);
    c.fillStyle = '#442244';
    tri(c, 5, 4, 1, 2, 2, 6);
    tri(c, 11, 4, 15, 2, 14, 6);
    // wing fingers
    c.strokeStyle = '#664466';
    c.lineWidth = 0.3;
    c.beginPath();
    c.moveTo(5, 4); c.lineTo(1, 2);
    c.moveTo(5, 4); c.lineTo(0, 4);
    c.moveTo(11, 4); c.lineTo(15, 2);
    c.moveTo(11, 4); c.lineTo(16, 4);
    c.stroke();
    // body
    c.fillStyle = '#553355';
    elli(c, 8, 5, 3, 3);
    // head
    c.fillStyle = '#553355';
    circ(c, 8, 2.5, 2);
    // ears
    c.fillStyle = '#664466';
    tri(c, 6, 2, 5.5, 0, 7, 1);
    tri(c, 10, 2, 10.5, 0, 9, 1);
    // eyes
    c.fillStyle = '#f44';
    circ(c, 7, 2.5, 0.7);
    circ(c, 9, 2.5, 0.7);
    c.fillStyle = '#ff8';
    circ(c, 6.8, 2.3, 0.2);
    circ(c, 8.8, 2.3, 0.2);
    // fangs
    c.fillStyle = '#fff';
    c.fillRect(7.3, 3.5, 0.5, 1);
    c.fillRect(8.2, 3.5, 0.5, 1);
  });
}

function drawCrab(): CV {
  return mk(14, 10, c => {
    // body
    c.fillStyle = '#d44';
    elli(c, 7, 6, 5, 3);
    c.fillStyle = '#f66';
    elli(c, 7, 5.5, 3.5, 1.5);
    // shell lines
    c.strokeStyle = '#a22';
    c.lineWidth = 0.4;
    c.beginPath(); c.moveTo(4, 5); c.lineTo(10, 5); c.moveTo(3, 7); c.lineTo(11, 7); c.stroke();
    // claws
    c.fillStyle = '#d44';
    circ(c, 1, 3, 2);
    circ(c, 13, 3, 2);
    c.fillStyle = '#a22';
    c.fillRect(0, 2.5, 1.5, 0.5);
    c.fillRect(12, 2.5, 1.5, 0.5);
    // arms to claws
    c.fillStyle = '#c33';
    rrect(c, 1.5, 4, 2, 1.5, 0.5);
    rrect(c, 10.5, 4, 2, 1.5, 0.5);
    // eyes on stalks
    c.strokeStyle = '#c33';
    c.lineWidth = 0.5;
    c.beginPath(); c.moveTo(5, 4); c.lineTo(4, 1); c.moveTo(9, 4); c.lineTo(10, 1); c.stroke();
    c.fillStyle = '#111';
    circ(c, 4, 1, 0.8);
    circ(c, 10, 1, 0.8);
    c.fillStyle = '#fff';
    circ(c, 3.8, 0.8, 0.3);
    circ(c, 9.8, 0.8, 0.3);
    // legs
    c.strokeStyle = '#c33';
    c.lineWidth = 0.4;
    for (let i = 0; i < 3; i++) {
      c.beginPath(); c.moveTo(3 + i, 8); c.lineTo(2 + i * 0.5, 10); c.stroke();
      c.beginPath(); c.moveTo(11 - i, 8); c.lineTo(12 - i * 0.5, 10); c.stroke();
    }
  });
}

function drawScorpion(): CV {
  return mk(16, 10, c => {
    // body segments
    c.fillStyle = '#a06030';
    elli(c, 5, 6, 3, 2);
    elli(c, 8, 6, 2.5, 2);
    // head
    c.fillStyle = '#b87040';
    circ(c, 3, 5.5, 2);
    // pincers
    c.fillStyle = '#a06030';
    circ(c, 0.5, 3, 1.3);
    circ(c, 0, 4, 1);
    rrect(c, 0, 4, 2, 2, 0.5);
    circ(c, 3, 2, 1.3);
    circ(c, 3.5, 3, 1);
    rrect(c, 2, 3, 2, 2, 0.5);
    // stinger tail
    c.strokeStyle = '#a06030';
    c.lineWidth = 1.2;
    c.beginPath();
    c.moveTo(10, 6);
    c.quadraticCurveTo(13, 6, 14, 3);
    c.quadraticCurveTo(14.5, 1, 13, 0);
    c.stroke();
    // stinger tip
    c.fillStyle = '#ff4444';
    circ(c, 13, 0.5, 1);
    // eyes
    c.fillStyle = '#f44';
    circ(c, 2, 4.5, 0.6);
    circ(c, 4, 4, 0.6);
    // legs
    c.strokeStyle = '#886040';
    c.lineWidth = 0.4;
    for (let i = 0; i < 4; i++) {
      c.beginPath(); c.moveTo(4 + i * 2, 7.5); c.lineTo(3 + i * 2, 9.5); c.stroke();
    }
  });
}

function drawYeti(): CV {
  return mk(18, 20, c => {
    // body
    c.fillStyle = '#e0e8f0';
    rrect(c, 3, 7, 12, 10, 3);
    // fur texture
    c.fillStyle = '#c8d4e0';
    for (let i = 0; i < 6; i++) {
      c.fillRect(4 + i * 2, 8 + (i % 3), 1.5, 2);
    }
    // belly
    c.fillStyle = '#d0d8e8';
    elli(c, 9, 13, 4, 4);
    // head
    c.fillStyle = '#e0e8f0';
    circ(c, 9, 5, 4.5);
    // horns
    c.fillStyle = '#a0a8b0';
    tri(c, 5, 3, 3, 0, 6, 1);
    tri(c, 13, 3, 15, 0, 12, 1);
    // eyes
    c.fillStyle = '#4488ff';
    circ(c, 7, 4.5, 1.2);
    circ(c, 11, 4.5, 1.2);
    c.fillStyle = '#112';
    circ(c, 7, 4.5, 0.5);
    circ(c, 11, 4.5, 0.5);
    c.fillStyle = '#fff';
    circ(c, 6.7, 4.2, 0.3);
    circ(c, 10.7, 4.2, 0.3);
    // mouth
    c.fillStyle = '#446';
    elli(c, 9, 7, 2, 1);
    c.fillStyle = '#fff';
    tri(c, 7.5, 7, 8.5, 6.5, 8, 7);
    tri(c, 10.5, 7, 9.5, 6.5, 10, 7);
    // arms
    c.fillStyle = '#d8e0ec';
    rrect(c, 1, 9, 3, 7, 1.5);
    rrect(c, 14, 9, 3, 7, 1.5);
    // claws
    c.fillStyle = '#445';
    for (let i = 0; i < 3; i++) {
      c.fillRect(1 + i * 0.8, 16, 0.6, 1.5);
      c.fillRect(14.5 + i * 0.8, 16, 0.6, 1.5);
    }
    // feet
    c.fillStyle = '#d0d8e8';
    rrect(c, 4, 17, 4, 3, 1.5);
    rrect(c, 10, 17, 4, 3, 1.5);
  });
}

function drawMonkey(): CV {
  return mk(14, 14, c => {
    // body
    c.fillStyle = '#8b5e3c';
    elli(c, 7, 9, 4, 4);
    c.fillStyle = '#d8b888';
    elli(c, 7, 9, 2.5, 3);
    // head
    c.fillStyle = '#8b5e3c';
    circ(c, 7, 4, 3.5);
    // face
    c.fillStyle = '#d8b888';
    circ(c, 7, 5, 2.5);
    // eyes
    c.fillStyle = '#fff';
    circ(c, 5.5, 3.5, 1);
    circ(c, 8.5, 3.5, 1);
    c.fillStyle = '#311';
    circ(c, 5.5, 3.5, 0.5);
    circ(c, 8.5, 3.5, 0.5);
    c.fillStyle = '#fff';
    circ(c, 5.3, 3.3, 0.2);
    circ(c, 8.3, 3.3, 0.2);
    // nostrils
    c.fillStyle = '#654';
    circ(c, 6.3, 5.5, 0.4);
    circ(c, 7.7, 5.5, 0.4);
    // mouth
    c.strokeStyle = '#654';
    c.lineWidth = 0.4;
    c.beginPath(); c.arc(7, 5.5, 1.2, 0.2, Math.PI - 0.2); c.stroke();
    // ears
    c.fillStyle = '#8b5e3c';
    circ(c, 3.5, 4, 1.5);
    circ(c, 10.5, 4, 1.5);
    c.fillStyle = '#d8b888';
    circ(c, 3.5, 4, 0.8);
    circ(c, 10.5, 4, 0.8);
    // arms
    c.fillStyle = '#8b5e3c';
    rrect(c, 2, 7, 2, 4, 1);
    rrect(c, 10, 7, 2, 4, 1);
    // feet
    c.fillStyle = '#6b4e2c';
    rrect(c, 4, 12, 3, 2, 1);
    rrect(c, 7, 12, 3, 2, 1);
    // tail
    c.strokeStyle = '#8b5e3c';
    c.lineWidth = 1;
    c.beginPath(); c.moveTo(11, 10); c.quadraticCurveTo(14, 6, 13, 3);
    c.quadraticCurveTo(12.5, 2, 12, 2.5);
    c.stroke();
  });
}

function drawFish(): CV {
  return mk(14, 10, c => {
    // body
    c.fillStyle = '#4488cc';
    elli(c, 7, 5, 5.5, 3.5);
    // top gradient
    c.fillStyle = '#3366aa';
    elli(c, 7, 4, 4, 1.5);
    // belly
    c.fillStyle = '#88bbee';
    elli(c, 7, 6.5, 3.5, 1.5);
    // tail fin
    c.fillStyle = '#3366aa';
    tri(c, 12, 5, 14, 2, 14, 8);
    // dorsal fin
    c.fillStyle = '#3366aa';
    tri(c, 5, 2, 8, 0, 9, 2);
    // pectoral fin
    c.fillStyle = '#5599cc';
    tri(c, 5, 6, 3, 8, 6, 8);
    // eye
    c.fillStyle = '#fff';
    circ(c, 4, 4.5, 1.2);
    c.fillStyle = '#111';
    circ(c, 4, 4.5, 0.5);
    c.fillStyle = '#fff';
    circ(c, 3.7, 4.2, 0.2);
    // scales
    c.strokeStyle = 'rgba(255,255,255,0.2)';
    c.lineWidth = 0.3;
    for (let i = 0; i < 4; i++) {
      c.beginPath(); c.arc(5 + i * 2, 5, 1.5, 0, Math.PI); c.stroke();
    }
    // mouth
    c.strokeStyle = '#336';
    c.lineWidth = 0.4;
    c.beginPath(); c.moveTo(2, 5.5); c.lineTo(1, 5.5); c.stroke();
  });
}

function drawEagle(): CV {
  return mk(18, 14, c => {
    // wings spread
    c.fillStyle = '#5c3c20';
    tri(c, 6, 5, 0, 1, 2, 9);
    tri(c, 12, 5, 18, 1, 16, 9);
    // wing feather layers
    c.fillStyle = '#6b4c30';
    tri(c, 6, 5, 1, 2, 3, 8);
    tri(c, 12, 5, 17, 2, 15, 8);
    c.fillStyle = '#7a5c40';
    tri(c, 6, 5, 2, 3, 4, 7);
    tri(c, 12, 5, 16, 3, 14, 7);
    // body
    c.fillStyle = '#5c3c20';
    elli(c, 9, 7, 3.5, 4);
    // white head
    c.fillStyle = '#f0f0f0';
    circ(c, 9, 3.5, 3);
    // beak
    c.fillStyle = '#e8a800';
    tri(c, 7, 4, 5, 5, 7, 6);
    c.fillStyle = '#cc8800';
    c.fillRect(5, 4.8, 2, 0.5);
    // eye
    c.fillStyle = '#ff8';
    circ(c, 10, 3, 0.9);
    c.fillStyle = '#111';
    circ(c, 10, 3, 0.4);
    // talons
    c.fillStyle = '#e8a800';
    for (let i = 0; i < 3; i++) {
      c.fillRect(7 + i, 11, 0.5, 2);
      c.fillRect(10 + i, 11, 0.5, 2);
    }
    // tail feathers
    c.fillStyle = '#f0f0f0';
    tri(c, 8, 10, 7, 13, 11, 13);
  });
}

function drawTurtle(): CV {
  return mk(14, 12, c => {
    // shell
    c.fillStyle = '#a07040';
    elli(c, 7, 5, 5, 4);
    // shell dome
    c.fillStyle = '#b88050';
    elli(c, 7, 4, 4, 3);
    // shell pattern
    c.strokeStyle = '#8a5a30';
    c.lineWidth = 0.5;
    c.beginPath();
    c.moveTo(7, 1.5); c.lineTo(7, 8);
    c.moveTo(3.5, 3); c.lineTo(10.5, 3);
    c.moveTo(3, 5.5); c.lineTo(11, 5.5);
    c.stroke();
    // shell rim
    c.strokeStyle = '#c89860';
    c.lineWidth = 0.6;
    c.beginPath(); c.ellipse(7, 5, 5, 4, 0, 0, Math.PI * 2); c.stroke();
    // head
    c.fillStyle = '#3a8a3a';
    circ(c, 2, 6, 2);
    // eye
    c.fillStyle = '#fff';
    circ(c, 1.5, 5.5, 0.7);
    c.fillStyle = '#111';
    circ(c, 1.5, 5.5, 0.3);
    // mouth
    c.strokeStyle = '#286828';
    c.lineWidth = 0.3;
    c.beginPath(); c.arc(1.5, 7, 0.8, 0, Math.PI); c.stroke();
    // feet
    c.fillStyle = '#3a8a3a';
    rrect(c, 3, 8.5, 2.5, 2, 1);
    rrect(c, 8.5, 8.5, 2.5, 2, 1);
    // tail
    c.fillStyle = '#3a8a3a';
    tri(c, 12, 6, 14, 5, 13, 7);
  });
}

function drawShell(): CV {
  return mk(12, 8, c => {
    // shell
    c.fillStyle = '#a07040';
    elli(c, 6, 4, 5.5, 3.5);
    c.fillStyle = '#b88050';
    elli(c, 6, 3.5, 4.5, 2.5);
    // pattern
    c.strokeStyle = '#8a5a30';
    c.lineWidth = 0.5;
    c.beginPath();
    c.moveTo(6, 1); c.lineTo(6, 7);
    c.moveTo(2, 3); c.lineTo(10, 3);
    c.moveTo(2, 5); c.lineTo(10, 5);
    c.stroke();
    // rim
    c.strokeStyle = '#c89860';
    c.lineWidth = 0.6;
    c.beginPath(); c.ellipse(6, 4, 5.5, 3.5, 0, 0, Math.PI * 2); c.stroke();
    // highlight
    c.fillStyle = 'rgba(255,255,255,0.15)';
    elli(c, 5, 2.5, 2.5, 1.2);
  });
}

function drawProjectile(color: string): CV {
  return mk(6, 6, c => {
    c.fillStyle = color;
    circ(c, 3, 3, 2.5);
    c.fillStyle = lighten(color, 60);
    circ(c, 2, 2, 1);
  });
}

// ── Boss sprites ────────────────────────────────────────────────

function drawBoss(name: string): CV {
  const size = 28;
  return mk(size, size, c => {
    switch (name) {
      case 'boss_trash': {
        // big trash monster
        c.fillStyle = '#556';
        rrect(c, 4, 6, 20, 16, 4);
        c.fillStyle = '#445';
        rrect(c, 6, 8, 16, 12, 2);
        // lid
        c.fillStyle = '#667';
        rrect(c, 2, 3, 24, 5, 2);
        // face
        c.fillStyle = '#f44';
        circ(c, 10, 13, 2);
        circ(c, 18, 13, 2);
        c.fillStyle = '#fff';
        circ(c, 10, 13, 1);
        circ(c, 18, 13, 1);
        c.fillStyle = '#111';
        circ(c, 10, 13, 0.5);
        circ(c, 18, 13, 0.5);
        c.fillStyle = '#445';
        rrect(c, 10, 17, 8, 3, 1);
        c.fillStyle = '#fff';
        for (let i = 0; i < 4; i++) tri(c, 11 + i * 2, 17, 12 + i * 2, 17, 11.5 + i * 2, 19);
        // arms
        c.fillStyle = '#556';
        rrect(c, 0, 10, 5, 10, 2);
        rrect(c, 23, 10, 5, 10, 2);
        // feet
        c.fillStyle = '#445';
        rrect(c, 6, 22, 6, 4, 2);
        rrect(c, 16, 22, 6, 4, 2);
        break;
      }
      case 'boss_scrap': {
        // junkyard robot
        c.fillStyle = '#998866';
        rrect(c, 6, 2, 16, 10, 2);
        c.fillStyle = '#bbaa88';
        rrect(c, 8, 4, 12, 6, 1);
        c.fillStyle = '#f44';
        circ(c, 11, 7, 1.5);
        circ(c, 17, 7, 1.5);
        c.fillStyle = '#ff8';
        circ(c, 11, 7, 0.6);
        circ(c, 17, 7, 0.6);
        // antenna
        c.strokeStyle = '#888';
        c.lineWidth = 0.8;
        c.beginPath(); c.moveTo(14, 2); c.lineTo(14, 0); c.stroke();
        c.fillStyle = '#f44';
        circ(c, 14, 0, 1);
        // body
        c.fillStyle = '#887766';
        rrect(c, 4, 12, 20, 10, 3);
        c.fillStyle = '#776655';
        c.fillRect(8, 14, 12, 6);
        // bolts
        c.fillStyle = '#aaa';
        circ(c, 8, 15, 1);
        circ(c, 20, 15, 1);
        circ(c, 8, 19, 1);
        circ(c, 20, 19, 1);
        // arms
        c.fillStyle = '#888';
        rrect(c, 0, 13, 5, 8, 2);
        rrect(c, 23, 13, 5, 8, 2);
        // claws
        c.fillStyle = '#666';
        c.fillRect(0, 20, 2, 3);
        c.fillRect(3, 20, 2, 3);
        c.fillRect(23, 20, 2, 3);
        c.fillRect(26, 20, 2, 3);
        // tracks
        c.fillStyle = '#555';
        rrect(c, 5, 22, 7, 5, 2);
        rrect(c, 16, 22, 7, 5, 2);
        c.fillStyle = '#444';
        for (let i = 0; i < 3; i++) {
          c.fillRect(6 + i * 2, 23, 1, 3);
          c.fillRect(17 + i * 2, 23, 1, 3);
        }
        break;
      }
      case 'boss_pharaoh': {
        // Egyptian pharaoh boss
        c.fillStyle = '#daa520';
        // headdress
        tri(c, 4, 8, 14, 0, 24, 8);
        rrect(c, 3, 8, 22, 6, 1);
        // face
        c.fillStyle = '#c89060';
        rrect(c, 8, 6, 12, 10, 2);
        // eyes
        c.fillStyle = '#fff';
        elli(c, 11, 10, 1.5, 1);
        elli(c, 17, 10, 1.5, 1);
        c.fillStyle = '#0a8';
        circ(c, 11, 10, 0.6);
        circ(c, 17, 10, 0.6);
        // eye liner
        c.strokeStyle = '#222';
        c.lineWidth = 0.5;
        c.beginPath(); c.moveTo(9, 10); c.lineTo(8, 11); c.moveTo(19, 10); c.lineTo(20, 11); c.stroke();
        // nose/mouth
        c.fillStyle = '#222';
        c.fillRect(13.5, 12, 1, 1.5);
        c.strokeStyle = '#654';
        c.lineWidth = 0.4;
        c.beginPath(); c.arc(14, 14, 1.5, 0.2, Math.PI - 0.2); c.stroke();
        // golden body
        c.fillStyle = '#daa520';
        rrect(c, 5, 14, 18, 10, 2);
        c.fillStyle = '#c89010';
        rrect(c, 7, 16, 14, 6, 1);
        // blue stripes
        c.fillStyle = '#2255aa';
        c.fillRect(5, 16, 18, 1.5);
        c.fillRect(5, 20, 18, 1.5);
        // staff
        c.fillStyle = '#daa520';
        c.fillRect(1, 5, 1.5, 20);
        c.fillStyle = '#ff0';
        circ(c, 1.75, 4, 2);
        // feet
        c.fillStyle = '#daa520';
        rrect(c, 7, 24, 5, 3, 1);
        rrect(c, 16, 24, 5, 3, 1);
        break;
      }
      case 'boss_bear': {
        // ice bear boss
        c.fillStyle = '#e0e8f0';
        rrect(c, 4, 8, 20, 14, 5);
        c.fillStyle = '#c8d4e0';
        elli(c, 14, 15, 7, 5);
        // head
        c.fillStyle = '#e0e8f0';
        circ(c, 14, 6, 5.5);
        // ears
        c.fillStyle = '#e0e8f0';
        circ(c, 9, 2, 2);
        circ(c, 19, 2, 2);
        c.fillStyle = '#d0a0a0';
        circ(c, 9, 2, 1);
        circ(c, 19, 2, 1);
        // eyes
        c.fillStyle = '#44f';
        circ(c, 11, 5, 1.3);
        circ(c, 17, 5, 1.3);
        c.fillStyle = '#111';
        circ(c, 11, 5, 0.6);
        circ(c, 17, 5, 0.6);
        // nose
        c.fillStyle = '#222';
        elli(c, 14, 8, 1.5, 1);
        // mouth
        c.strokeStyle = '#666';
        c.lineWidth = 0.5;
        c.beginPath(); c.arc(14, 9, 2, 0.1, Math.PI - 0.1); c.stroke();
        // arms
        c.fillStyle = '#d8e0ec';
        rrect(c, 0, 10, 5, 10, 2.5);
        rrect(c, 23, 10, 5, 10, 2.5);
        c.fillStyle = '#445';
        for (let i = 0; i < 3; i++) {
          c.fillRect(0.5 + i, 19, 0.6, 2);
          c.fillRect(24 + i, 19, 0.6, 2);
        }
        // feet
        c.fillStyle = '#d0d8e8';
        rrect(c, 5, 22, 7, 5, 2.5);
        rrect(c, 16, 22, 7, 5, 2.5);
        c.fillStyle = '#445';
        for (let i = 0; i < 3; i++) {
          c.fillRect(7 + i * 2, 26, 0.6, 1.5);
          c.fillRect(18 + i * 2, 26, 0.6, 1.5);
        }
        break;
      }
      case 'boss_ape': {
        // jungle ape boss
        c.fillStyle = '#6b4428';
        rrect(c, 3, 8, 22, 14, 4);
        c.fillStyle = '#d8b888';
        elli(c, 14, 15, 6, 5);
        // head
        c.fillStyle = '#6b4428';
        circ(c, 14, 5, 5.5);
        c.fillStyle = '#d8b888';
        circ(c, 14, 6.5, 3.5);
        // eyes
        c.fillStyle = '#fff';
        circ(c, 11.5, 4, 1.5);
        circ(c, 16.5, 4, 1.5);
        c.fillStyle = '#311';
        circ(c, 11.5, 4, 0.7);
        circ(c, 16.5, 4, 0.7);
        // brow ridge
        c.fillStyle = '#5a3418';
        rrect(c, 9, 2, 10, 2, 1);
        // nostrils
        c.fillStyle = '#654';
        circ(c, 13, 7, 0.6);
        circ(c, 15, 7, 0.6);
        // mouth
        c.fillStyle = '#433';
        rrect(c, 11, 8.5, 6, 2, 1);
        // arms
        c.fillStyle = '#6b4428';
        rrect(c, 0, 9, 4, 14, 2);
        rrect(c, 24, 9, 4, 14, 2);
        // hands
        c.fillStyle = '#5a3418';
        circ(c, 2, 23, 2.5);
        circ(c, 26, 23, 2.5);
        // feet
        c.fillStyle = '#5a3418';
        rrect(c, 5, 22, 7, 5, 2);
        rrect(c, 16, 22, 7, 5, 2);
        break;
      }
      case 'boss_kraken': {
        // sea kraken
        c.fillStyle = '#334466';
        circ(c, 14, 8, 7);
        c.fillStyle = '#445588';
        circ(c, 14, 7, 5.5);
        // eyes
        c.fillStyle = '#ff0';
        circ(c, 11, 7, 2);
        circ(c, 17, 7, 2);
        c.fillStyle = '#111';
        elli(c, 11, 7, 0.5, 1.5);
        elli(c, 17, 7, 0.5, 1.5);
        // tentacles
        c.strokeStyle = '#445588';
        c.lineWidth = 2;
        const tentAngles = [-0.9, -0.5, -0.1, 0.3, 0.7, 1.1];
        for (const a of tentAngles) {
          c.beginPath();
          const sx = 14 + Math.sin(a) * 6;
          const sy = 13;
          c.moveTo(sx, sy);
          c.quadraticCurveTo(sx + Math.sin(a) * 3, sy + 6, sx + Math.sin(a + 0.5) * 2, sy + 11);
          c.stroke();
        }
        // suckers
        c.fillStyle = '#7788aa';
        for (const a of tentAngles) {
          const sx = 14 + Math.sin(a) * 6;
          circ(c, sx + Math.sin(a) * 1, 18, 0.6);
          circ(c, sx + Math.sin(a) * 2, 21, 0.5);
        }
        // crown/ridge
        c.fillStyle = '#556699';
        tri(c, 14, 0, 11, 3, 17, 3);
        break;
      }
      case 'boss_storm': {
        // storm cloud boss
        // cloud body
        c.fillStyle = '#556';
        circ(c, 10, 10, 6);
        circ(c, 18, 10, 6);
        circ(c, 14, 8, 7);
        c.fillStyle = '#667';
        circ(c, 12, 7, 4);
        circ(c, 16, 7, 4);
        // angry eyes
        c.fillStyle = '#fff';
        circ(c, 11, 10, 2);
        circ(c, 17, 10, 2);
        c.fillStyle = '#f44';
        circ(c, 11, 10, 1);
        circ(c, 17, 10, 1);
        c.fillStyle = '#fff';
        circ(c, 10.7, 9.7, 0.3);
        circ(c, 16.7, 9.7, 0.3);
        // angry eyebrows
        c.strokeStyle = '#334';
        c.lineWidth = 1;
        c.beginPath(); c.moveTo(9, 7.5); c.lineTo(13, 8.5); c.stroke();
        c.beginPath(); c.moveTo(19, 7.5); c.lineTo(15, 8.5); c.stroke();
        // lightning bolts
        c.fillStyle = '#ff0';
        tri(c, 8, 16, 11, 16, 9, 20);
        tri(c, 9, 19, 12, 19, 7, 26);
        tri(c, 18, 16, 21, 16, 19, 20);
        tri(c, 19, 19, 22, 19, 17, 26);
        // rain drops
        c.fillStyle = '#8af';
        for (let i = 0; i < 5; i++) {
          elli(c, 6 + i * 4, 23 + (i % 2) * 2, 0.5, 1.5);
        }
        break;
      }
    }
  });
}

// ── Item sprites ────────────────────────────────────────────────

function drawItem(type: string): CV {
  return mk(10, 10, c => {
    switch (type) {
      case 'trash_bag': {
        c.fillStyle = '#555';
        rrect(c, 1, 2, 8, 7, 2);
        c.fillStyle = '#666';
        rrect(c, 2, 3, 6, 5, 1);
        c.fillStyle = '#777';
        c.fillRect(3, 0, 4, 3);
        c.strokeStyle = '#888';
        c.lineWidth = 0.4;
        c.beginPath(); c.moveTo(5, 1); c.lineTo(5, 3); c.stroke();
        break;
      }
      case 'goggles': {
        c.fillStyle = '#ff8800';
        rrect(c, 0, 3, 10, 5, 2);
        c.fillStyle = '#44ccff';
        circ(c, 3, 5.5, 2);
        circ(c, 7, 5.5, 2);
        c.fillStyle = '#88ddff';
        circ(c, 2.5, 5, 0.8);
        circ(c, 6.5, 5, 0.8);
        c.strokeStyle = '#cc6600';
        c.lineWidth = 0.5;
        c.beginPath(); c.moveTo(0, 3); c.lineTo(0, 1); c.lineTo(10, 1); c.lineTo(10, 3); c.stroke();
        break;
      }
      case 'mask': {
        c.fillStyle = '#fff';
        elli(c, 5, 5, 4, 4);
        c.fillStyle = '#eee';
        elli(c, 5, 5.5, 3, 3);
        c.fillStyle = '#111';
        circ(c, 3.5, 4.5, 0.8);
        circ(c, 6.5, 4.5, 0.8);
        c.fillStyle = '#fff';
        circ(c, 3.3, 4.3, 0.3);
        circ(c, 6.3, 4.3, 0.3);
        c.fillStyle = '#d44';
        circ(c, 5, 6.5, 0.6);
        c.strokeStyle = '#ccc';
        c.lineWidth = 0.3;
        c.beginPath(); c.arc(5, 7.5, 1, 0.3, Math.PI - 0.3); c.stroke();
        break;
      }
      case 'tail_leaf': {
        c.fillStyle = '#228822';
        elli(c, 5, 5, 4, 3.5);
        c.fillStyle = '#44aa44';
        elli(c, 4.5, 4.5, 3, 2.5);
        c.strokeStyle = '#116611';
        c.lineWidth = 0.4;
        c.beginPath(); c.moveTo(2, 7); c.quadraticCurveTo(5, 4, 8, 2); c.stroke();
        c.beginPath(); c.moveTo(5, 5); c.lineTo(3, 7); c.moveTo(5, 5); c.lineTo(7, 7); c.stroke();
        break;
      }
      case 'oneup': {
        c.fillStyle = '#44ff44';
        circ(c, 5, 5, 4);
        c.fillStyle = '#88ff88';
        circ(c, 4, 4, 2);
        c.fillStyle = '#fff';
        c.font = 'bold 6px monospace';
        c.fillText('1', 3, 7);
        c.fillStyle = '#228822';
        c.font = 'bold 4px monospace';
        c.fillText('UP', 2.5, 9);
        break;
      }
      default: {
        c.fillStyle = '#888';
        circ(c, 5, 5, 4);
        c.fillStyle = '#aaa';
        circ(c, 4, 4, 2);
      }
    }
  });
}

// ── Sprite cache ────────────────────────────────────────────────

export type SpriteFrame = HTMLCanvasElement;

export interface SpriteCache {
  raccoon(color: string, big: boolean, frame: RaccoonFrame): SpriteFrame;
  enemy(subKind: string): SpriteFrame;
  boss(name: string): SpriteFrame;
  item(type: string): SpriteFrame;
  projectile(color: string): SpriteFrame;
}

export function buildSpriteCache(): SpriteCache {
  const raccoonCache = new Map<string, SpriteFrame>();
  const enemyCache = new Map<string, SpriteFrame>();
  const bossCache = new Map<string, SpriteFrame>();
  const itemCache = new Map<string, SpriteFrame>();
  const projCache = new Map<string, SpriteFrame>();

  const enemyBuilders: Record<string, () => CV> = {
    rat: drawRat,
    cat: drawCat,
    possum: drawPossum,
    crow: drawCrow,
    snake: drawSnake,
    bat: drawBat,
    crab: drawCrab,
    scorpion: drawScorpion,
    yeti: drawYeti,
    monkey: drawMonkey,
    fish: drawFish,
    eagle: drawEagle,
    turtle: drawTurtle,
    shell: drawShell,
  };

  return {
    raccoon(color, big, frame) {
      const key = `${color}_${big ? 'b' : 's'}_${frame}`;
      let cv = raccoonCache.get(key);
      if (!cv) {
        cv = big ? drawRaccoonBig(color, frame) : drawRaccoonSmall(color, frame);
        raccoonCache.set(key, cv);
      }
      return cv;
    },
    enemy(subKind) {
      let cv = enemyCache.get(subKind);
      if (!cv) {
        const builder = enemyBuilders[subKind];
        cv = builder ? builder() : drawRat();
        enemyCache.set(subKind, cv);
      }
      return cv;
    },
    boss(name) {
      let cv = bossCache.get(name);
      if (!cv) {
        cv = drawBoss(name);
        bossCache.set(name, cv);
      }
      return cv;
    },
    item(type) {
      let cv = itemCache.get(type);
      if (!cv) {
        cv = drawItem(type);
        itemCache.set(type, cv);
      }
      return cv;
    },
    projectile(color) {
      let cv = projCache.get(color);
      if (!cv) {
        cv = drawProjectile(color);
        projCache.set(color, cv);
      }
      return cv;
    },
  };
}

// helper to pick animation frame from time + velocity
export function walkFrame(time: number, vx: number, onGround: boolean, vy: number): RaccoonFrame {
  if (!onGround) return 'jump';
  if (Math.abs(vx) < 0.3) return 'stand';
  return Math.floor(time * 6) % 2 === 0 ? 'walk1' : 'walk2';
}
