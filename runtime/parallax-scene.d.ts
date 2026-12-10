export interface ParallaxSceneAttributes {
  /** URL of scene.json produced by `wps.py export`. Asset URLs resolve relative to it. */
  src?: string;
  /** Force a renderer; defaults to the mode export recommended for the scene's structure.
   *  hybrid = connected surface through the depth map + detached layers as cards. */
  mode?: "layers" | "depth" | "hybrid" | "frames";
  /** Space-separated: pointer, tilt, scroll, drag. Default "pointer tilt". */
  inputs?: string;
  /** Parallax amount as a fraction of the scene width per unit of input. Default 0.03. */
  strength?: number | string;
  /** Max 3D tilt of the whole stage in degrees (card effect). Default 0. */
  tilt3d?: number | string;
  /** With tilt3d: how far (px) near layers lift off the card in 3D. Default 60. */
  popout?: number | string;
  /** Scroll-driven zoom of near layers. Default 0. */
  dolly?: number | string;
  /** "cover" fills the element like object-fit: cover; otherwise the element takes the scene's aspect ratio. */
  fit?: "cover";
  /** "element" measures the pointer inside the element; default is the whole viewport. */
  "pointer-scope"?: "element";
  /** Accessible description. Without it the scene is decorative (aria-hidden). */
  alt?: string;
  /** Fetch the poster with high priority (above-the-fold hero / LCP). */
  priority?: boolean;
  loading?: "eager" | "lazy";
  /** Depth-mode focus plane 0..1 (0 = far). */
  focus?: number | string;
  /** Idle float of layers with `motion` stops 5 s after the last input (WCAG 2.2.2). "loop" keeps it
   *  running: then render a visible pause control that calls pause(). */
  idle?: "loop";
}

/** Exposed on the host while running: --ps-x, --ps-y (-1..1, smoothed pointer) for CSS glare/shadows.
 *  Children are a fallback (e.g. a server-rendered poster <img>) shown until the attribute data-live appears. */

export declare class ParallaxScene extends HTMLElement {
  /** Set a scene object directly instead of the src attribute. */
  scene: object;
  pause(): void;
  play(): void;
}

export declare function requestTiltPermission(): Promise<"granted" | "denied" | "default">;

declare global {
  interface HTMLElementTagNameMap {
    "parallax-scene": ParallaxScene;
  }
}
