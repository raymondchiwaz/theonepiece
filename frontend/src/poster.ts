// Canvas wanted-poster renderer following the MIT-licensed layout pipeline of
// github.com/YuskaWu/one-piece-wanted-poster (constants.ts, Text.ts, Bounty.ts, Photo.ts).
// Paper texture is generated procedurally; that repo's image assets are excluded
// from its license and are not used.
export type PosterData = {
  member_name: string;
  amount: number;
  photo: HTMLImageElement | null;
};

const W = 800;
const H = 1100;
const PHOTO = { x: 74, y: 252, width: 638, height: 484 };
const NAME = { x: 87, y: 826, width: 586, height: 114 };
const BOUNTY = { x: 82, y: 958, width: 592, height: 85, bellyGap: 18 };

function mulberry32(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function noiseTile(): HTMLCanvasElement {
  const tile = document.createElement("canvas");
  tile.width = tile.height = 96;
  const ctx = tile.getContext("2d")!;
  const img = ctx.createImageData(96, 96);
  for (let i = 0; i < img.data.length; i += 4) {
    const roll = Math.random();
    if (roll > 0.86) img.data[i + 3] = 14 + Math.floor(Math.random() * 26);
    else if (roll < 0.05) img.data[i + 3] = 20;
    else continue;
    img.data[i] = 96;
    img.data[i + 1] = 66;
    img.data[i + 2] = 28;
  }
  ctx.putImageData(img, 0, 0);
  return tile;
}

function drawPaper(ctx: CanvasRenderingContext2D, seedText: string) {
  let seed = 0;
  for (const ch of seedText) seed = (seed * 31 + ch.charCodeAt(0)) | 0;
  const rand = mulberry32(seed || 7);

  const base = ctx.createLinearGradient(0, 0, 140, H);
  base.addColorStop(0, "#f2e6c0");
  base.addColorStop(0.55, "#e8d6a6");
  base.addColorStop(1, "#dac189");
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, W, H);

  for (let i = 0; i < 13; i++) {
    const cx = rand() * W;
    const cy = rand() * H;
    const r = 50 + rand() * 150;
    const stain = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
    stain.addColorStop(0, `rgba(122,86,34,${(0.05 + rand() * 0.09).toFixed(3)})`);
    stain.addColorStop(1, "rgba(122,86,34,0)");
    ctx.fillStyle = stain;
    ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
  }

  const pattern = ctx.createPattern(noiseTile(), "repeat");
  if (pattern) {
    ctx.fillStyle = pattern;
    ctx.fillRect(0, 0, W, H);
  }

  ctx.lineWidth = 1;
  for (let i = 0; i < 260; i++) {
    const x = rand() * W;
    const y = rand() * H;
    const len = 6 + rand() * 22;
    const ang = rand() * Math.PI;
    ctx.strokeStyle = rand() > 0.5 ? "rgba(255,250,230,.05)" : "rgba(107,78,34,.05)";
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + Math.cos(ang) * len, y + Math.sin(ang) * len);
    ctx.stroke();
  }

  const vignette = ctx.createRadialGradient(W / 2, H * 0.46, H * 0.3, W / 2, H * 0.46, H * 0.78);
  vignette.addColorStop(0, "rgba(90,60,20,0)");
  vignette.addColorStop(1, "rgba(90,60,20,.32)");
  ctx.fillStyle = vignette;
  ctx.fillRect(0, 0, W, H);

  const edges: Array<[number, number, number, number]> = [
    [0, 0, 0, 30],
    [0, H, 0, H - 30],
    [0, 0, 30, 0],
    [W, 0, W - 30, 0],
  ];
  for (const [x0, y0, x1, y1] of edges) {
    const burn = ctx.createLinearGradient(x0, y0, x1, y1);
    burn.addColorStop(0, "rgba(70,42,12,.4)");
    burn.addColorStop(1, "rgba(70,42,12,0)");
    ctx.fillStyle = burn;
    ctx.fillRect(0, 0, W, H);
  }

  ctx.strokeStyle = "rgba(90,60,25,.35)";
  ctx.lineWidth = 3;
  ctx.strokeRect(4, 4, W - 8, H - 8);
}

/** The repo's ink technique: soft-light black layers, then a 'color' composite tint. */
function inkText(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  maxWidth?: number,
) {
  ctx.save();
  ctx.fillStyle = "rgba(0,0,0,0.78)";
  ctx.globalCompositeOperation = "soft-light";
  for (let i = 0; i < 3; i++) ctx.fillText(text, x, y, maxWidth);
  ctx.fillStyle = "rgb(84,60,48)";
  ctx.globalCompositeOperation = "color";
  ctx.fillText(text, x, y, maxWidth);
  ctx.restore();
}

function setLetterSpacing(ctx: CanvasRenderingContext2D, value: string) {
  try {
    (ctx as CanvasRenderingContext2D & { letterSpacing?: string }).letterSpacing = value;
  } catch {
    /* older engines */
  }
}

function drawHeadings(ctx: CanvasRenderingContext2D) {
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";

  setLetterSpacing(ctx, "18px");
  ctx.font = '900 164px Georgia, "Times New Roman", serif';
  const measured = ctx.measureText("WANTED").width;
  const stretch = 650 / measured;
  ctx.save();
  ctx.translate(W / 2, 148);
  ctx.scale(stretch, 1);
  inkText(ctx, "WANTED", 0, 0);
  ctx.restore();

  setLetterSpacing(ctx, "15px");
  ctx.font = '700 40px Georgia, "Times New Roman", serif';
  inkText(ctx, "DEAD OR ALIVE", W / 2, 224);
  setLetterSpacing(ctx, "0px");
}

function drawPhoto(ctx: CanvasRenderingContext2D, photo: HTMLImageElement | null) {
  const { x, y, width, height } = PHOTO;
  ctx.save();
  ctx.shadowColor = "rgba(0,0,0,.55)";
  ctx.shadowBlur = 10;
  ctx.fillStyle = "#f6edd5";
  ctx.fillRect(x, y, width, height);
  ctx.restore();

  ctx.strokeStyle = "rgba(74,58,36,.85)";
  ctx.lineWidth = 4;
  ctx.strokeRect(x + 8, y + 8, width - 16, height - 16);
  ctx.strokeStyle = "rgba(74,58,36,.5)";
  ctx.lineWidth = 2;
  ctx.strokeRect(x + 1, y + 1, width - 2, height - 2);

  if (photo && photo.width && photo.height) {
    const scale = Math.max(width / photo.width, height / photo.height);
    const w = photo.width * scale;
    const h = photo.height * scale;
    ctx.save();
    ctx.beginPath();
    ctx.rect(x + 3, y + 3, width - 6, height - 6);
    ctx.clip();
    try {
      ctx.filter = "grayscale(0.88) sepia(0.42) contrast(1.06) brightness(0.96)";
    } catch {
      /* unsupported: plain draw */
    }
    ctx.drawImage(photo, x + (width - w) / 2, y + (height - h) / 2, w, h);
    ctx.filter = "none";
    ctx.restore();
    return;
  }

  ctx.save();
  ctx.translate(x + width / 2, y + height / 2);
  ctx.scale(19, 19);
  ctx.translate(-12, -12);
  ctx.fillStyle = "#4a3a24";
  ctx.fill(new Path2D("M12 2a8 8 0 0 0-8 8c0 2.9 1.6 5.4 4 6.8V20a2 2 0 0 0 2 2h4a2 2 0 0 0 2-2v-3.2c2.4-1.4 4-3.9 4-6.8a8 8 0 0 0-8-8Z"));
  ctx.fillStyle = "#efe2c0";
  ctx.fill(new Path2D("M9 10a1.6 1.6 0 1 0 0-.001Z M15 10a1.6 1.6 0 1 0 0-.001Z"));
  ctx.restore();
}

export function drawPoster(canvas: HTMLCanvasElement, data: PosterData) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.clearRect(0, 0, W, H);
  drawPaper(ctx, data.member_name);
  drawHeadings(ctx);
  drawPhoto(ctx, data.photo);

  ctx.textBaseline = "top";
  setLetterSpacing(ctx, "2px");
  ctx.font = `700 ${NAME.height * 1.6}px "Scheherazade New", Georgia, serif`;
  const actualHeight =
    ctx.measureText(data.member_name).actualBoundingBoxAscent +
    ctx.measureText(data.member_name).actualBoundingBoxDescent;
  const shrink = NAME.height / (actualHeight || 1);
  ctx.font = `700 ${Math.floor(NAME.height * 1.6 * shrink)}px "Scheherazade New", Georgia, serif`;
  inkText(ctx, data.member_name.toUpperCase(), NAME.x + NAME.width / 2, NAME.y, NAME.width);

  const number = data.amount.toLocaleString("en-US") + "-";
  ctx.textAlign = "center";
  ctx.font = '700 54px Georgia, "Times New Roman", serif';
  const bellyFont = '700 62px Georgia, "Times New Roman", serif';
  const numberWidth = ctx.measureText(number).width;
  const bellyWidth = 44;
  const totalWidth = bellyWidth + BOUNTY.bellyGap + numberWidth;
  const startX = BOUNTY.x + BOUNTY.width / 2 - totalWidth / 2;
  const centerY = BOUNTY.y + BOUNTY.height / 2;

  ctx.textBaseline = "middle";
  ctx.save();
  ctx.translate(startX + bellyWidth / 2, centerY + 3);
  ctx.font = bellyFont;
  inkText(ctx, "\u0E3F", 0, 0);
  ctx.restore();
  ctx.save();
  ctx.translate(startX + bellyWidth + BOUNTY.bellyGap + numberWidth / 2, centerY);
  ctx.font = '700 54px Georgia, "Times New Roman", serif';
  inkText(ctx, number, 0, 0);
  ctx.restore();
  setLetterSpacing(ctx, "0px");
}
