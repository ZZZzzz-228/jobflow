type Context = CanvasRenderingContext2D;
const { PI, sin, exp } = Math;

export function laptop(ctx: Context, glow: number) {
  if (!glow) return;
  ctx.save();
  ctx.globalAlpha = glow;
  ctx.shadowColor = '#26f997';
  ctx.shadowBlur = 10;
  ctx.fillStyle = '#58f5a7';
  ctx.fill(new Path2D('M974 210 L1020 194 Q1025 192 1023 199 L1007 236 Q1005 241 1001 237 L989 222 L1009 204 L1007 204 L984 219 L974 214 Q970 212 974 210'));
  ctx.restore();
}

export function videoLight(ctx: Context, time: number) {
  const brightness = .5 + .5 * Math.tanh(3 * Math.cos(time * 3.7));
  ctx.save();
  ctx.shadowColor = '#89ff54';
  ctx.shadowBlur = 14 * brightness;
  ctx.fillStyle = '#93fe63';
  ctx.globalAlpha = .18 + .82 * brightness;
  ctx.beginPath();
  ctx.arc(1128, 681, 10, 0, 2 * PI);
  ctx.fill();
  ctx.restore();
}

export function arrow(ctx: Context, hover: number, time: number) {
  ctx.save();
  ctx.translate(1013, 1082);
  ctx.rotate(.24);
  ctx.translate(0, -hover * (4 + 7 * sin(time * 10)));
  ctx.strokeStyle = hover > .3 ? '#fff' : '#d6e3fa';
  ctx.lineWidth = 6;
  ctx.lineJoin = ctx.lineCap = 'round';
  ctx.stroke(new Path2D('M-9 -2 L0 -12 L9 -2 M0 -11 V13'));
  ctx.restore();
}

export function notification(ctx: Context, atlas: HTMLImageElement, time: number) {
  // A second card joins the stack, then the counter springs to its next value.
  const interval = 4.8;
  const age = (time + 2) % interval;
  const count = 3 + Math.floor((time + 2) / interval) % 7;
  if (age > interval - .85) {
    const t = 1 - (interval - age) / .85;
    ctx.save();
    ctx.globalAlpha = .9 * sin(PI * t);
    ctx.translate(236 + 52 * (1 - t), 214 + 126 * (1 - t));
    ctx.rotate(.18 * (1 - t));
    const size = .65 + .35 * t;
    ctx.scale(size, size);
    ctx.drawImage(atlas, 108, 109, 256, 210, -128, -105, 256, 210);
    ctx.restore();
  }
  ctx.save();
  ctx.translate(312, 146);
  ctx.rotate(-.35);
  const bounce = 1 + .44 * sin(age * 13) * exp(-age * 4);
  ctx.scale(bounce * .89, bounce);
  if (age < .85) {
    ctx.fillStyle = '#366abb';
    ctx.beginPath();
    ctx.arc(0, 0, 26, 0, 2 * PI);
    ctx.fill();
    ctx.strokeStyle = `rgba(139, 199, 255, ${1 - age / .85})`;
    ctx.lineWidth = 3;
    ctx.stroke();
  }
  ctx.font = 'bold 36px Arial, sans-serif';
  ctx.fillStyle = '#f4f9ff';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(String(count), 0, 2);
  ctx.restore();
}
