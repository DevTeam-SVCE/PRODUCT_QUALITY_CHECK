import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { buildFlangeAssembly, type FlangeAssemblyHandles } from './buildFlangeAssembly';

export type FlangeViewportMode = 'hero' | 'exploded' | 'alignment' | 'scanning' | 'compact';

interface FlangeViewport3DProps {
  mode: FlangeViewportMode;
  explodeProgress?: number; // 0..1 for exploded mode
  alignmentProgress?: number; // 0..1 for alignment mode
  scanningActive?: boolean;
  reducedMotion?: boolean;
  className?: string;
  ariaLabel?: string;
}

const detectSoftwareWebGL = (): boolean => {
  try {
    const canvas = document.createElement('canvas');
    const gl = canvas.getContext('webgl2');
    if (!gl) return true;
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    const param = ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER;
    const gpu = String(gl.getParameter(param));
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return /SwiftShader|llvmpipe|softpipe|Software|Basic Render/i.test(gpu);
  } catch {
    return true;
  }
};

export const FlangeViewport3D: React.FC<FlangeViewport3DProps> = ({
  mode,
  explodeProgress = 0,
  alignmentProgress = 0.35,
  scanningActive = true,
  reducedMotion = false,
  className = '',
  ariaLabel = 'Interactive 3D machined flange component showcase',
}) => {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  // Store reactive props in refs so HUD/slider updates never tear down the WebGLRenderer
  const stateRef = useRef({
    mode,
    explodeProgress,
    alignmentProgress,
    scanningActive,
    reducedMotion,
    currentExplode: explodeProgress,
    currentAlign: alignmentProgress,
    scanY: 2.1,
    scanDir: -1,
    pointerX: 0,
    pointerY: 0,
  });

  const requestRenderRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    stateRef.current.mode = mode;
    stateRef.current.explodeProgress = explodeProgress;
    stateRef.current.alignmentProgress = alignmentProgress;
    stateRef.current.scanningActive = scanningActive;
    stateRef.current.reducedMotion = reducedMotion;
    requestRenderRef.current?.();
  }, [mode, explodeProgress, alignmentProgress, scanningActive, reducedMotion]);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    const isSoftwareGl = detectSoftwareWebGL();
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: !isSoftwareGl,
        alpha: true,
        powerPreference: 'high-performance',
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.96;
    renderer.setPixelRatio(
      isSoftwareGl ? 1 : Math.min(window.devicePixelRatio || 1, 2),
    );
    renderer.shadowMap.enabled = !isSoftwareGl;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    const width = Math.max(container.clientWidth, 320);
    const height = Math.max(container.clientHeight, 240);
    renderer.setSize(width, height);

    const domEl = renderer.domElement;
    domEl.style.width = '100%';
    domEl.style.height = '100%';
    domEl.style.display = 'block';
    container.appendChild(domEl);

    const onContextLost = (e: Event) => {
      e.preventDefault();
      setWebglFailed(true);
    };
    domEl.addEventListener('webglcontextlost', onContextLost);

    const scene = new THREE.Scene();
    const pmremGenerator = new THREE.PMREMGenerator(renderer);
    const roomEnv = new RoomEnvironment();
    const envTarget = pmremGenerator.fromScene(roomEnv, 0.04);
    scene.environment = envTarget.texture;
    roomEnv.dispose();
    pmremGenerator.dispose();

    const initialAspect = width / height;
    const initialFov =
      initialAspect < 1.1
        ? Math.min(52, Math.round(36 / Math.max(initialAspect, 0.72)))
        : 36;
    const camera = new THREE.PerspectiveCamera(initialFov, initialAspect, 0.1, 100);
    if (mode === 'exploded') {
      camera.position.set(4.5, 2.7, 5.4);
    } else if (mode === 'scanning' || mode === 'alignment') {
      camera.position.set(0.35, 0.35, 6.9);
    } else {
      camera.position.set(2.1, 1.55, 6.7);
    }

    // Balanced 3-point industrial studio lighting
    const hemiLight = new THREE.HemisphereLight(0xdce8f2, 0x455563, 0.65);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight(0xfff5ea, 1.25);
    keyLight.position.set(4.5, 5.5, 5.0);
    if (!isSoftwareGl) {
      keyLight.castShadow = true;
      keyLight.shadow.mapSize.set(1024, 1024);
      keyLight.shadow.camera.near = 1;
      keyLight.shadow.camera.far = 20;
      keyLight.shadow.camera.left = -3.5;
      keyLight.shadow.camera.right = 3.5;
      keyLight.shadow.camera.top = 3.5;
      keyLight.shadow.camera.bottom = -3.5;
      keyLight.shadow.bias = -0.0005;
      keyLight.shadow.normalBias = 0.02;
    }
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0x35d0be, 0.9);
    rimLight.position.set(-4.0, -2.5, -3.5);
    scene.add(rimLight);

    const assembly: FlangeAssemblyHandles = buildFlangeAssembly(
      renderer.capabilities.getMaxAnisotropy(),
    );
    scene.add(assembly.root);

    const controls = new OrbitControls(camera, domEl);
    controls.enableZoom = mode !== 'hero' && mode !== 'compact';
    controls.enablePan = false;
    controls.enableDamping = !isSoftwareGl;
    controls.dampingFactor = 0.08;
    controls.minDistance = 3.2;
    controls.maxDistance = 8.5;

    let frameId = 0;
    let disposed = false;
    let renderBusy = false;
    let renderDirty = false;
    let userInteracting = false;
    let lastTime = performance.now();

    const applySceneTransforms = (dt: number) => {
      const s = stateRef.current;
      const dampFactor = s.reducedMotion ? 1 : 1 - Math.exp(-8 * dt);
      const t = performance.now() * 0.001;

      if (!s.reducedMotion && (s.mode === 'hero' || s.mode === 'compact')) {
        keyLight.position.set(
          Math.cos(t * 0.85) * 5.2,
          4.8 + Math.sin(t * 0.6) * 0.9,
          Math.sin(t * 0.85) * 4.0 + 2.8,
        );
        rimLight.position.set(
          -Math.cos(t * 0.65) * 4.2,
          -2.2 + Math.cos(t * 0.8) * 0.6,
          -3.4,
        );
      } else {
        keyLight.position.set(4.5, 5.5, 5.0);
        rimLight.position.set(-4.0, -2.5, -3.5);
      }

      // Smoothly interpolate explode and alignment states
      const heroBreath =
        s.mode === 'hero' && !s.reducedMotion
          ? Math.pow(0.5 + 0.5 * Math.sin(t * 0.9), 2) * 0.14
          : 0;

      s.currentExplode = THREE.MathUtils.lerp(
        s.currentExplode,
        s.mode === 'exploded' ? s.explodeProgress : heroBreath,
        dampFactor,
      );
      s.currentAlign = THREE.MathUtils.lerp(
        s.currentAlign,
        s.mode === 'alignment' ? s.alignmentProgress : 1,
        dampFactor,
      );

      const ex = s.currentExplode;
      const { layers } = assembly;
      layers.rearCollar.position.z = -ex * 1.45;
      layers.baseWeb.position.z = -ex * 0.65;
      layers.sealRing.position.z = -ex * 0.1;
      layers.outerFlange.position.z = ex * 0.35;
      layers.centralHub.position.z = ex * 0.72;
      layers.spacerRing.position.z = ex * 1.12;
      layers.fasteners.position.z = ex * 1.62;

      if (s.mode === 'exploded') {
        layers.alignmentWireframe.visible = false;
        layers.scanLaser.visible = false;
        layers.scanMarkers.forEach((m) => {
          m.visible = false;
        });
        assembly.root.rotation.y = THREE.MathUtils.lerp(
          assembly.root.rotation.y,
          -0.45 + ex * 0.24 + s.pointerX * 0.14,
          dampFactor,
        );
        assembly.root.rotation.x = THREE.MathUtils.lerp(
          assembly.root.rotation.x,
          -0.25 + s.pointerY * 0.08,
          dampFactor,
        );
        assembly.root.rotation.z = THREE.MathUtils.lerp(assembly.root.rotation.z, 0, dampFactor);
        assembly.root.position.y = 0;
      } else if (s.mode === 'alignment') {
        layers.alignmentWireframe.visible = true;
        layers.scanLaser.visible = false;
        layers.scanMarkers.forEach((m) => {
          m.visible = false;
        });
        const offset = 1 - s.currentAlign;
        layers.alignmentWireframe.position.set(
          offset * 1.35,
          offset * 0.45,
          offset * 0.7,
        );
        layers.alignmentWireframe.rotation.z = offset * 0.68;
        layers.alignmentWireframe.scale.setScalar(1 + offset * 0.16);
        layers.alignmentWireframe.children.forEach((child) => {
          const lineSeg = child as THREE.LineSegments;
          const lineMat = lineSeg.material as THREE.LineBasicMaterial;
          if (lineMat && typeof lineMat.opacity === 'number') {
            lineMat.opacity =
              s.currentAlign >= 0.94 && !s.reducedMotion
                ? 0.72 + Math.sin(t * 6.0) * 0.25
                : 0.85;
          }
        });
        assembly.root.rotation.x = THREE.MathUtils.lerp(
          assembly.root.rotation.x,
          -0.18 + s.pointerY * 0.08,
          dampFactor,
        );
        assembly.root.rotation.y = THREE.MathUtils.lerp(
          assembly.root.rotation.y,
          0.15 + s.pointerX * 0.14,
          dampFactor,
        );
        assembly.root.rotation.z = THREE.MathUtils.lerp(assembly.root.rotation.z, 0, dampFactor);
        assembly.root.position.y = 0;
      } else if (s.mode === 'scanning') {
        layers.alignmentWireframe.visible = false;
        layers.scanLaser.visible = true;
        if (!s.reducedMotion && s.scanningActive) {
          s.scanY += s.scanDir * dt * 1.5;
          if (s.scanY < -2.1) {
            s.scanY = -2.1;
            s.scanDir = 1;
          } else if (s.scanY > 2.1) {
            s.scanY = 2.1;
            s.scanDir = -1;
          }
        } else if (s.reducedMotion) {
          s.scanY = 0.25;
        }
        layers.scanLaser.position.y = s.scanY;
        const laserMat = layers.scanLaser.material as THREE.MeshBasicMaterial;
        laserMat.opacity =
          s.scanningActive && !s.reducedMotion
            ? 0.78 + Math.sin(t * 12.0) * 0.2
            : 0.85;

        layers.scanMarkers.forEach((m, idx) => {
          m.visible = true;
          const dist = Math.abs(m.position.y - s.scanY);
          const mat = m.material as THREE.MeshBasicMaterial;
          const isLit = dist < 0.45;
          mat.opacity = isLit ? 0.96 : 0.24;
          const targetScale =
            isLit && !s.reducedMotion
              ? 1.18 + Math.sin(t * 10.0 + idx) * 0.08
              : 1.0;
          m.scale.setScalar(THREE.MathUtils.lerp(m.scale.x, targetScale, dampFactor));
        });
        assembly.root.rotation.set(-0.15 + s.pointerY * 0.06, 0.12 + s.pointerX * 0.1, 0);
        assembly.root.position.y = 0;
      } else {
        // Hero or Compact interactive showcase
        const showHeroTelemetry = s.mode === 'hero' && !s.reducedMotion;
        layers.alignmentWireframe.visible = showHeroTelemetry;
        layers.alignmentWireframe.position.set(0, 0, ex * 0.35);
        layers.alignmentWireframe.rotation.z = 0;
        layers.alignmentWireframe.scale.setScalar(1.003);
        layers.alignmentWireframe.children.forEach((child) => {
          const lineSeg = child as THREE.LineSegments;
          const lineMat = lineSeg.material as THREE.LineBasicMaterial;
          if (lineMat && typeof lineMat.opacity === 'number') {
            lineMat.opacity = 0.08 + (0.5 + 0.5 * Math.sin(t * 1.9)) * 0.28;
          }
        });

        if (showHeroTelemetry) {
          layers.scanLaser.visible = true;
          const heroScanY = Math.sin(t * 1.15) * 1.9;
          layers.scanLaser.position.y = heroScanY;
          layers.scanLaser.position.z = 0.32 + ex * 0.5;
          const laserMat = layers.scanLaser.material as THREE.MeshBasicMaterial;
          laserMat.opacity = 0.48 + Math.sin(t * 8.0) * 0.14;
          layers.scanMarkers.forEach((m, idx) => {
            m.visible = true;
            const dist = Math.abs(m.position.y - heroScanY);
            const mat = m.material as THREE.MeshBasicMaterial;
            const isLit = dist < 0.42;
            mat.opacity = isLit ? 0.88 : 0.1;
            const targetScale = isLit ? 1.15 + Math.sin(t * 8.0 + idx) * 0.06 : 0.96;
            m.scale.setScalar(THREE.MathUtils.lerp(m.scale.x, targetScale, dampFactor));
          });
        } else {
          layers.scanLaser.visible = false;
          layers.scanMarkers.forEach((m) => {
            m.visible = false;
          });
        }

        if (!userInteracting) {
          if (!s.reducedMotion) {
            assembly.root.rotation.y += dt * 0.54;
            assembly.root.rotation.x = THREE.MathUtils.lerp(
              assembly.root.rotation.x,
              -0.3 + Math.sin(t * 0.95) * 0.14 + s.pointerY * 0.16,
              dampFactor,
            );
            assembly.root.rotation.z = THREE.MathUtils.lerp(
              assembly.root.rotation.z,
              Math.cos(t * 0.7) * 0.06,
              dampFactor,
            );
            assembly.root.position.y = Math.sin(t * 1.7) * 0.065;
          } else {
            assembly.root.rotation.set(-0.28, 0.42, 0);
            assembly.root.position.y = 0;
          }
        }
      }
    };

    const afterDraw = (cb: () => void) => {
      const gl = renderer.getContext() as WebGL2RenderingContext;
      const sync = gl.fenceSync?.(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
      gl.flush();
      if (!sync) {
        frameId = window.setTimeout(cb, 80);
        return;
      }
      const poll = () => {
        if (disposed) {
          gl.deleteSync(sync);
          return;
        }
        const status = gl.getSyncParameter(sync, gl.SYNC_STATUS);
        if (status === gl.UNSIGNALED) {
          frameId = window.setTimeout(poll, 5);
        } else {
          gl.deleteSync(sync);
          frameId = window.setTimeout(cb, 80);
        }
      };
      frameId = window.setTimeout(poll, 5);
    };

    const shouldAnimateContinuously = () => {
      const s = stateRef.current;
      if (s.reducedMotion) return false;
      if (s.mode === 'hero' || s.mode === 'compact') return true;
      if (s.mode === 'scanning' && s.scanningActive) return true;
      return (
        Math.abs(s.currentExplode - (s.mode === 'exploded' ? s.explodeProgress : 0)) >
          0.002 ||
        Math.abs(s.currentAlign - (s.mode === 'alignment' ? s.alignmentProgress : 1)) >
          0.002
      );
    };

    const requestRender = () => {
      if (disposed) return;
      if (renderBusy) {
        renderDirty = true;
        return;
      }
      renderBusy = true;
      frameId = window.requestAnimationFrame(() => {
        if (disposed) return;
        renderDirty = false;
        const now = performance.now();
        const dt = Math.min((now - lastTime) / 1000, 0.1);
        lastTime = now;

        applySceneTransforms(dt);
        controls.update();
        renderer.render(scene, camera);

        const done = () => {
          renderBusy = false;
          if (disposed) return;
          if (renderDirty || shouldAnimateContinuously()) {
            requestRender();
          }
        };

        if (isSoftwareGl) {
          afterDraw(done);
        } else {
          done();
        }
      });
    };

    requestRenderRef.current = requestRender;

    const onControlsStart = () => {
      userInteracting = true;
    };
    const onControlsEnd = () => {
      userInteracting = false;
      requestRender();
    };
    const onControlsChange = () => {
      requestRender();
    };
    controls.addEventListener('start', onControlsStart);
    controls.addEventListener('end', onControlsEnd);
    controls.addEventListener('change', onControlsChange);

    const onPointerMove = (e: PointerEvent) => {
      const rect = domEl.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return;
      stateRef.current.pointerX = ((e.clientX - rect.left) / rect.width - 0.5) * 2;
      stateRef.current.pointerY = ((e.clientY - rect.top) / rect.height - 0.5) * 2;
    };
    domEl.addEventListener('pointermove', onPointerMove);

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.max(entry.contentRect.width, 280);
        const h = Math.max(entry.contentRect.height, 200);
        const aspect = w / h;
        camera.aspect = aspect;
        camera.fov =
          aspect < 1.1
            ? Math.min(52, Math.round(36 / Math.max(aspect, 0.72)))
            : 36;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h);
        requestRender();
      }
    });
    ro.observe(container);

    // Initial render
    requestRender();

    return () => {
      disposed = true;
      window.cancelAnimationFrame(frameId);
      window.clearTimeout(frameId);
      ro.disconnect();
      domEl.removeEventListener('pointermove', onPointerMove);
      domEl.removeEventListener('webglcontextlost', onContextLost);
      controls.removeEventListener('start', onControlsStart);
      controls.removeEventListener('end', onControlsEnd);
      controls.removeEventListener('change', onControlsChange);
      controls.dispose();
      assembly.dispose();
      envTarget.dispose();
      renderer.dispose();
      if (domEl.parentNode === container) {
        container.removeChild(domEl);
      }
    };
  }, [mode]);

  if (webglFailed) {
    return (
      <div
        className={`flex flex-col items-center justify-center rounded-lg border border-[#DCE3E8] bg-[#E9EFF2] p-6 text-center ${className}`}
        role="img"
        aria-label={ariaLabel}
      >
        <div className="h-24 w-24 rounded-full border-4 border-[#8495A5] border-dashed flex items-center justify-center mb-3">
          <div className="h-10 w-10 rounded-full border-2 border-[#087E8B]" />
        </div>
        <p className="text-sm font-medium text-[#17232D]">
          3D WebGL Preview Unavailable
        </p>
        <p className="mt-1 text-xs text-[#647586]">
          Circular machined housing · 19 peripheral holes · 3 pocket holes · central bore
        </p>
      </div>
    );
  }

  return (
    <div
      ref={mountRef}
      data-testid={`flange-3d-${mode}`}
      data-mode={mode}
      role="img"
      aria-label={ariaLabel}
      className={`relative w-full h-full overflow-hidden ${className}`}
    />
  );
};
