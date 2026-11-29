# Layered background method: numbers, code and checks

The values of one build: a view of 1920x1080, a world 3840 px wide, six layers and eight foreground pieces. The
first build passed 58 of 58 measured rows. Three more rules came later from faults seen on the screen (rules 10
to 12 below). Another scene needs its own layer table. The steps and the limits carry over.

## Contents

1. Sizes and movement
2. A layer table that passed
3. Prompt structure
4. Environment for the CPU steps
5. Code for the cut, the fill and the foreground
6. The order of the grade
7. Measured checks
8. The record

## 1. Sizes and movement

| Thing | Value in the build | Rule |
|---|---|---|
| Master | 3840x1152 | world width by view height plus 36 px above and below, against a camera offset of at most 12 px |
| Layer width | 2061, 2176, 2407, 2791, 3290 px for factors 0.04 to 0.68 | `ceil(view_w * (1 + f)) + 64` for a world twice as wide as the view. In general `view_w + f * (world_w - view_w) + 64`. Only the first form was built. |
| Nearest layer | 3904 px | master width plus a mirrored strip of 32 px at each end |
| Texture side | at most 4096 px | the build's limit for one texture |
| Position | whole pixels | layer root x = `round(c * (1 - f))` for camera centre `c`. The layer's picture sits at `round(view_w * f - W / 2)` inside it. One rounding rule for every layer. |
| Reach | 420 px | how far a pan can uncover a layer behind the edge of a nearer one. In the build: `960 * (1 - 0.68)` rounded up, plus slack, and one value for every layer |

At the middle of the camera's travel every layer shows its centre column at the centre of the screen.

## 2. A layer table that passed

Each farther layer is about 8 to 10 L* lighter and about 8 degrees cooler in hue. It is 0.05 less saturated, and
its range is about 3 L* narrower. Bake the grade and the blur into the layer's file.

| Layer | Factor | Mean L* (within 4) | L* p5 to p95 | Hue windows (degrees) | Max HSV saturation | Blur sigma (px) |
|---|---|---|---|---|---|---|
| 0, farthest | 0.04 | 58 | 45 to 75 | 170 to 200 | 0.25 | 6 |
| 1 | 0.10 | 48 | 34 to 66 | 175 to 205 | 0.30 | 4 |
| 2 | 0.22 | 38 | 24 to 56 | 180 to 215, 20 to 35 | 0.35 | 2.5 |
| 3 | 0.42 | 29 | 15 to 46 | 15 to 35, 140 to 160 | 0.40 | 1.5 |
| 4 | 0.68 | 21 | 8 to 38 | 15 to 35, 140 to 160, 180 to 210 | 0.45 | 0.75 |
| 5, play plane backing | 1.00 | 15 | 4 to 32 | 15 to 35, 140 to 160 | 0.50 | 0 |
| Foreground silhouettes | 1.30 | at most 6 | 0 to 10 | any, near black | none | 2 |

The hue windows belong to that scene: a dark cave with teal mist, wood and moss. Mist sheets, light shafts and
dust sat between the layers at their own factors (0.07, 0.16, 0.32, 0.85, 1.15). The engine drew them. No
picture held them.

## 3. Prompt structure

Master picture, five parts in one prompt. The subject words are the product's own. These phrases carried the
look:

    [subject]  <the place>, seen side-on at eye level, a wide empty <space>
    [layout]   dark <walls> frame the far left and far right edges; the centre opens deep between <shapes>;
               layered silhouettes in depth: far pale misty <shapes>, middle <shapes>, near dark <shapes>;
               the space is empty, uninhabited and quiet
    [light]    <cool colour> mist in the distance, soft pale shafts of light from <above>
    [style]    hand-painted 2D game background, soft gouache, flat layered shapes, strong atmospheric
               perspective: far = pale, low contrast, cool; near = <dark colours>; muted, desaturated colour;
               no line work, no writing
    [frame]    straight vertical lines, level horizon, wide panoramic composition

Foreground piece, one job for each piece, as it ran:

    a near-black solid silhouette of {what}, along the {edge} edge of the picture; the rest of the picture is an
    empty, plain, flat pale grey-white background; hand-painted soft gouache, flat shape, no line work,
    no writing, uninhabited

`{edge}` is `top` for a piece that hangs and `bottom` for a piece that rises.

## 4. Environment for the CPU steps

    numpy  pillow  opencv-python-headless  transformers  safetensors
    torch from the CPU wheel index (https://download.pytorch.org/whl/cpu)

Run the depth step with `CUDA_VISIBLE_DEVICES=` (empty) and `HF_HUB_DISABLE_IMPLICIT_TOKEN=1`. The depth model
was `depth-anything/Depth-Anything-V2-Small-hf`. It is public and needs no login. Load safetensors weights only.

## 5. Code for the cut, the fill and the foreground

Depth, larger means nearer:

    proc = AutoImageProcessor.from_pretrained(MODEL)
    model = AutoModelForDepthEstimation.from_pretrained(MODEL, use_safetensors=True).to("cpu").eval()
    with torch.no_grad():
        out = model(**proc(images=image, return_tensors="pt")).predicted_depth
    depth = torch.nn.functional.interpolate(out[None], size=(h, w), mode="bicubic", align_corners=False)[0, 0].numpy()

Groups by quantile, one for each layer (0 far, `LAYERS - 1` near). The build ran with `LAYERS = 6`:

    d = cv2.GaussianBlur(depth, (0, 0), 3)
    edges = np.quantile(d, [i / LAYERS for i in range(1, LAYERS)])
    lab = np.digitize(d, edges).astype(np.uint8)
    for _ in range(2):
        lab = cv2.medianBlur(lab, 21)

Coverage and alpha of layer `k`. A middle layer holds its own group plus the nearer pixels within reach:

    own, nearer = lab == k, lab > k
    if k == 0:               cover = np.ones_like(own)
    elif k == LAYERS - 1:    cover = own
    else:
        dist = cv2.distanceTransform((~own).astype(np.uint8), cv2.DIST_L2, 5)
        cover = own | (nearer & (dist <= REACH))
    mask = cover & (lab >= k)
    m = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(np.float32)
    alpha = np.clip(cv2.GaussianBlur(m, (13, 13), 0), 0.0, 1.0)

Fill of what a layer lacks, at half size, with a cross-fade of `SEAM_PX = 25` into the original pixels:

    small = cv2.resize((rgb * 255).astype(np.uint8), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    hole = cv2.resize((~own).astype(np.uint8) * 255, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST)
    hole = cv2.dilate(hole, np.ones((5, 5), np.uint8))
    filled = cv2.inpaint(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), hole, 5, cv2.INPAINT_TELEA)
    big = cv2.resize(cv2.cvtColor(filled, cv2.COLOR_BGR2RGB), (w, h), interpolation=cv2.INTER_CUBIC) / 255.0
    inner = cv2.erode(own.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (SEAM_PX, SEAM_PX)))
    keep = np.clip(cv2.GaussianBlur(inner.astype(np.float32), (0, 0), SEAM_PX / 2.0), 0.0, 1.0)[..., None]
    layer_rgb = keep * rgb + (1.0 - keep) * big

Save straight alpha. The colour under zero alpha comes from the fill, so no fringe shows.

Foreground piece from a picture on a pale ground:

    thr, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    alpha = np.clip((thr + 18 - gray.astype(np.float32)) / 36.0, 0.0, 1.0)
    alpha = np.where(gray < thr - 18, 1.0, alpha)

Then:

1. Crop the rows that hold the shape, and scale them to the piece's size.
2. Blur the alpha with sigma 2. Set every colour pixel to the darkest colour of the palette.
3. Multiply the alpha by an envelope. The envelope is 1 in the middle and falls to 0 over the outer 30% of the
   width at each end. The last 6 columns at each end are empty.
4. Bend the envelope's depth with smooth noise, by up to 14% of the height. The outline then reads as growth
   and not as a cut.

Corner repair of the nearest layer, before the grade:

1. Take a box 112 px wide at each bottom corner, from row 900 of the 1152 rows down.
2. Mark the pixels of the box with L* above 12, and grow the mark by 13 px.
3. Repaint the mark with `cv2.inpaint` (radius 9), and blend the join with a soft edge.
4. Skip the repair when the box holds no such pixel.

## 6. The order of the grade

1. Clamp each pixel's hue into the central 40% of the nearest window of the layer. Scale and cap the saturation.
2. Fit the lightness to the layer's targets (p5 plus 3, p95 minus 3, the mean) with a curve through the source
   percentiles. Change lightness by a scale of linear RGB. Hue and saturation then stay as they are.
3. Blur with the layer's sigma, weighted by alpha.
4. Clamp the hue again. A blur mixes warm and cool pixels into hues that no window holds.
5. For the two nearest layers only: inside the play rows, pull the lightness toward its local mean. Stop when
   no 64x64 window has a standard deviation of L* above 5.5. The check allows 10, and the margin covers the blur. Fade the pull in over 140 rows above and below the play rows.
6. Halo limit: where the alpha is partial, the layer is at most 6 L* lighter than what lies behind it. Fade the
   limit out over 40 px beyond that zone. Without the fade the layer shows a step where the limit stops.
7. Clamp the lightness to the darkest and the lightest colour of the palette (L* 2 to 84 in the build).

Repeat steps 1 to 7 up to four times, and adjust the targets by the error each time. Stop when the mean is
within 0.8 L* and both percentiles are inside the row by 1 L*.

## 7. Measured checks

| Rule | Measurement | Limit |
|---|---|---|
| 2 | mean L* of each layer (alpha above 0.5) | within 4 of the table |
| 2 | L* p5 and p95 | inside the table's range |
| 2 | share of pixels with a hue inside the layer's windows, among pixels with saturation of 0.10 or more | at least 0.80 |
| 2 | saturation p95 | at most the cap |
| 2 | variance of the Laplacian of L* | lower than that of the next nearer layer |
| 3 | along alpha edges (0.05 to 0.95), L* of the layer minus L* of what lies behind, p99 | at most 10 |
| 4 | lowest alpha of the composite inside the view, at camera centres 960, 1920 and 2880, each also 12 px left and right | at least 0.999. The farthest layer alone passes the same rule. |
| 5 | median tilt of the edges within 5 degrees of vertical | at most 2 degrees |
| 5 | row of the horizon (the steepest fall of L* below the bright far opening) | within 40 rows of the target row |
| 6 | play rows of the two nearest layers: L* p95, and the largest standard deviation of L* in a 64x64 window | at most 38, at most 10 |
| 8 | pixels of the scene's accent light in a layer: highest L*, and p95 of the colour distance (dE76) to the accent colour | at most 58, at most 12. No layer of the build held such pixels, so this rule measured no value. |
| 10 | each foreground piece: highest alpha in the left and right edge columns, and in the edge row that lies inside the view | at most 8 of 255 |
| 11 | the four far layers: largest one-row step of L* that 64 neighbouring columns share | at most 2.0 |
| 12 | nearest layer, bottom 150 rows: mean L* of columns 32 to 112 from each end minus that of columns 128 to 208 | at most 6 |

Rules 1, 7 and 9 need eyes. Repeat the viewing after every build.

- Rule 1: no creature, person, writing, interface, frame or signature.
- Rule 7: no seam and no repeated block across a layer's width.
- Rule 9: no motif of another product.

Rules 10 to 12 came from faults on the first screenshots. With them the checker has 80 rows: 20 were red on the
first files and none on the corrected ones. Give the checker a test of its own on synthetic layers, so a rule cannot pass by
mistake.

## 8. The record

Keep one JSON file beside the master picture. A script writes it from the job results. It holds:

- the model with its quant and steps
- the licence statement and the flag that every job passed
- the exact prompts
- the chosen picture with its seed and SHA-256, the crop window and the scale
- the depth model with its device and its weights format
- one entry for each job, also for the seeds that you did not choose: label, seed, size, job id, state, file
  and SHA-256

The image skill's practices describe the same record.
