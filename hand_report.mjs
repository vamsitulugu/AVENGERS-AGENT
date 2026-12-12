// Reads the Iron Man, Spider-Man and Hulk .glb files (only the small JSON part, so even the 178 MB file is instant)
// and writes hand_report.json: where the wrist, thumb and finger bones sit in the model's rest pose.
// Run from the avengers folder:   node hand_report.mjs
import fs from 'fs'; import path from 'path';
const dir = process.argv[2] || path.join(process.cwd(), '5_characters-Avatars');
const mul = (a, b) => { const o = new Array(16).fill(0); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; };
const local = (n) => {
  if (n.matrix) return n.matrix;
  const [x, y, z, w] = n.rotation || [0, 0, 0, 1], [sx, sy, sz] = n.scale || [1, 1, 1], [tx, ty, tz] = n.translation || [0, 0, 0];
  return [(1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0, 2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0, 2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0, tx, ty, tz, 1];
};
const clean = (s) => (s || '').replace(/^mixamorig:?/i, '').replace(/_\d+$/, '');
const out = {};
for (const f of fs.readdirSync(dir).filter((f) => /iron|spider|hulk/i.test(f) && /\.glb$/i.test(f))) {
  const fd = fs.openSync(path.join(dir, f), 'r'), hd = Buffer.alloc(20); fs.readSync(fd, hd, 0, 20, 0);
  const len = hd.readUInt32LE(12), buf = Buffer.alloc(len); fs.readSync(fd, buf, 0, len, 20); fs.closeSync(fd);
  const j = JSON.parse(buf.toString('utf8')), W = new Array(j.nodes.length), neg = [];
  const walk = (i, parent) => { const n = j.nodes[i], m = mul(parent, local(n)); W[i] = m; if (n.scale && n.scale.some((s) => s < 0)) neg.push(n.name); (n.children || []).forEach((c) => walk(c, m)); };
  const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  for (const r of j.scenes[j.scene || 0].nodes) walk(r, I);
  const pos = {}; j.nodes.forEach((n, i) => { const c = clean(n.name); if (/^(Hips|Head|Spine2|(Left|Right)(Arm|ForeArm|Hand|HandThumb[123]|HandIndex1|HandMiddle[123]|HandRing1|HandPinky1))$/.test(c) && W[i]) pos[c] = [W[i][12], W[i][13], W[i][14]].map((v) => +v.toFixed(5)); });
  out[f] = { negativeScaleNodes: neg, positions: pos };
  console.log(f, '-', Object.keys(pos).length, 'bones read');
}
fs.writeFileSync('hand_report.json', JSON.stringify(out, null, 1));
console.log('Wrote hand_report.json - upload that file to Claude.');
