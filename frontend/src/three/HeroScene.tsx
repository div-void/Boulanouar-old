import { Canvas, useFrame } from "@react-three/fiber";
import { Float, PerspectiveCamera } from "@react-three/drei";
import { useRef } from "react";
import type { Group } from "three";

function AcademicForms() {
  const ref = useRef<Group>(null);
  useFrame(({ pointer, clock }) => {
    if (!ref.current) return;
    // Gentle idle sway blended with subtle pointer parallax.
    const idle = Math.sin(clock.elapsedTime * 0.35) * 0.08;
    ref.current.rotation.y = idle + pointer.x * 0.25;
    ref.current.rotation.x = Math.sin(clock.elapsedTime * 0.22) * 0.03 + pointer.y * 0.12;
  });
  return (
    <group ref={ref}>
      <Float speed={1.2} rotationIntensity={0.15} floatIntensity={0.5}>
        <mesh position={[-1.4, 0.2, 0]}>
          <boxGeometry args={[0.12, 1.4, 1.4]} />
          <meshStandardMaterial color="#c79a3b" roughness={0.45} metalness={0.25} />
        </mesh>
        <mesh position={[0, 0, -0.2]}>
          <torusGeometry args={[0.85, 0.018, 12, 80]} />
          <meshStandardMaterial color="#0f3d37" roughness={0.35} />
        </mesh>
        <mesh position={[1.1, -0.2, 0.1]}>
          <octahedronGeometry args={[0.42, 0]} />
          <meshStandardMaterial color="#b95c3b" roughness={0.55} />
        </mesh>
      </Float>
    </group>
  );
}

/** Very slow camera drift for a premium, alive feel — no user control needed. */
function CameraDrift() {
  useFrame(({ camera, clock }) => {
    const t = clock.elapsedTime;
    camera.position.x = Math.sin(t * 0.18) * 0.14;
    camera.position.y = Math.sin(t * 0.13) * 0.08;
    camera.lookAt(0, 0, 0);
  });
  return null;
}

export function HeroScene() {
  return (
    <Canvas dpr={[1, 1.5]} shadows={false} gl={{ antialias: true, powerPreference: "high-performance" }}>
      <PerspectiveCamera makeDefault position={[0, 0, 4]} fov={45} />
      <ambientLight intensity={0.9} />
      <directionalLight position={[4, 4, 4]} intensity={1.2} />
      <AcademicForms />
      <CameraDrift />
    </Canvas>
  );
}
