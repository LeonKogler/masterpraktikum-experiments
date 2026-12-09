// Renders a task world from the first-person camera at the fixed frame size, both for the
// live view and for the frames sent to agents. Browser only (WebGL).

import * as THREE from "three";
import { FRAME_HEIGHT, FRAME_WIDTH, VERTICAL_FOV_DEG } from "./constants.ts";
import { type TaskWorld } from "./task.ts";

const DEG = Math.PI / 180;

export class FrameRenderer {
  readonly canvas: HTMLCanvasElement;
  private renderer: THREE.WebGLRenderer;
  private camera: THREE.PerspectiveCamera;

  constructor() {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(FRAME_WIDTH, FRAME_HEIGHT, false);
    this.canvas = this.renderer.domElement;
    this.camera = new THREE.PerspectiveCamera(VERTICAL_FOV_DEG, FRAME_WIDTH / FRAME_HEIGHT, 0.05, 200);
    this.camera.rotation.order = "YXZ";
  }

  render(world: TaskWorld): void {
    const p = world.camera();
    this.camera.position.set(p.x, p.y, p.z);
    this.camera.rotation.y = -p.yaw * DEG;
    this.camera.rotation.x = p.pitch * DEG;
    this.renderer.render(world.scene, this.camera);
  }

  /** Render now and return the frame as base64 PNG (no "data:" prefix). */
  capturePng(world: TaskWorld): string {
    this.render(world);
    return this.canvas.toDataURL("image/png").slice("data:image/png;base64,".length);
  }

  dispose(): void {
    this.renderer.dispose();
  }
}
