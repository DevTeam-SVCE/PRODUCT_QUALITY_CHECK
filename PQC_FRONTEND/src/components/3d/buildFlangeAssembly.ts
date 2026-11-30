import * as THREE from 'three';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from './flangeGeometrySpec';

export interface FlangeAssemblyHandles {
  root: THREE.Group;
  layers: {
    rearCollar: THREE.Group;
    baseWeb: THREE.Group;
    sealRing: THREE.Group;
    outerFlange: THREE.Group;
    centralHub: THREE.Group;
    spacerRing: THREE.Group;
    fasteners: THREE.Group;
    alignmentWireframe: THREE.Group;
    scanLaser: THREE.Mesh;
    scanMarkers: THREE.Mesh[];
  };
  dispose: () => void;
}

function createBrushedMetalTexture(): THREE.CanvasTexture {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    ctx.fillStyle = '#c8cfd6';
    ctx.fillRect(0, 0, size, size);
    const cx = size / 2;
    const cy = size / 2;
    // Concentric lathe turning micro-grooves
    for (let r = 8; r < size * 0.72; r += 2) {
      const shade = 185 + Math.round(Math.sin(r * 0.65) * 18 + ((r * 17) % 13));
      ctx.strokeStyle = `rgb(${shade}, ${shade + 3}, ${shade + 7})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.stroke();
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.NoColorSpace;
  return tex;
}

function degToMathRad(angleDegClockwiseFromTop: number): number {
  // Convert clockwise-from-+Y angle to standard counter-clockwise-from-+X math angle
  return ((90 - angleDegClockwiseFromTop) * Math.PI) / 180;
}

function createNotchedOuterFlangeShape(): THREE.Shape {
  const {
    outerRadius,
    rimInnerRadius,
    notchStartDeg,
    notchEndDeg,
    notchFloorRadius,
    internalLobeAnglesDeg,
    internalLobeRadius,
    peripheralHoles,
  } = FLANGE_GEOMETRY_SPEC;

  const shape = new THREE.Shape();
  // Walk outer perimeter from notchEndDeg clockwise to notchStartDeg
  const startClock = notchEndDeg;
  const endClock = notchStartDeg + 360;
  const steps = 96;
  for (let i = 0; i <= steps; i++) {
    const deg = startClock + ((endClock - startClock) * i) / steps;
    const p = holePolarToXY(deg, outerRadius);
    if (i === 0) shape.moveTo(p.x, p.y);
    else shape.lineTo(p.x, p.y);
  }
  // Cut inward into the notch floor along notchStartDeg -> notchEndDeg
  const notchSteps = 12;
  for (let i = 0; i <= notchSteps; i++) {
    const deg = notchStartDeg + ((notchEndDeg - notchStartDeg) * i) / notchSteps;
    const p = holePolarToXY(deg, notchFloorRadius);
    shape.lineTo(p.x, p.y);
  }
  shape.closePath();

  // Inner boundary hole with the 3 subtle inward scallop lobes
  const innerHole = new THREE.Path();
  const innerSteps = 120;
  for (let i = 0; i <= innerSteps; i++) {
    const deg = (360 * i) / innerSteps;
    let r: number = rimInnerRadius;
    for (const lobeDeg of internalLobeAnglesDeg) {
      let diff = Math.abs(((deg - lobeDeg + 540) % 360) - 180);
      if (diff < 11) {
        const t = Math.cos((diff / 11) * (Math.PI / 2));
        r = Math.max(r, rimInnerRadius + internalLobeRadius * 0.65 * t);
      }
    }
    const p = holePolarToXY(deg, r);
    if (i === 0) innerHole.moveTo(p.x, p.y);
    else innerHole.lineTo(p.x, p.y);
  }
  innerHole.closePath();
  shape.holes.push(innerHole);

  // Genuine extruded mesh holes for all 19 peripheral openings
  for (const hole of peripheralHoles) {
    const center = holePolarToXY(hole.angleDeg, outerRadius * hole.radiusRatio);
    const holePath = new THREE.Path();
    holePath.absarc(center.x, center.y, hole.holeRadius, 0, Math.PI * 2, true);
    shape.holes.push(holePath);
  }

  return shape;
}

function createBaseWebShape(): THREE.Shape {
  const {
    outerRadius,
    rimInnerRadius,
    centralBoreRadius,
    internalPocketHoles,
  } = FLANGE_GEOMETRY_SPEC;

  const shape = new THREE.Shape();
  shape.absarc(0, 0, rimInnerRadius + 0.04, 0, Math.PI * 2, false);

  const bore = new THREE.Path();
  bore.absarc(0, 0, centralBoreRadius, 0, Math.PI * 2, true);
  shape.holes.push(bore);

  for (const ph of internalPocketHoles) {
    const center = holePolarToXY(ph.angleDeg, outerRadius * ph.radiusRatio);
    const hp = new THREE.Path();
    hp.absarc(center.x, center.y, ph.holeRadius, 0, Math.PI * 2, true);
    shape.holes.push(hp);
  }
  return shape;
}

function createAnnulusShape(innerR: number, outerR: number): THREE.Shape {
  const shape = new THREE.Shape();
  shape.absarc(0, 0, outerR, 0, Math.PI * 2, false);
  const hole = new THREE.Path();
  hole.absarc(0, 0, innerR, 0, Math.PI * 2, true);
  shape.holes.push(hole);
  return shape;
}

export function buildFlangeAssembly(maxAnisotropy = 4): FlangeAssemblyHandles {
  const root = new THREE.Group();
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];

  const brushedMap = createBrushedMetalTexture();
  brushedMap.anisotropy = maxAnisotropy;

  const machinedAluminumMat = new THREE.MeshPhysicalMaterial({
    color: 0xc2ccd6,
    metalness: 0.88,
    roughness: 0.24,
    roughnessMap: brushedMap,
    bumpMap: brushedMap,
    bumpScale: 0.008,
    clearcoat: 0.15,
    clearcoatRoughness: 0.3,
    anisotropy: 0.6,
  });

  const recessedSteelMat = new THREE.MeshStandardMaterial({
    color: 0x7b8996,
    metalness: 0.78,
    roughness: 0.48,
    bumpMap: brushedMap,
    bumpScale: 0.012,
  });

  const brightHubMat = new THREE.MeshPhysicalMaterial({
    color: 0xd5dde5,
    metalness: 0.92,
    roughness: 0.16,
    roughnessMap: brushedMap,
    anisotropy: 0.75,
  });

  const sealGasketMat = new THREE.MeshStandardMaterial({
    color: 0x087e8b,
    metalness: 0.1,
    roughness: 0.65,
  });

  const fastenerMat = new THREE.MeshStandardMaterial({
    color: 0x52606d,
    metalness: 0.85,
    roughness: 0.28,
  });

  const wireframeMat = new THREE.LineBasicMaterial({
    color: 0x35d0be,
    transparent: true,
    opacity: 0.85,
  });

  materials.push(
    machinedAluminumMat,
    recessedSteelMat,
    brightHubMat,
    sealGasketMat,
    fastenerMat,
    wireframeMat,
  );

  const {
    outerRadius,
    rimInnerRadius,
    channelInnerRadius,
    centralBoreRadius,
    baseWebThickness,
    outerRimDepth,
    centralHubDepth,
    internalPocketHoles,
    peripheralHoles,
  } = FLANGE_GEOMETRY_SPEC;

  // 1. Main Notched Outer Flange Ring (with 19 real peripheral hole cutouts)
  const outerShape = createNotchedOuterFlangeShape();
  const outerGeo = new THREE.ExtrudeGeometry(outerShape, {
    depth: outerRimDepth,
    bevelEnabled: true,
    bevelThickness: 0.02,
    bevelSize: 0.018,
    bevelSegments: 2,
    curveSegments: 36,
  });
  outerGeo.translate(0, 0, -outerRimDepth / 2);
  geometries.push(outerGeo);
  const outerMesh = new THREE.Mesh(outerGeo, machinedAluminumMat);
  outerMesh.castShadow = true;
  outerMesh.receiveShadow = true;
  const outerFlange = new THREE.Group();
  outerFlange.add(outerMesh);

  // 2. Recessed Base Web (with central bore + 3 internal pocket hole cutouts)
  const webShape = createBaseWebShape();
  const webGeo = new THREE.ExtrudeGeometry(webShape, {
    depth: baseWebThickness,
    bevelEnabled: false,
    curveSegments: 36,
  });
  webGeo.translate(0, 0, -outerRimDepth / 2);
  geometries.push(webGeo);
  const webMesh = new THREE.Mesh(webGeo, recessedSteelMat);
  webMesh.castShadow = true;
  webMesh.receiveShadow = true;
  const baseWeb = new THREE.Group();
  baseWeb.add(webMesh);

  // 3. Central Raised Hub Boss
  const hubShape = createAnnulusShape(centralBoreRadius, channelInnerRadius);
  const hubGeo = new THREE.ExtrudeGeometry(hubShape, {
    depth: centralHubDepth,
    bevelEnabled: true,
    bevelThickness: 0.02,
    bevelSize: 0.02,
    bevelSegments: 2,
    curveSegments: 48,
  });
  hubGeo.translate(0, 0, -outerRimDepth / 2 + 0.02);
  geometries.push(hubGeo);
  const hubMesh = new THREE.Mesh(hubGeo, brightHubMat);
  hubMesh.castShadow = true;
  hubMesh.receiveShadow = true;
  const centralHub = new THREE.Group();
  centralHub.add(hubMesh);

  // 4. Illustrative Rear Collar (inspired by photo2.jpeg rear hub boss)
  const rearCollarShape = createAnnulusShape(
    centralBoreRadius,
    channelInnerRadius * 0.92,
  );
  const rearCollarGeo = new THREE.ExtrudeGeometry(rearCollarShape, {
    depth: 0.16,
    bevelEnabled: true,
    bevelThickness: 0.015,
    bevelSize: 0.015,
    bevelSegments: 2,
    curveSegments: 36,
  });
  rearCollarGeo.translate(0, 0, -outerRimDepth / 2 - 0.16);
  geometries.push(rearCollarGeo);
  const rearCollarMesh = new THREE.Mesh(rearCollarGeo, recessedSteelMat);
  const rearCollar = new THREE.Group();
  rearCollar.add(rearCollarMesh);

  // 5. Illustrative Internal Spacer Ring (sits inside channel when assembled/exploded)
  const spacerShape = createAnnulusShape(
    channelInnerRadius + 0.06,
    rimInnerRadius - 0.06,
  );
  const spacerGeo = new THREE.ExtrudeGeometry(spacerShape, {
    depth: 0.08,
    bevelEnabled: true,
    bevelThickness: 0.008,
    bevelSize: 0.008,
    bevelSegments: 1,
    curveSegments: 36,
  });
  spacerGeo.translate(0, 0, -outerRimDepth / 2 + baseWebThickness + 0.02);
  geometries.push(spacerGeo);
  const spacerMesh = new THREE.Mesh(spacerGeo, brightHubMat);
  const spacerRing = new THREE.Group();
  spacerRing.add(spacerMesh);

  // 6. Illustrative Elastomeric Shim / Seal Ring
  const sealGeo = new THREE.TorusGeometry(
    (channelInnerRadius + rimInnerRadius) / 2,
    0.032,
    12,
    48,
  );
  geometries.push(sealGeo);
  const sealMesh = new THREE.Mesh(sealGeo, sealGasketMat);
  sealMesh.position.z = -outerRimDepth / 2 + baseWebThickness + 0.01;
  const sealRing = new THREE.Group();
  sealRing.add(sealMesh);

  // 7. Three Illustrative Alignment Dowel Pins (aligned with the 3 internal pocket holes)
  const pinGeo = new THREE.CylinderGeometry(0.045, 0.045, 0.42, 16);
  pinGeo.rotateX(Math.PI / 2);
  geometries.push(pinGeo);
  const fasteners = new THREE.Group();
  for (const ph of internalPocketHoles) {
    const p = holePolarToXY(ph.angleDeg, outerRadius * ph.radiusRatio);
    const pin = new THREE.Mesh(pinGeo, fastenerMat);
    pin.position.set(p.x, p.y, 0.05);
    fasteners.add(pin);
  }

  // 8. STEP Alignment Wireframe Reference (for STEP Model Alignment view)
  const outerEdgesGeo = new THREE.EdgesGeometry(outerGeo, 24);
  const hubEdgesGeo = new THREE.EdgesGeometry(hubGeo, 24);
  geometries.push(outerEdgesGeo, hubEdgesGeo);
  const alignmentWireframe = new THREE.Group();
  alignmentWireframe.add(new THREE.LineSegments(outerEdgesGeo, wireframeMat));
  alignmentWireframe.add(new THREE.LineSegments(hubEdgesGeo, wireframeMat));
  alignmentWireframe.visible = false;

  // 9. Scanning Laser Line & Feature Markers (23 markers: 1 bore + 19 peripheral + 3 pocket holes)
  const laserGeo = new THREE.BoxGeometry(outerRadius * 2.25, 0.028, 0.02);
  const laserMat = new THREE.MeshBasicMaterial({
    color: 0x35d0be,
    transparent: true,
    opacity: 0.9,
  });
  geometries.push(laserGeo);
  materials.push(laserMat);
  const scanLaser = new THREE.Mesh(laserGeo, laserMat);
  scanLaser.position.z = outerRimDepth / 2 + 0.05;
  scanLaser.visible = false;

  const scanMarkers: THREE.Mesh[] = [];
  const markerTargets = [
    { x: 0, y: 0, r: centralBoreRadius + 0.03 },
    ...peripheralHoles.map((h) => {
      const p = holePolarToXY(h.angleDeg, outerRadius * h.radiusRatio);
      return { x: p.x, y: p.y, r: h.holeRadius + 0.02 };
    }),
    ...internalPocketHoles.map((h) => {
      const p = holePolarToXY(h.angleDeg, outerRadius * h.radiusRatio);
      return { x: p.x, y: p.y, r: h.holeRadius + 0.025 };
    }),
  ];

  for (const mt of markerTargets) {
    const ringGeo = new THREE.RingGeometry(mt.r * 0.85, mt.r * 1.15, 24);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0x35d0be,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0,
    });
    geometries.push(ringGeo);
    materials.push(ringMat);
    const marker = new THREE.Mesh(ringGeo, ringMat);
    marker.position.set(mt.x, mt.y, outerRimDepth / 2 + 0.035);
    marker.visible = false;
    scanMarkers.push(marker);
    root.add(marker);
  }

  root.add(
    rearCollar,
    baseWeb,
    sealRing,
    outerFlange,
    centralHub,
    spacerRing,
    fasteners,
    alignmentWireframe,
    scanLaser,
  );

  // Subtle tilt so the circular machined flange reads cleanly in 3D space
  void degToMathRad;

  return {
    root,
    layers: {
      rearCollar,
      baseWeb,
      sealRing,
      outerFlange,
      centralHub,
      spacerRing,
      fasteners,
      alignmentWireframe,
      scanLaser,
      scanMarkers,
    },
    dispose: () => {
      geometries.forEach((g) => g.dispose());
      materials.forEach((m) => m.dispose());
      brushedMap.dispose();
    },
  };
}
