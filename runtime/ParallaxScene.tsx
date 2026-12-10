"use client";

// React / Next.js wrapper for <parallax-scene>. The element registers on the client only,
// so server rendering emits the tag and the browser upgrades it after hydration.
import { useEffect, type CSSProperties, type ReactNode } from "react";
import type { ParallaxSceneAttributes } from "./parallax-scene";

declare module "react" {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace JSX {
    interface IntrinsicElements {
      "parallax-scene": ParallaxSceneAttributes & { class?: string; style?: CSSProperties; children?: ReactNode };
    }
  }
}

export type ParallaxSceneProps = ParallaxSceneAttributes & {
  className?: string;
  style?: CSSProperties;
  /** Server-rendered fallback, typically the poster <img>: it is the LCP image and the no-JS view. */
  children?: ReactNode;
};

export function ParallaxScene({ className, priority, children, ...props }: ParallaxSceneProps) {
  useEffect(() => {
    void import("./parallax-scene.js");
  }, []);
  return (
    <parallax-scene class={className} {...(priority ? { priority: true } : {})} {...props}>
      {children}
    </parallax-scene>
  );
}
