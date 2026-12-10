# Asset formats and budgets

| Asset | Format | Why |
|---|---|---|
| Plate, painterly or photographic layers | AVIF + WebP, responsive widths | 4:4:4 AVIF keeps edges clean; WebP as the fallback (no PNG shipped) |
| Flat element, icon, badge | SVG when the trace is faithful, else AVIF/WebP | crisp at any size, tiny, themable |
| Depth map | 8-bit grey PNG, max 1024 px wide | WebGL needs lossless; depth needs no detail |
| Poster | AVIF + WebP + 24 px WebP data URI | instant first paint, LCP candidate, no-JS fallback |
| Masters | PNG in the task folder | regenerate exports any time |

## What export does to every layer

1. Clears trace alpha below 16 (models leave near-invisible pixels that bloat the box).
2. Trims to the content box plus 8 px and records the box as fractions of the canvas, so the runtime
   places it exactly and the browser downloads only real pixels.
3. Bleeds edge colours into transparent pixels; resampling and lossy codecs then never pull dark or white
   fringes into the edge (the classic cut-out halo).
4. Encodes AVIF (quality 72, 4:4:4) and WebP (quality 90, lossless alpha) at the canvas breakpoints
   640/1280/1920/2560/3840 scaled by the box width, plus the native width.

## SVG decision

`vector: auto` traces only when the element needs at most 24 colours to cover 97% of its pixels. Before
tracing, every pixel snaps to the element's own flat colours (medians of its dominant colours, so brand
hexes survive exactly) and a mode filter removes anti-aliasing slivers; then the SVG is rendered back and
kept only when alpha IoU >= 0.985 and colour error <= 6/255. `svgo` minifies
when Node is available. Painterly elements stay raster; forcing `svg` on them gives blotchy shapes.

## Budgets

- Above-the-fold hero: poster under 150 KB at 1280 px; all layers at the chosen width under ~600 KB.
- Section scenes: lazy (`loading="lazy"`), under ~400 KB.
- Elements: under 40 KB each raster, under 15 KB SVG.

`export` reports `total_kb` for every width together; the browser downloads one width per layer.
