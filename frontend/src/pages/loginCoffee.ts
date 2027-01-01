// Local coordinates in the upright 360 × 360 mug sprite.
type Context = CanvasRenderingContext2D;
const { sin, cos, exp, PI } = Math;

export function createCoffee() {
  let slope = .25;
  let velocity = 0;

  return (ctx: Context, time: number, dt: number, tilt: number, acceleration: number) => {
    // Gravity plus the inertial force opposite to the cup's acceleration.
    const target = Math.tan(-tilt) - .3 * Math.tanh(acceleration / 285);
    velocity += ((target - slope) * 24 - velocity * 3.2) * dt;
    slope += velocity * dt;
    const level = Math.max(-.34, Math.min(.34, slope));

    ctx.save();
    ctx.translate(194, 135);
    ctx.beginPath();
    ctx.roundRect(-91, -34, 182, 78, 9);
    ctx.clip();
    // The front and back arcs meet at the walls. Keep the average volume fixed.
    function surface(x: number, edge: number) {
      const u = x / 91;
      const wave = sin(time * 4.3 + u * 4) * (2.6 + Math.min(5, Math.abs(velocity) * 4))
        + sin(u * 8 - time * 6) * 1.2;
      return level * x + (wave + edge * 9) * Math.sqrt(Math.max(0, 1 - u * u));
    }

    const front = new Path2D();
    front.moveTo(-91, surface(-91, 1));
    for (let x = -89; x <= 91; x += 2) front.lineTo(x, surface(x, 1));
    const body = new Path2D(front);
    body.lineTo(91, 48);
    body.lineTo(-91, 48);
    const liquid = ctx.createLinearGradient(0, -22, 0, 43);
    liquid.addColorStop(0, '#482719');
    liquid.addColorStop(.5, '#20120e');
    liquid.addColorStop(1, 'rgba(12,8,8,0)');
    ctx.fillStyle = liquid;
    ctx.fill(body);

    const top = new Path2D(front);
    for (let x = 91; x >= -91; x -= 2) top.lineTo(x, surface(x, -1));
    const sheen = ctx.createLinearGradient(-91, 0, 91, 0);
    sheen.addColorStop(0, '#d5af82');
    sheen.addColorStop(.18, '#71452b');
    sheen.addColorStop(.49, '#452619');
    sheen.addColorStop(.78, '#a16b42');
    sheen.addColorStop(1, '#e8bf92');
    ctx.fillStyle = sheen;
    ctx.fill(top);
    ctx.strokeStyle = '#e8be91';
    ctx.lineWidth = 1.8;
    ctx.stroke(front);

    // Crema travels back and forth along the moving meniscus.
    for (let i = 0; i < 74; i++) {
      const x = 84 * sin(i * 37) + 4 * sin(time * 2.6 + i);
      ctx.beginPath();
      ctx.arc(x, surface(x, 1) - 2 + 3 * cos(i * 11), 1.25 + sin(i), 0, 2 * PI);
      ctx.fillStyle = i % 3 ? '#edc597ac' : '#362014cf';
      ctx.fill();
    }
    ctx.restore();

    // Steam rises in world coordinates even while the glass tilts.
    ctx.save();
    ctx.translate(193, 86);
    ctx.rotate(-tilt);
    const haze = ctx.createLinearGradient(0, 6, 0, -175);
    haze.addColorStop(0, 'rgba(221,224,239,0)');
    haze.addColorStop(.24, 'rgba(221,224,239,.075)');
    haze.addColorStop(.58, 'rgba(221,224,239,.042)');
    haze.addColorStop(1, 'rgba(221,224,239,0)');
    ctx.strokeStyle = haze;
    ctx.lineCap = 'round';
    for (let strand = 0; strand < 3; strand++) {
      for (let i = -3; i <= 3; i++) {
        ctx.beginPath();
        for (let h = 0; h <= 175; h += 5) {
          const phase = time * 1.8 - h * .036 + strand * 2;
          const spread = 1 + h / 80;
          const x = (strand - 1) * 24 + spread * (i * 2.1 + 10 * sin(phase + i * .08))
            + 9 * cos(h * .063 - time * 2.9) - 18 * (1 - exp(-h / 65));
          ctx.lineTo(x, -h);
        }
        ctx.lineWidth = 10 - Math.abs(i) * 2.5;
        ctx.stroke();
      }
    }
    ctx.restore();
  };
}
