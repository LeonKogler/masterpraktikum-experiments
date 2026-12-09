// The E0 test room (E0/experiments/tasks/test_room/task.json), ported to the platform.
// Not a benchmark task: a plain scene to test the platform, the action format and the
// agent interface. The seed changes nothing here.

import * as THREE from "three";
import { Player } from "../../platform/player.ts";
import { type TaskSpec, type TaskWorld } from "../../platform/task.ts";

const ROOM = { sizeX: 8.0, sizeZ: 8.0, height: 3.0, wall: "#ffffff", ceiling: "#ffffff", floor: "#f0f0f0", edge: "#c9c9c9" };
const GOAL = { x: 2.0, z: -2.0, size: 1.6, color: "#2f9e44" };
const START = { x: -2.5, z: 2.5, yaw: -30.0, pitch: 0.0 };

function buildScene(): THREE.Scene {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#ffffff");
  const mat = (c: string) => new THREE.MeshLambertMaterial({ color: c, side: THREE.BackSide });
  // box faces: +x, -x, +y (ceiling), -y (floor), +z, -z
  const box = new THREE.Mesh(new THREE.BoxGeometry(ROOM.sizeX, ROOM.height, ROOM.sizeZ), [
    mat(ROOM.wall), mat(ROOM.wall), mat(ROOM.ceiling), mat(ROOM.floor), mat(ROOM.wall), mat(ROOM.wall),
  ]);
  box.position.y = ROOM.height / 2;
  scene.add(box);
  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.BoxGeometry(ROOM.sizeX, ROOM.height, ROOM.sizeZ)),
    new THREE.LineBasicMaterial({ color: ROOM.edge }),
  );
  edges.position.y = ROOM.height / 2;
  scene.add(edges);
  const field = new THREE.Mesh(new THREE.PlaneGeometry(GOAL.size, GOAL.size), new THREE.MeshLambertMaterial({ color: GOAL.color }));
  field.rotation.x = -Math.PI / 2;
  field.position.set(GOAL.x, 0.005, GOAL.z);
  scene.add(field);
  // bright, even light as in E0: the faces differ a little in brightness, so walls, floor and
  // ceiling stay distinguishable
  scene.add(new THREE.HemisphereLight(0xffffff, 0xe8e8e8, 2.4));
  const sun = new THREE.DirectionalLight(0xffffff, 0.9);
  sun.position.set(3, 5, 2);
  scene.add(sun);
  return scene;
}

const testRoom: TaskSpec = {
  id: "test_room",
  title: "Test room (E0)",
  category: "test",
  sentence: "Walk onto the green field on the floor.",
  description:
    "The stand-in scene from E0: a white 8 x 8 m room with a green square on the floor. " +
    "Used to test the platform, not part of the benchmark.",
  keys: { w: "move forward", s: "move backward", a: "move left", d: "move right" },
  timeLimitS: 30,
  hidden: true,

  create(_seed: number): TaskWorld {
    const scene = buildScene();
    const player = new Player({ x: START.x, z: START.z, yaw: START.yaw, pitch: START.pitch, eyeHeight: 1.6, speed: 2.0, radius: 0.3 });
    const r = player.radius;
    const clamp = (x: number, z: number): [number, number] => [
      Math.max(-ROOM.sizeX / 2 + r, Math.min(ROOM.sizeX / 2 - r, x)),
      Math.max(-ROOM.sizeZ / 2 + r, Math.min(ROOM.sizeZ / 2 - r, z)),
    ];
    const inGoal = () => Math.abs(player.x - GOAL.x) <= GOAL.size / 2 && Math.abs(player.z - GOAL.z) <= GOAL.size / 2;
    const dist = () => {
      const dx = Math.max(Math.abs(player.x - GOAL.x) - GOAL.size / 2, 0);
      const dz = Math.max(Math.abs(player.z - GOAL.z) - GOAL.size / 2, 0);
      return Math.hypot(dx, dz);
    };

    return {
      scene,
      step: (input) => player.step(input, clamp),
      camera: () => player.pose(),
      outcome: () => (inGoal() ? "success" : "running"),
      state: () => ({
        x: player.x,
        z: player.z,
        yaw: player.yaw,
        pitch: player.pitch,
        in_goal: inGoal(),
        dist_to_goal_m: Math.round(dist() * 1000) / 1000,
      }),
    };
  },
};

export default testRoom;
