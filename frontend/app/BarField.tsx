"use client";

import { Canvas, useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";

/**
 * The result, as geometry.
 *
 * For a product about seeing your own numbers, the chart is the subject rather
 * than an ornament beside it — so it is the 3D object on the page. Each bar is
 * one computed row. Heights are normalised against the largest value, so the
 * shape carries the comparison and the axis labels carry the magnitude.
 *
 * Bars grow from zero once when a result arrives. That is the only motion: it
 * marks that a computation finished, which is information, not decoration.
 */

export interface Bar {
  label: string;
  value: number;
}

function Bars({ bars }: { bars: Bar[] }) {
  const group = useRef<THREE.Group>(null);
  const mesh = useRef<THREE.InstancedMesh>(null);
  const grown = useRef(0);
  const dummy = useMemo(() => new THREE.Object3D(), []);
  const colour = useMemo(() => new THREE.Color("#F2A03D"), []);
  const trailing = useMemo(() => new THREE.Color("#6B4A1E"), []);

  const max = useMemo(() => Math.max(...bars.map((b) => Math.abs(b.value)), 1), [bars]);

  // Re-grow whenever a new result replaces the last one.
  useEffect(() => {
    grown.current = 0;
  }, [bars]);

  const count = bars.length;
  const spacing = 1.05;
  const width = (count - 1) * spacing;

  useFrame((state, delta) => {
    if (!mesh.current) return;
    grown.current = Math.min(1, grown.current + delta * 1.7);
    const eased = 1 - Math.pow(1 - grown.current, 3);

    for (let i = 0; i < count; i++) {
      const target = (Math.abs(bars[i].value) / max) * 3.4 + 0.06;
      const h = target * eased;
      dummy.position.set(-width / 2 + i * spacing, h / 2 - 1.6, 0);
      dummy.scale.set(0.72, Math.max(h, 0.001), 0.72);
      dummy.updateMatrix();
      mesh.current.setMatrixAt(i, dummy.matrix);
      // The leading value is the answer; the rest are context.
      mesh.current.setColorAt(i, i === 0 ? colour : trailing);
    }
    mesh.current.instanceMatrix.needsUpdate = true;
    if (mesh.current.instanceColor) mesh.current.instanceColor.needsUpdate = true;

    if (group.current) {
      const t = state.clock.elapsedTime;
      group.current.rotation.y = -0.42 + Math.sin(t * 0.22) * 0.06;
      group.current.rotation.x = 0.16;
    }
  });

  return (
    <group ref={group}>
      <instancedMesh ref={mesh} args={[undefined, undefined, Math.max(count, 1)]}>
        <boxGeometry args={[1, 1, 1]} />
        <meshBasicMaterial toneMapped={false} />
      </instancedMesh>
      {/* Ground line, so the bars read as standing on something */}
      <lineSegments position={[0, -1.6, 0]}>
        <edgesGeometry args={[new THREE.PlaneGeometry(width + 1.4, 0.001)]} />
        <lineBasicMaterial color="#2A3444" />
      </lineSegments>
    </group>
  );
}

export function BarField({ bars }: { bars: Bar[] }) {
  const [enabled, setEnabled] = useState(true);

  useEffect(() => {
    setEnabled(!window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }, []);

  if (!bars.length) return null;

  // Reduced motion still gets the comparison, just without the growth.
  if (!enabled) {
    const max = Math.max(...bars.map((b) => Math.abs(b.value)), 1);
    return (
      <ul className="flex h-full items-end gap-2 px-4 pb-6" aria-hidden="true">
        {bars.map((b, i) => (
          <li
            key={b.label}
            className="flex-1 rounded-t"
            style={{
              height: `${(Math.abs(b.value) / max) * 100}%`,
              background: i === 0 ? "var(--signal)" : "#6B4A1E",
            }}
          />
        ))}
      </ul>
    );
  }

  return (
    <div className="absolute inset-0" aria-hidden="true">
      <Canvas camera={{ position: [0, 1.1, 7.2], fov: 42 }} gl={{ alpha: true, antialias: true }} dpr={[1, 1.75]}>
        <Bars bars={bars} />
      </Canvas>
    </div>
  );
}
