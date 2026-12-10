# From design_context.json to a style block

`analyze` collects facts; turning them into a style is the agent's judgement. Work through these in order.

1. **Existing design docs win.** Read every path in `design_docs` (DESIGN.md, brand guides). If one sets an
   illustration style, copy its wording into `style.brief`.
2. **Imagery.** Open each `refs/style_*.png`. If the site already has illustrations, the new assets must
   look like the same illustrator made them: name the medium, line weight, shading model and texture you
   see. Pass the strongest two or three as `style.refs`. Photos as refs push the model to photorealism;
   pass them only for photographic sites.
3. **Palette.** Take `key_colors`: primary/accent for the subject, background/muted for the atmosphere.
   Put the hexes in `style.palette` and `refs/palette.png` in `style.palette_ref`. A plate that sits under
   text needs calm, low-contrast areas in the background colour family.
4. **Dark mode.** When `dark_mode` is true and the scene sits on a themed surface, plan two exports from one
   decomposition: generate the dark plate as a separate `image` job from the light one ("the same scene at
   night, same composition"), or pick a palette that works on both. Ask the user which.
5. **Shape language.** `radius` and the fonts hint at character: large radius and rounded fonts suggest
   soft rounded forms; sharp radius and grotesk fonts suggest crisp geometric forms.
6. **Motion budget.** `motion_libs` shows what the site already animates with. A site on Motion or GSAP
   accepts richer movement; a plain docs site wants `strength` 0.02 and no idle motion.
7. **Where files go.** `profile.public_dir` / `suggested_asset_dir` for exports,
   `suggested_runtime_dir` for the runtime; React projects get the `ParallaxScene.tsx` wrapper.

A good `style.brief` is one paragraph a designer would sign: "Flat editorial vector with subtle grain,
2 px dark ink outlines, soft cel shading from the upper left, calm pre-dawn mood, generous negative space,
teal #0f766e and paper #fafaf7 dominant with a warm #f59e0b accent; no gradients, no gloss, no text."
