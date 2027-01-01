import source from './login-orbit.webp';
import { createCoffee } from './loginCoffee';
import { arrow, laptop, notification, videoLight } from './loginDetails';

const { sin, cos, min, hypot } = Math;

// The first four numbers locate each sprite in the source atlas.
function sprite(kind: string, x: number, y: number, w: number, h: number, phase: number) {
  return {
    kind, x, y, w, h, phase, homeX: 0, homeY: 0, cx: x + w / 2, cy: y + h / 2,
    dx: 0, dy: 0, vx: 0, vy: 0, squeeze: 0, speed: 0, glow: 0, scale: 1,
  };
}

const bubbleCrops = {
  large: [412, 40, 121, 120],
  medium: [64, 403, 100, 100],
  blue: [551, 849, 100, 102],
  small: [862, 757, 86, 88],
  tiny: [868, 411, 66, 68],
  pearl: [738, 1082, 74, 76],
} as const;

function bubble(crop: keyof typeof bubbleCrops, phase: number, side: 'left' | 'right',
                xRatio: number, yRatio: number) {
  const [x, y, w, h] = bubbleCrops[crop];
  return { ...sprite('bubble', x, y, w, h, phase), side, xRatio, yRatio };
}

// Side positions are relative to the free space around the panel.
function createSprites() {
  return [
    { ...sprite('message', 108, 109, 256, 210, .8), side: 'left', xRatio: .39, yRatio: .20 },
    bubble('large', 4.8, 'left', .79, .13),
    { ...sprite('laptop', 824, 94, 385, 276, 2.4), side: 'right', xRatio: .48, yRatio: .215 },
    { ...sprite('telegram', 485, 177, 262, 255, 5), side: 'left', xRatio: .68, yRatio: .39 },
    bubble('medium', 2.1, 'left', .17, .415),
    { ...sprite('calendar', 112, 485, 232, 226, 3.2), side: 'left', xRatio: .29, yRatio: .615 },
    bubble('tiny', .2, 'right', .79, .34),
    { ...sprite('video', 948, 515, 246, 240, 1.2), side: 'right', xRatio: .695, yRatio: .5 },
    sprite('coffee', 150, 810, 360, 360, 2),
    bubble('blue', 3.7, 'right', .25, .435),
    bubble('small', 6, 'right', .74, .845),
    { ...sprite('file', 820, 895, 266, 258, 4.3), side: 'right', xRatio: .38, yRatio: .76 },
    bubble('pearl', 1.6, 'left', .32, .87),
    bubble('blue', .5, 'left', .04, .145),
    bubble('pearl', 3.4, 'left', .42, .465),
    bubble('medium', 5.7, 'left', .855, .55),
    bubble('large', 1.8, 'left', -.04, .755),
    bubble('large', 4.1, 'left', .69, .775),
    bubble('medium', 2.8, 'right', .12, .135),
    bubble('large', 5.4, 'right', .99, .235),
    bubble('pearl', .95, 'right', .37, .59),
    bubble('blue', 3.9, 'right', .94, .665),
    bubble('small', 2.6, 'right', .18, .925),
  ];
}

type Sprite = ReturnType<typeof createSprites>[number];

export function startScene(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d')!;
  const atlas = new Image();
  const fullScene = createSprites();
  const mugOnly = fullScene.filter(s => s.kind === 'coffee');
  const compact = window.matchMedia('(max-width: 900px), (max-height: 540px)');
  const fullLabel = canvas.ariaLabel;
  let sprites = fullScene;
  const coffee = createCoffee();
  const panel = canvas.parentElement!.querySelector<HTMLElement>('.login-panel')!;
  let unit = 1;
  let time = 0;
  let frame = 0;
  let last = 0;
  let paused = false;
  let loaded = false;
  let selected: Sprite | undefined;
  let drag: { item: Sprite; id: number; x: number; y: number } | undefined;
  let keyboard = false;
  const pointer = { x: -1, y: -1 };

  function hit() {
    return sprites.find(s => hypot((pointer.x - s.cx) / s.w, (pointer.y - s.cy) / s.h) <= .52 * s.scale);
  }

  function draw(dt: number) {
    ctx.resetTransform();
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.scale(unit, unit);
    for (const s of sprites) {
      const held = drag?.item === s;
      const active = s === selected || held;
      const small = s.kind === 'bubble';
      const phase = time * (1.16 + s.phase * .09) + s.phase;
      const offset = small ? 32 : 19;
      const sway = s.kind === 'coffee' ? 28 : 12;
      const angle = time * 1.8 + s.phase;
      const x = sway * sin(angle);
      const y = offset * sin(phase) + 5 * sin(phase * 1.87);
      const tilt = s.kind === 'coffee' ? -.21 + .14 * cos(angle) : .055 * sin(phase + .75);

      // A damped spring for movement, a faster one for elastic compression.
      const tx = held && drag ? pointer.x - drag.x : 0;
      const ty = held && drag ? pointer.y - drag.y : 0;
      const limit = min(1, (small ? 112 : 65) * s.scale / (hypot(tx, ty) || 1));
      const ax = (tx * limit - s.dx) * 125 - s.vx * 14;
      s.vx += ax * dt;
      s.vy += ((ty * limit - s.dy) * 125 - s.vy * 14) * dt;
      s.dx += s.vx * dt;
      s.dy += s.vy * dt;
      s.speed += (((held ? .32 : 0) - s.squeeze) * 280 - s.speed * 12) * dt;
      s.squeeze += s.speed * dt;
      s.cx = s.homeX + x * s.scale + s.dx;
      s.cy = s.homeY + y * s.scale + s.dy;
      s.glow += (Number(active) - s.glow) * (paused ? 1 : min(1, dt * 13));

      ctx.save();
      ctx.translate(s.cx, s.cy);
      ctx.rotate(tilt);
      const swell = s.scale * (1 + s.glow * (small ? .15 : .045));
      const soft = small || s.kind === 'telegram' || s.kind === 'calendar' || s.kind === 'video';
      const compression = 1 - s.squeeze * (soft ? 1 : .22);
      ctx.scale(swell / Math.sqrt(compression), swell * compression);
      ctx.translate(-s.x - s.w / 2, -s.y - s.h / 2);
      ctx.drawImage(atlas, s.x, s.y, s.w, s.h, s.x, s.y, s.w, s.h);
      switch (s.kind) {
        case 'coffee':
          ctx.translate(s.x, s.y);
          coffee(ctx, time, dt, tilt, ax - 1.8 ** 2 * x);
          ctx.translate(-s.x, -s.y);
          break;
        case 'laptop': laptop(ctx, s.glow); break;
        case 'file': arrow(ctx, s.glow, time); break;
        case 'video': videoLight(ctx, time); break;
        case 'message': notification(ctx, atlas, time); break;
      }
      if (keyboard && active) {
        ctx.strokeStyle = 'white';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.roundRect(s.x, s.y, s.w, s.h, 32);
        ctx.stroke();
      }
      ctx.restore();
    }
  }

  function tick(now: number) {
    const dt = last ? min((now - last) / 1000, .033) : 0;
    last = now;
    time += dt;
    if (!keyboard && !drag) selected = hit();
    canvas.style.cursor = drag ? 'grabbing' : selected && !paused ? 'grab' : '';
    draw(dt);
    frame = requestAnimationFrame(tick);
  }

  function refresh() {
    cancelAnimationFrame(frame);
    last = 0;
    if (!loaded || !canvas.clientWidth || document.hidden) return;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    const ratio = min(window.devicePixelRatio || 1, 2, Math.sqrt(3500000 / (w * h)));
    const width = Math.round(w * ratio);
    const height = Math.round(h * ratio);
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;

    const visible = compact.matches ? mugOnly : fullScene;
    if (sprites !== visible) {
      sprites = visible;
      if (drag && !sprites.includes(drag.item)) {
        if (canvas.hasPointerCapture(drag.id)) canvas.releasePointerCapture(drag.id);
        drag = undefined;
      }
      if (selected && !sprites.includes(selected)) selected = undefined;
      canvas.ariaLabel = compact.matches
        ? 'Парящая кружка кофе. Стрелки выбирают кружку, пробел подбрасывает её. Клавиша P ставит анимацию на паузу и возобновляет её.'
        : fullLabel;
    }

    const margin = (w - panel.offsetWidth) / 2;
    const top = panel.offsetTop;
    const size = compact.matches ? min(.32, w / 1300) : min(margin / 1210, 730 / 1210, h / 1710);
    // Keep the objects close to the panel even when there is extra space around it.
    const side = size * 850;
    const span = min(h * .85, Math.max(520, size * 1450));
    unit = size * ratio;
    for (const s of sprites) {
      if (!('side' in s)) {
        // Reserve room for the mug, its steam and its full travel above the title.
        const mugSize = min(compact.matches ? size : Math.max(size, .32), top / 550);
        s.scale = mugSize / size;
        s.homeX = w / (2 * size);
        s.homeY = (top - 245 * mugSize) / size;
      } else {
        const x = s.side === 'left' ? margin - side * (1 - s.xRatio) : w - margin + side * s.xRatio;
        s.homeX = x / size;
        s.homeY = (h / 2 + (s.yRatio - .5) * span) / size;
      }
      s.cx = s.homeX;
      s.cy = s.homeY;
    }
    if (paused) draw(0);
    else frame = requestAnimationFrame(tick);
  }

  function move(event: PointerEvent) {
    if (drag && drag.id !== event.pointerId) return;
    const rect = canvas.getBoundingClientRect();
    pointer.x = (event.clientX - rect.left) * canvas.width / (rect.width * unit);
    pointer.y = (event.clientY - rect.top) * canvas.height / (rect.height * unit);
    keyboard = false;
    selected = drag?.item ?? hit();
    if (paused && loaded) draw(0);
  }

  function press(event: PointerEvent) {
    if (!loaded || paused || drag || event.button !== 0) return;
    move(event);
    // Give small bubbles a wider touch target without stealing direct hits.
    if (!selected && event.pointerType === 'touch') {
      const radius = 20 * canvas.width / (canvas.clientWidth * unit);
      selected = sprites.find(s => s.kind === 'bubble' && hypot(pointer.x - s.cx, pointer.y - s.cy) <= radius);
    }
    if (!selected) return;
    canvas.setPointerCapture(event.pointerId);
    drag = { item: selected, id: event.pointerId, x: pointer.x - selected.dx, y: pointer.y - selected.dy };
    selected.speed = 5;
  }

  function release(event: PointerEvent) {
    if (event.pointerId !== drag?.id) return;
    drag = undefined;
    if (event.pointerType !== 'mouse') leave();
  }

  function leave() {
    if (drag) return;
    pointer.x = pointer.y = -1;
    selected = undefined;
    keyboard = false;
    if (paused && loaded) draw(0);
  }

  function key(event: KeyboardEvent) {
    if (event.code === 'KeyP' && !event.repeat && !event.ctrlKey && !event.metaKey && !event.altKey) {
      pause(!paused);
      return;
    }
    if (!['ArrowRight', 'ArrowLeft', ' ', 'Enter'].includes(event.key)) return;
    event.preventDefault();
    keyboard = true;
    if (event.key.startsWith('Arrow')) {
      const direction = event.key === 'ArrowRight' ? 1 : -1;
      const i = selected ? sprites.indexOf(selected) : direction > 0 ? -1 : 0;
      selected = sprites[(i + direction + sprites.length) % sprites.length];
    } else if (!paused && selected && !event.repeat) {
      selected.speed = 5;
      selected.vy = -280;
    }
    if (paused && loaded) draw(0);
  }

  const observer = new ResizeObserver(refresh);
  observer.observe(canvas);
  observer.observe(panel);
  const controller = new AbortController();
  const { signal } = controller;
  canvas.addEventListener('pointermove', move, { signal });
  canvas.addEventListener('pointerdown', press, { signal });
  canvas.addEventListener('lostpointercapture', release, { signal });
  canvas.addEventListener('pointerleave', leave, { signal });
  canvas.addEventListener('keydown', key, { signal });
  canvas.addEventListener('blur', leave, { signal });
  compact.addEventListener('change', refresh, { signal });
  document.addEventListener('visibilitychange', refresh, { signal });
  atlas.onload = () => { loaded = true; refresh(); };
  atlas.src = source;

  function pause(value: boolean) {
    paused = value;
    drag = undefined;
    canvas.style.cursor = '';
    refresh();
  }

  return {
    pause,
    destroy() {
      controller.abort();
      canvas.ariaLabel = fullLabel;
      atlas.onload = null;
      observer.disconnect();
      cancelAnimationFrame(frame);
    },
  };
}
