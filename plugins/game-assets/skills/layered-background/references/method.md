# Layered background method: numbers, code and checks

The values of one build: a view of 1920x1080, a level 3840 px wide, six layers and eight foreground pieces. The
first build passed 58 of 58 measured rows. Three more rules came later from faults seen on the screen (rules 10
to 12 below). Another scene needs its own layer table. The steps and the limits carry over.

## Contents

1. Sizes and movement
2. A layer table: the rule that makes one, and the measured table
3. Prompt structure
4. Environment for the CPU steps
5. Code for the cut, the fill and the foreground
6. The order of the grade
7. Measured checks
8. The record

## 1. Sizes and movement

Symbols: `V` is the view width and `L` the level width. `H = (L - V) / 2` is half of the camera's travel. `f` is
a layer's factor and `W` its width. `c` is the camera's centre, which runs from `V / 2` to `L - V / 2`. The build
had V 1920 and L 3840, so H 960. The last column shows the rule for a level three times the view. Nobody built it.

| Thing | Rule | In the build (L 3840) | For L 5760 |
|---|---|---|---|
| Layer width | `W = ceil(V + f * (L - V)) + 64` | 2061, 2176, 2407, 2791, 3290 for f 0.04, 0.10, 0.22, 0.42, 0.68 | 2138, 2368, 2829, 3597, 4596 |
| Master | `V + f_near * (L - V)` wide, where `f_near` is the factor of the nearest generated layer. View height plus 36 px above and below, against a camera offset of at most 12 px | 3840x1152 (f_near 1) | 5760x1152 for f_near 1 |
| Nearest layer | the master plus a mirrored strip of 32 px at each end | 3904 | 5824 |
| Every other layer | a centre crop of the master, from column `(master_w - W) // 2` | | |
| Layer root | `x = round(c * (1 - f))`, one rounding rule for every layer | | |
| Picture inside its root | `x = round(L * f / 2 - W / 2)` | f 0.42, W 2791: -589 | f 0.42, W 3597: -589 |
| Camera places for the checks | `V / 2`, `L / 2`, `L - V / 2` | 960, 1920, 2880 | 960, 2880, 4800 |
| Window in the generated picture | the full width and `master_h * picture_w / master_w` rows, then a scale of `master_w / picture_w` | 374 rows of a 1248x832 picture, scale 3.08 | 250 rows, scale 4.6: softer, and not measured |

At the middle of the camera's travel every layer shows its centre column at the centre of the screen.

Texture limit. No layer file may be wider than the largest texture of the target. 4096 px is a safe limit for a
browser, and the build used it. At L 5760 the layers with factors 0.68 and 1 are over it. Two ways out exist,
and neither was built:

- Give the nearest generated layer a lower factor: `f <= (limit - 64 - V) / (L - V)`, which is 0.55 here. The
  play plane then gets its backing from the product's own pieces.
- Cut the layer's file into tiles of at most the limit, and draw the tiles side by side under one layer root.

Ends of the level. A layer other than the nearest is a centre crop, so it never shows the outer parts of the
master. The walls at the master's two ends appear only in the layers that are nearly as wide as the master. At
an end of the level a far layer shows the master's columns near `(master_w - W) / 2` or `(master_w + W) / 2`.
Compose the far planes so that they read well across the middle of the picture.

Reach. Inside the reach a layer shows its own filled continuation behind the edge of a nearer layer. Beyond
the reach the farther layers show. The farthest layer is opaque, so no pan shows a hole at any reach. The build
used 420 px for every layer: `H` times the factor gap of its two nearest layers (0.32) is 307 px, plus slack.
For another level, take `H` times the largest factor gap between two neighbouring layers, plus slack. A larger
reach means a larger filled zone. Only 420 px was measured.

Pixel values. The blur, median, dilate, feather and seam values of this file are screen pixels. They stay when
the level width changes. The corner values (the box of 112 px, the check columns 32 to 208) follow the
scale of the generated picture, which was 3.08 in the build.

## 2. A layer table

### The rule that makes a table

For any count of layers, from far to near. The six-layer table below is measured. A table of another count
follows from this rule and is not measured.

| Value | Rule | In the measured table |
|---|---|---|
| Factor | The farthest layer is nearly fixed. Each nearer layer has 1.5 to 2.5 times the factor of the layer behind it, with the larger ratios far away. A layer that backs the play plane has 1. | 0.04, 0.10, 0.22, 0.42, 0.68, 1.00 |
| Mean L* | The farthest layer takes the lightness of the scene's air, the nearest that of its dark shapes. Each nearer layer is 6 to 10 L* darker. | 58, 48, 38, 29, 21, 15 |
| L* range | p5 lies 11 to 14 L* below the mean and p95 lies 17 to 18 above it. The range does not narrow with distance. | 28 to 32 L* wide in every layer |
| Saturation cap | 0.05 more for each nearer layer | 0.25 to 0.50 |
| Blur sigma | 0 for the nearest layer. Each farther layer has about 1.5 to 2 times the blur of the layer before it. | 0, 0.75, 1.5, 2.5, 4, 6 px |
| Hue windows | Far layers take the hue of the air. Near layers take the hues of the materials. A window is 15 to 35 degrees wide, and a layer has one to three windows. | see the table |

The rule far = lighter assumes air that is lighter than the near shapes: mist, haze or a lit sky. The build
had that. A scheme with dark air is not measured. Bake the grade and the blur into the layer's file.

### The measured table of six layers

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
3. Multiply the alpha by an envelope. Along the width the envelope is 1 in the middle and falls to 0 over the
   outer 30% at each end. The last 6 columns at each end are empty.
4. From the anchored edge the envelope reaches a depth that changes along the width. Smooth noise moves that
   depth by up to 14% of the height, and frays the outline. The outline then reads as growth and not as a cut.
5. The envelope always falls to 0 over the last 7% of the height on the piece's free side.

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
| 4 | lowest alpha of the composite inside the view, at the three camera places of section 1 (960, 1920 and 2880 in the build), each also 12 px left and right | at least 0.999. The farthest layer alone passes the same rule. |
| 5 | median tilt of the edges within 5 degrees of vertical | at most 2 degrees |
| 5 | row of the horizon (the steepest fall of L* below the bright far opening) | within 40 rows of the target row |
| 6 | play rows of the two nearest layers: L* p95, and the largest standard deviation of L* in a 64x64 window | at most 38, at most 10 |
| 8 | pixels of the scene's accent light in a layer: highest L*, and p95 of the colour distance (dE76) to the accent colour | at most 58, at most 12. No layer of the build held such pixels, so this rule measured no value. |
| 10 | each foreground piece: highest alpha in its first and its last column, and in the last row of its free side (the bottom row of a piece that hangs, the top row of a piece that rises) | at most 8 of 255 |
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
