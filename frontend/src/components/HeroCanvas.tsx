import { useEffect, useRef } from "react";
import * as THREE from "three";

/**
 * Restrained WebGL atmospheric yield-surface backdrop for the hero band.
 * Disposes geometry, materials, and WebGLRenderer cleanly on unmount and honors prefers-reduced-motion.
 */
export function HeroCanvas() {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    let renderer: THREE.WebGLRenderer | null = null;

    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "low-power" });
    } catch {
      return;
    }

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(44, container.clientWidth / Math.max(container.clientHeight, 1), 0.1, 100);
    camera.position.set(0, 2.2, 8.2);
    camera.lookAt(0, 0.3, 0);

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.setClearColor(0x000000, 0);
    container.appendChild(renderer.domElement);

    // Architectural financial yield surface wireframe
    const planeGeo = new THREE.PlaneGeometry(20, 11, 46, 26);
    planeGeo.rotateX(-Math.PI / 2.35);
    const posAttr = planeGeo.attributes.position as THREE.BufferAttribute;
    const baseY = new Float32Array(posAttr.count);
    for (let i = 0; i < posAttr.count; i++) {
      const x = posAttr.getX(i);
      const z = posAttr.getZ(i);
      const wave = Math.sin(x * 0.42) * 0.42 + Math.cos(z * 0.55) * 0.28;
      posAttr.setY(i, wave - 0.65);
      baseY[i] = wave - 0.65;
    }
    posAttr.needsUpdate = true;

    const wireMat = new THREE.MeshBasicMaterial({
      color: 0xaecbff,
      wireframe: true,
      transparent: true,
      opacity: 0.13,
    });
    const surfaceMesh = new THREE.Mesh(planeGeo, wireMat);
    scene.add(surfaceMesh);

    // Subtle luminous particle points along grid crests
    const dotMat = new THREE.PointsMaterial({
      color: 0xdbeafe,
      size: 0.055,
      transparent: true,
      opacity: 0.38,
    });
    const dotPoints = new THREE.Points(planeGeo, dotMat);
    scene.add(dotPoints);

    let pointerX = 0;
    let pointerY = 0;
    const onPointerMove = (e: PointerEvent) => {
      const rect = container.getBoundingClientRect();
      pointerX = ((e.clientX - rect.left) / Math.max(rect.width, 1) - 0.5) * 0.55;
      pointerY = ((e.clientY - rect.top) / Math.max(rect.height, 1) - 0.5) * 0.32;
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });

    const onResize = () => {
      if (!renderer || !container) return;
      const w = container.clientWidth;
      const h = Math.max(container.clientHeight, 1);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    const resizeObs = new ResizeObserver(onResize);
    resizeObs.observe(container);

    let rafId = 0;
    const startTime = performance.now();
    let inView = true;

    const shouldAnimate = () => !reduceMotion && inView && !document.hidden;

    const renderFrame = (now: number) => {
      rafId = 0;
      const t = (now - startTime) * 0.00055;
      if (!reduceMotion) {
        for (let i = 0; i < posAttr.count; i++) {
          const x = posAttr.getX(i);
          const z = posAttr.getZ(i);
          posAttr.setY(i, baseY[i] + Math.sin(x * 0.48 + t) * 0.16 + Math.cos(z * 0.6 + t * 0.8) * 0.12);
        }
        posAttr.needsUpdate = true;
      }
      camera.position.x += (pointerX - camera.position.x) * 0.04;
      camera.position.y += (2.2 - pointerY - camera.position.y) * 0.04;
      camera.lookAt(0, 0.2, 0);
      renderer?.render(scene, camera);
      if (shouldAnimate()) {
        rafId = requestAnimationFrame(renderFrame);
      }
    };

    const syncLoop = () => {
      if (shouldAnimate()) {
        if (!rafId) rafId = requestAnimationFrame(renderFrame);
      } else if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
    };

    const viewObs = new IntersectionObserver(
      (entries) => {
        inView = entries[0]?.isIntersecting ?? true;
        syncLoop();
      },
      { threshold: 0.02 }
    );
    viewObs.observe(container);

    const onVisibilityChange = () => syncLoop();
    document.addEventListener("visibilitychange", onVisibilityChange);

    if (reduceMotion) {
      renderFrame(startTime);
    } else {
      syncLoop();
    }

    return () => {
      cancelAnimationFrame(rafId);
      resizeObs.disconnect();
      viewObs.disconnect();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("pointermove", onPointerMove);
      planeGeo.dispose();
      wireMat.dispose();
      dotMat.dispose();
      if (renderer) {
        renderer.dispose();
        renderer.domElement.remove();
      }
    };
  }, []);

  return <div ref={containerRef} className="bs-hero-canvas" aria-hidden="true" />;
}
