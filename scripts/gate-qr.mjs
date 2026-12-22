// Makes a PNG of a gate tag link, to print. Usage: node scripts/gate-qr.mjs "<link>" out.png
import { createRequire } from "node:module";
const QRCode = createRequire(new URL("../frontend/package.json", import.meta.url))("qrcode");
const [link, out] = process.argv.slice(2);
if (!link || !out) {
  console.error('Usage: node scripts/gate-qr.mjs "gymflow://tap?c=gft_..." gate-qr.png');
  process.exit(1);
}
await QRCode.toFile(out, link, { width: 600, margin: 3 });
console.log("Wrote", out);
