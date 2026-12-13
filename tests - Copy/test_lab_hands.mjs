// Run: node tests/test_lab_hands.mjs  (checks the hologram touch screen for three body sizes; no browser needed)
const ctx=new Proxy({}, {get:(t,k)=> (k in t? t[k] : ()=>{}), set:(t,k,v)=>{t[k]=v;return true}});
globalThis.document={createElement:()=>({width:0,height:0,getContext:()=>ctx})};
import * as THREE from '../lab/vendor/three.module.js';
import { createAnimator } from '../lab/js/anim.js';
function chain(names, step, parent){ let p=parent; const out=[]; for(const n of names){const b=new THREE.Bone(); b.name=n; b.position.copy(step); p.add(b); out.push(b); p=b;} return out; }
function build(k, shoulder){
  const root=new THREE.Group(), hips=new THREE.Bone(); hips.name='mixamorig:Hips'; root.add(hips);
  const spine=new THREE.Bone(); spine.name='mixamorig:Spine'; spine.position.set(0,1*k,0); hips.add(spine);
  for (const [sd,S] of [[1,'Left'],[-1,'Right']]) {
    const sh=new THREE.Bone(); sh.name=`mixamorig:${S}Shoulder`; sh.position.set(sd*shoulder*k,0.6*k,0); spine.add(sh);
    const [up,fo,ha]=chain([`mixamorig:${S}Arm`,`mixamorig:${S}ForeArm`,`mixamorig:${S}Hand`],new THREE.Vector3(sd*0.3*k,0,0),sh);
    up.position.set(sd*0.1*k,0,0);
    ['Thumb','Index','Middle','Ring','Pinky'].forEach((f,i)=>{ const c=chain([1,2,3].map(j=>`mixamorig:${S}Hand${f}${j}`),new THREE.Vector3(sd*0.035*k,0,0),ha); c[0].position.set(sd*0.03*k,0,(i-2)*0.02*k); });
  }
  root.updateMatrixWorld(true); return root;
}
let bad=0;
for (const [name,k,shoulder] of [['spider-size',0.85,0.12],['iron-size',1,0.15],['hulk-size',1.6,0.3]]) {
  const root=build(k,shoulder), pivot=new THREE.Group(); pivot.add(root); const holder=new THREE.Group(); holder.add(pivot); holder.updateMatrixWorld(true);
  const a=createAnimator({pivot,root,holder,H:2*k,tune:{fingers:0.3}}); a.setAuto(false);
  const scr=a.keyboard.children[0];
  for (const g of a.GESTURES){ if(g==='idle')continue; a.play(g,5); for(let i=0;i<60;i++){a.update(1/60,i/60,2); holder.updateMatrixWorld(true); root.traverse(o=>{if(o.isBone){const q=o.quaternion; if(![q.x,q.y,q.z,q.w].every(Number.isFinite))bad++;}});} }
  a.play('type',20); let el=180, wr=0, hmin=9, hmax=-9, n=0, reachFail=0;
  for(let i=0;i<240;i++){ a.update(1/60,i/60,2); holder.updateMatrixWorld(true); scr.updateWorldMatrix(true,false);
    for(const S of ['Left','Right']){ const g=nm=>{let o;root.traverse(x=>{if(x.name==='mixamorig:'+S+nm)o=x});return o.getWorldPosition(new THREE.Vector3())};
      const sh=g('Arm'),e=g('ForeArm'),w=g('Hand'),m1=g('HandMiddle1'),tip=g('HandMiddle3'); if(i>40){ el=Math.min(el, sh.clone().sub(e).angleTo(w.clone().sub(e))*57.3); wr=Math.max(wr,w.clone().sub(e).angleTo(m1.clone().sub(w))*57.3);
        const lp=scr.worldToLocal(tip.clone()); hmin=Math.min(hmin,lp.y/(a.reach)); hmax=Math.max(hmax,lp.y/(a.reach)); } } }
  console.log(name.padEnd(12),'reach',a.reach.toFixed(2),'| wrist bend max',wr.toFixed(0)+'deg','| elbow angle min '+el.toFixed(0)+'deg (180=straight) | fingertip height over screen (x arm length): ',hmin.toFixed(2),'..',hmax.toFixed(2));
}
console.log(bad?'FAIL NaN':'PASS no NaN, all gestures run');
