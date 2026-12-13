import * as THREE from '../../lab/vendor/three.module.js';
// A Mixamo-style skeleton with face morph targets, standing in for a real .glb
export function rig() {
  const pivot = new THREE.Group(), root = new THREE.Group(), holder = new THREE.Group(); holder.add(pivot); pivot.add(root);
  const bone = (n, p, x, y, z) => { const b = new THREE.Bone(); b.name = n; b.position.set(x, y, z); p.add(b); return b; };
  const hips = bone('mixamorig:Hips', root, 0, 1.6, 0), s1 = bone('mixamorig:Spine', hips, 0, 0.3, 0), s2 = bone('mixamorig:Spine2', s1, 0, 0.3, 0), neck = bone('mixamorig:Neck', s2, 0, 0.3, 0), head = bone('mixamorig:Head', neck, 0, 0.2, 0);
  bone('mixamorig:HeadTop_End', head, 0, 0.3, 0); const jaw = bone('mixamorig:Jaw', head, 0, 0.05, 0.08);
  for (const [side, sx] of [['Left', 1], ['Right', -1]]) {
    const up = bone(`mixamorig:${side}Arm`, s2, 0.4 * sx, 0.1, 0), fore = bone(`mixamorig:${side}ForeArm`, up, 0.06 * sx, -0.5, 0), hand = bone(`mixamorig:${side}Hand`, fore, 0.06 * sx, -0.5, 0);
    for (const f of ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky']) { let p = hand; for (let i = 1; i <= 3; i++) p = bone(`mixamorig:${side}Hand${f}${i}`, p, 0, -0.06, 0.02); }
  }
  const geo = new THREE.BoxGeometry(1, 1, 1); geo.morphAttributes.position = [geo.attributes.position.clone(), geo.attributes.position.clone(), geo.attributes.position.clone()];
  const mesh = new THREE.SkinnedMesh(geo, new THREE.MeshBasicMaterial()); mesh.morphTargetDictionary = { mouthSmileLeft: 0, jawOpen: 1, eyeBlinkLeft: 2 }; mesh.morphTargetInfluences = [0, 0, 0]; root.add(mesh);
  holder.updateMatrixWorld(true); return { holder, pivot, root, head, jaw, s2 };
}
