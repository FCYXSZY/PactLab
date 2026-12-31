// Rotating filaments on a deforming sphere, plus projected orbital tracks.
function constellation(canvas, state) {
  const c = canvas.getContext("2d"),
    pi = Math.PI,
    T = pi * 2,
    motion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let t = 0,
    last = 0,
    w,
    h,
    ratio,
    stars = [],
    dots = [];
  for (let i = 0; i < 720; i++)
    stars.push([Math.random(), Math.random(), Math.random(), Math.random() * T]);
  for (let i = 0; i < 2900; i++) dots.push([Math.acos(1 - 2 * Math.random()), i * 2.39996, Math.random()]);
  function glow(x, y, r, rgb, opacity) {
    let g = c.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, "rgba(" + rgb + "," + opacity + ")");
    g.addColorStop(0.5, "rgba(" + rgb + "," + opacity * 0.37 + ")");
    g.addColorStop(1, "rgba(" + rgb + ",0)");
    c.fillStyle = g;
    c.fillRect(x - r, y - r, r * 2, r * 2);
  }
  function frame(now) {
    if (!canvas.isConnected) return;
    requestAnimationFrame(frame);
    if (now - last < (motion ? 500 : 32) || document.hidden || !canvas.offsetWidth) return;
    const width = canvas.clientWidth,
      height = canvas.clientHeight;
    if (width !== w || height !== h) {
      w = width;
      h = height;
      ratio = Math.min(2, devicePixelRatio);
      canvas.width = w * ratio;
      canvas.height = h * ratio;
      c.setTransform(ratio, 0, 0, ratio, 0, 0);
    }
    if (!motion) t += Math.min(60, now - last) * 0.00043;
    last = now;
    const active = state(),
      warm = active?.tone === "warn",
      cool = active?.tone === "good";
    c.globalCompositeOperation = "source-over";
    c.clearRect(0, 0, w, h);
    for (let [x, y, d, a] of stars) {
      c.fillStyle = "rgba(165,202,255," + (0.16 + d * 0.38 + 0.12 * Math.sin(a + t * 4)) + ")";
      c.fillRect(x * w, y * h, d * 1.65, d * 1.65);
    }
    c.save();
    c.translate(w * 0.5, h * 0.5);
    let unit = Math.min(w / 670, h / 455);
    c.scale(unit, unit);
    c.globalCompositeOperation = "lighter";
    glow(0, 0, 257, warm ? "188,34,26" : cool ? "1,135,126" : "16,50,205", 0.55);
    function orbit(r, k, tilt, a, b) {
      c.save();
      c.rotate(tilt);
      c.strokeStyle = "rgba(106,170,255," + b + ")";
      c.lineWidth = 0.85;
      c.beginPath();
      c.ellipse(0, 0, r, k, 0, 0, T);
      c.stroke();
      for (let j = 0; j < 3; j++) {
        const angle = a + t * (j % 2 ? -0.47 : 0.75) + (j * T) / 3,
          x = r * Math.cos(angle),
          y = k * Math.sin(angle);
        glow(x, y, 12, "68,154,255", 0.65);
        c.fillStyle = "#defdff";
        c.beginPath();
        c.arc(x, y, 1.9, 0, T);
        c.fill();
      }
      c.restore();
    }
    orbit(278, 160, -0.33, 0.7, 0.36);
    orbit(257, 154, 0.51, 2, 0.23);
    orbit(212, 190, -0.66, 4, 0.24);
    orbit(337, 137, -0.27, 2, 0.16);
    c.rotate(-0.48);
    c.globalCompositeOperation = "source-over";
    let g = c.createRadialGradient(-36, -40, 9, 0, 0, 146);
    g.addColorStop(0, "#101738");
    g.addColorStop(0.55, "#0b1038");
    g.addColorStop(0.86, "#152f77");
    g.addColorStop(1, "#13286533");
    c.fillStyle = g;
    c.beginPath();
    c.arc(0, 0, 145, 0, T);
    c.fill();
    c.globalCompositeOperation = "lighter";
    const colors = warm
      ? ["255,95,54", "250,78,120", "255,153,78"]
      : cool
        ? ["0,247,189", "22,194,249", "98,255,214"]
        : ["40,203,255", "110,63,248", "55,111,255"];
    for (let m = 0; m < 3; m++) {
      const col = colors[m];
      c.save();
      c.rotate(m * 2.08 + 0.15 * Math.sin(t));
      glow(0, -97, 105, col, 0.33);
      for (let j = 0; j < 45; j++) {
        let v = j / 45,
          off = 2.1 * m + t * 0.55 + v * 1.85,
          am = 17 + v * 16;
        c.lineWidth = j % 7 === 0 ? 1.1 : 0.54;
        c.strokeStyle = "rgba(" + col + "," + (j % 7 === 0 ? 0.35 : 0.17) + ")";
        c.beginPath();
        for (let i = 0; i <= 170; i++) {
          let a = (i * T) / 170,
            r =
              121 +
              am * Math.sin(a * 3 + off) * 0.56 +
              11 * Math.cos(a * 2 - t + v * 2) +
              8 * Math.sin(4 * a + 2 * t + off);
          let x = r * Math.cos(a),
            y = r * Math.sin(a) * (0.66 + v * 0.31) + Math.sin(a * 2 + t) * 28 * (1 - v);
          c.lineTo(x, y);
        }
        c.stroke();
      }
      c.restore();
    }
    const C = Math.cos(0.51),
      S = Math.sin(0.51);
    c.fillStyle = warm ? "#ffc7a5" : "#a3eeff";
    for (let [a, b, z] of dots) {
      let u = b + 0.65 * t,
        r = 136 + 6 * Math.sin(u * 4 + t + a * 3) + 6 * Math.cos(a * 6 + t * 1.2),
        y = r * Math.cos(a),
        x = r * Math.sin(a) * Math.sin(u),
        depth = Math.sin(a) * Math.cos(u),
        v = y * C + depth * r * S;
      c.globalAlpha = 0.12 + z * 0.68;
      c.fillRect(x, v, 0.3 + z * 1.12, 0.3 + z * 1.12);
    }
    c.globalAlpha = 1;
    glow(0, 0, 66, colors[0], 0.28);
    c.restore();
    if (active) {
      const [x, y] = [
        [0.24, 0.24],
        [0.83, 0.29],
        [0.72, 0.83],
        [0.17, 0.72],
      ][active.actor];
      const a = w * x,
        b = h * y,
        cx = (a + w / 2) / 2,
        cy = (b + h / 2) / 2 - 36;
      c.save();
      c.globalCompositeOperation = "lighter";
      c.strokeStyle = warm ? "#ffb379" : "#87bdfe";
      c.lineWidth = 1.3;
      c.setLineDash([4, 7]);
      c.lineDashOffset = -t * 30;
      c.beginPath();
      c.moveTo(a, b);
      c.quadraticCurveTo(cx, cy, w / 2, h / 2);
      c.stroke();
      for (let di of [0, 0.5]) {
        const q = (di + t * 1.5) % 1;
        glow(
          a * (1 - q) ** 2 + cx * 2 * q * (1 - q) + (w / 2) * q * q,
          b * (1 - q) ** 2 + cy * 2 * q * (1 - q) + (h / 2) * q * q,
          9,
          colors[0],
          1,
        );
      }
      c.restore();
    }
  }
  requestAnimationFrame(frame);
}
