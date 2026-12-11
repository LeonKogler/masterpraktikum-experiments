// Keyboard and mouse -> TickInput, for human players. The human uses the same keys as the
// agent (only the task's keys count) and turns the view with the mouse (pointer lock) or the
// arrow keys; turns are summed between two ticks and applied at the next tick, as an
// agent's turn would be.

import { TICK_HZ } from "../platform/constants.ts";
import { type InputSource, type TickInput } from "../platform/input.ts";

export interface HumanInputOptions {
  /** Degrees of view turn per pixel of mouse movement. */
  mouseDegPerPx: number;
  /** Degrees per second while an arrow key is held. */
  arrowDegPerS: number;
}

/** Physical key (KeyboardEvent.code) -> key name used by tasks. Physical codes keep WASD in
 *  place on every keyboard layout. */
function keyName(code: string): string | null {
  if (code.startsWith("Key")) return code.slice(3).toLowerCase();
  if (code.startsWith("Digit")) return code.slice(5);
  if (code === "Space") return "space";
  if (code === "ShiftLeft" || code === "ShiftRight") return "shift";
  return null;
}

const ARROWS = new Set(["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"]);

export class HumanInput implements InputSource {
  private held = new Set<string>();
  private pressed = new Set<string>();
  private arrows = new Set<string>();
  private yaw = 0;
  private pitch = 0;
  private readonly keys: Set<string>;
  private readonly target: HTMLElement;
  private readonly opts: HumanInputOptions;

  constructor(target: HTMLElement, taskKeys: Iterable<string>, opts: HumanInputOptions) {
    this.target = target;
    this.keys = new Set(taskKeys);
    this.opts = opts;
    window.addEventListener("keydown", this.onKeyDown);
    window.addEventListener("keyup", this.onKeyUp);
    window.addEventListener("blur", this.releaseAll);
    document.addEventListener("mousemove", this.onMouse);
  }

  next(_tick: number): TickInput {
    const rate = this.opts.arrowDegPerS / TICK_HZ;
    if (this.arrows.has("ArrowLeft")) this.yaw -= rate;
    if (this.arrows.has("ArrowRight")) this.yaw += rate;
    if (this.arrows.has("ArrowUp")) this.pitch += rate;
    if (this.arrows.has("ArrowDown")) this.pitch -= rate;
    const out: TickInput = { keys: new Set(this.held), yaw: this.yaw, pitch: this.pitch, pressed: this.pressed };
    this.yaw = 0;
    this.pitch = 0;
    this.pressed = new Set();
    return out;
  }

  /** Forget turns and keys collected so far (e.g. mouse moved during the countdown). */
  flush(): void {
    this.yaw = 0;
    this.pitch = 0;
    this.releaseAll();
  }

  dispose(): void {
    window.removeEventListener("keydown", this.onKeyDown);
    window.removeEventListener("keyup", this.onKeyUp);
    window.removeEventListener("blur", this.releaseAll);
    document.removeEventListener("mousemove", this.onMouse);
    this.releaseAll();
  }

  private onKeyDown = (e: KeyboardEvent): void => {
    if (ARROWS.has(e.code)) {
      this.arrows.add(e.code);
      e.preventDefault();
      return;
    }
    const k = keyName(e.code);
    if (k && this.keys.has(k)) {
      this.held.add(k);
      if (!e.repeat) this.pressed.add(k);   // a key-down presses once; auto-repeat does not
      e.preventDefault();
    }
  };

  private onKeyUp = (e: KeyboardEvent): void => {
    this.arrows.delete(e.code);
    const k = keyName(e.code);
    if (k) this.held.delete(k);
  };

  private onMouse = (e: MouseEvent): void => {
    if (document.pointerLockElement !== this.target) return;
    this.yaw += e.movementX * this.opts.mouseDegPerPx;
    this.pitch -= e.movementY * this.opts.mouseDegPerPx;
  };

  private releaseAll = (): void => {
    this.held.clear();
    this.pressed.clear();
    this.arrows.clear();
  };
}
