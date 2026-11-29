---
name: layered-background
description: Turn one generated picture into parallax layers for a 2D game or any scrolling scene. Covers the look of the style (eye-level camera, depth planes, air between them, foreground silhouettes, how far each layer moves) and the processing (depth cut on the CPU, soft alpha edges, filled holes, a baked grade for each layer, checks, the record of what made each file). Use whenever the user wants a parallax background, a layered 2D backdrop, depth layers, a side-scroller or title-screen background with depth, a "layered 2D" or hand-painted metroidvania look, or asks to split, slice or cut a picture into layers by depth, even if they only say "make a background for my game". It names no model. The forge plugin's generate-image skill makes the pictures with any image model that it runs.
---

# Layered background: one picture becomes parallax layers

A layered background is a way to stage a scene, as a camera move or a lens is in photography. A camera at eye
level looks into a deep space. The space is cut into flat planes, and the planes slide at different speeds when
the camera pans. One generated picture gives every plane the same light and the same hand, so the planes fit
together. A picture without the look below cannot be cut into good layers, so the look comes first.

Image skill: `/forge:generate-image`, of the forge plugin. This file calls it "the image skill". It makes the pictures, and
its image practices hold the model rules (size, seeds, the licence, the record of what made a file). Invoke it
and read its practices before the first job. This plugin reads no file of another plugin. Numbers, code and
check limits for the steps below are in `references/method.md` beside this file.

## 1. The look

| Part of the look | What to ask for, and why |
|---|---|
| Camera | Side-on at eye level, level horizon, straight verticals, a wide frame. A tilted or high camera gives depth that a pan cannot explain. Put the horizon on one fixed row of the view. |
| Depth planes | Large shapes that each sit in one plane: far columns, middle shelves, near walls. The cut follows depth, so a shape that runs from near to far is split, and its parts then move at different speeds. A single bright shape such as a moon or a lamp goes whole into one plane, best the farthest, and away from every depth edge. |
| Air between planes | Each farther plane is lighter, cooler, less saturated and softer. This is what makes the planes read as distance when they slide. Mist, light shafts and dust between the planes belong to the engine, not to the picture. |
| Sides and centre | Dark walls at the far left and right, an open centre. Each end of the level then shows a wall, and the nearest layer repeats that wall in a mirrored strip. |
| Empty stage | No creature, person, writing, frame or signature. Actors come from the product. Behind the rows where play happens the two nearest layers stay dark and calm, so the actors read. |
| Foreground silhouettes | Near-black shapes that hang from the top edge or rise from the bottom edge, in front of the play plane. They move faster than the play plane. Each one thins to nothing at both ends. |
| Movement | Each layer has a factor from 0 (fixed on the screen) to 1 (moves with the play plane). A foreground piece has a factor above 1. Layers sit on whole pixels by one rounding rule, so two layers never slide against each other by a part of a pixel. |

## 2. Decide before you generate

1. View size, level width and camera travel. They give each layer's width, which the target's texture limit caps.
2. A layer table: factor, target lightness, hue windows, saturation cap and blur for each layer. The method
   file has the rule that makes one, and a measured table of six. Keep yours in a file of the product.
3. The rows of the view where play happens.
4. The model's licence. The image skill's practices say how to check it and what a product that is sold needs.

## 3. Steps

1. Master picture. Write the prompt in five parts: subject, layout in planes, light, style, frame. Generate a
   few seeds with the image skill at a size that the model accepts. Choose one by eye from a contact sheet.
   Track the chosen picture and its seed.
2. Window and scale. Crop the window that puts the horizon on its row. Scale it to the master size, with a
   margin above and below the view for camera shake.
3. Depth. Run a small depth model on the CPU, with the GPU hidden from the process. The step is short, and the
   GPU stays free for the image model.
4. Cut. Smooth the depth and split it by quantile into one group for each layer. A layer holds its own group
   plus the nearer pixels that a pan can uncover. Dilate and feather the alpha. The farthest layer is opaque.
5. Fill. Paint what a layer lacks from the layer's own pixels, and cross-fade the fill into the original pixels.
6. Grade. Bake each layer to its row of the table: hue, saturation, lightness, blur. Limit how much lighter a
   layer's edge is than what lies behind it, or the edge shows a halo.
7. Crop each layer to its width. Mirror a strip at each end of the nearest layer.
8. Foreground silhouettes. Generate each one alone on a flat pale ground. Cut it to alpha by a brightness
   threshold, fill it with one dark colour, and thin it to nothing at both ends.
9. Check (next section). Then install the files and write the record of what made them. Keep steps 2 to 8 as
   code in the product, so that a rebuild from the tracked master gives the same files.

## 4. Check, then look

Run the measured checks of the method file. Then look, because numbers do not see everything:

- each layer at 1x over a loud flat colour, for creatures, writing, seams and repeats
- the composite in the product at the left end, the middle and the right end of the camera's travel
- the same three places with the camera a few pixels off, for gaps between layers

## 5. Faults that this method produced

| Fault on the screen | Cause | Correction |
|---|---|---|
| A foreground silhouette ends in a straight cut | The generated shape ran into the picture's edge | Thin each piece to nothing over the outer 30% at each end |
| A horizontal step in the mist of a far layer | The halo limit stopped at a hard line | Fade the limit out over 40 px |
| Pale strips at the bottom corners of the nearest layer | An edge artefact of the generated picture | Repaint the strips from the dark pixels beside them before the grade |
| A hard-edged blob where fill meets original pixels | The fill joined with no blend | Cross-fade over 25 px |

A checker that passed every row did not catch these. The first three are now measured rules.

## Not measured

One scene of six layers was built this way, with FLUX 3 Image Klein. Not tried: a repaint of the holes by the
image model, and a master at the layers' own aspect. Also not tried: another count of layers, and moving layers.
