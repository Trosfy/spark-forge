# Image practices

Rules for a generated picture that goes into a product, and what was measured for each model. This file holds
model rules only: size, steps, seeds, a picture as a reference, the licence, and the record of what made a file.
A technique that turns pictures into something else is a skill of another plugin. The first one is the layered
background skill of the game-assets plugin (`/game-assets:layered-background`).

Every statement comes from recorded jobs. Where no job measured a thing, the model's section says "not measured"
and gives no advice.

The commands in this file belong to the `forge` client of this plugin (`bin/forge`): `forge image`,
`forge job status`, `forge artifact get` and `forge capabilities`. The direct script `scripts/gen_image.py` has no
licence check, no job id and no artifact fetch. With the script, read the licence record yourself, and take the
SHA-256 of the output file.

## Rules for every model

1. Read the model's name, quant and weights file from the model profile (`models/<name>.json`) or from the job
   result. Do not write them from memory. In the work behind this file, one record named the wrong model
   generation until someone compared it with the weights file name.
2. Check the licence before the first job. `forge image` refuses a model whose weights are not cleared for
   commercial use unless you pass `--allow-non-commercial`. Pass it only when the use is non-commercial. Read the
   `licence` object in the result, because it holds the conditions. Use `--commercial-safe` to refuse such a model.
   `forge capabilities` shows for every model whether its weights are cleared and whether the record is verified.
3. Ask for a size that the model and the backend accept. Get the product's size by a crop and a scale on the CPU.
   Do not ask the model for the product's size when that size is outside the accepted ones.
4. Give every job an explicit seed and a label. Generate a few seeds, put the results on one contact sheet and
   choose by eye. Keep the chosen picture and its seed in version control. The picture is the source of every
   file that you derive from it.
5. Write the whole scene into the prompt: subject, layout, light, style, frame. A model without a negative prompt
   takes no list of banned things. Say what is there and what is empty, for example "empty", "uninhabited",
   "no writing".
6. Do not name another product, studio or artist in a prompt.
7. Fetch the file as soon as the job ends, and check its SHA-256 (`forge artifact get --expected-sha256`).
8. Write the record of what made the file at the time of the job (next section).
9. Treat a generated picture as a source, not as a finished asset. Do every later step (crop, scale, cut, grade)
   in code on the CPU, and keep that code with the product. A rebuild from the tracked source must give the same
   files.
10. Measure what a number can decide. Then look at the picture at 1x, and look at it inside the product. In the
    work behind this file a checker passed 58 of 58 rows, and the first screenshots of the product still showed
    faults. Three of them became new measured rules.

## The record of what made a file

Keep one JSON file beside the source picture. It holds, at least:

    {
      "model": "<public model name> (<profile>, <quant>), <steps> steps",
      "licence": "<what the licence allows, and the flag every job passed>",
      "prompt": "<the exact words>",
      "chosen": {"file": "master.png", "seed": 1101, "sha256": "<hex>", "window": "<crop and scale>"},
      "jobs": [{"label": "master_1101", "seed": 1101, "width": 1248, "height": 832,
                "job_id": "<id>", "state": "succeeded", "file": "master_1101.png", "sha256": "<hex>"}],
      "other_models": "<each model a later step used, with its device and weights format>"
    }

List every job, also the seeds that you did not choose. Write the file from the job results with a script. A
record that a person types goes wrong (rule 1). The direct script gives no job id: leave that field out.

## FLUX 3 Image Klein (`flux3-klein`, quant `bf16`)

Measured on 12 recorded jobs: 4 wide scene pictures and 8 pictures of a dark shape on a pale ground.

| Subject | What the jobs showed |
|---|---|
| Settings | The profile's defaults: 16 steps, cfg 1.0, sampler `euler`, scheduler `simple`. No job changed them. |
| Size | Every job ran at 1248x832 through the `forge` client on a managed serving backend. That backend accepted only 1248x832, 832x1248 and 1024x1024 for this model, so a 10:3 picture could not be requested. The direct script takes any width and height, and no job measured another size. |
| Wide picture | A 374 px high window of the 1248x832 picture, scaled 3.08 times with Lanczos to 3840x1152, was the source of a shipped background. Its sharpness against a picture generated at full size is not measured. |
| Time | 19 s for the first job after the weights loaded, about 12 s for each later job. |
| Memory | Available memory fell by about 20 GiB at the first job (88.0 to 68.4 GiB) and stayed near 68 GiB. |
| File | PNG, 1.4 to 1.9 MB for each picture. |
| Prompt | The model receives the prompt as written. A scene caption in five parts (subject, layout, light, style, frame) gave four pictures from four seeds. One was chosen by eye. The other three were not measured. |
| Flat ground | 8 prompts asked for a near-black shape and said "the rest of the picture is an empty, plain, flat pale grey-white background". In 8 pictures of 8 the ground was flat enough for a brightness threshold to cut the shape out. |
| Picture edges | The chosen picture had a pale vertical strip at each bottom corner. The strip was about 90 px wide after the scale, so about 29 px in the generated picture. A shape that the prompt put along one edge also ran into the left and right borders. Inspect the borders of a picture before you use it. |
| Negative prompt | None. The model runs at a fixed cfg. |
| Licence | The client's record (`forge/licences.json`) marks the weights as not cleared for commercial use, so every job passed `--allow-non-commercial`. The licence text allows commercial use of outputs only under a condition on the user's revenue, and the tool cannot check that condition. Unless you checked it yourself, a product that is sold needs a model with a cleared licence, or a licence from the model's maker. This is a reading of the text, not legal advice. |

Not measured for this model:

- A picture as a reference (`--ref`, edit mode, one reference scaled to 1 megapixel). A repaint of a 3D render
  with the render as the reference was prepared, and no job ran.
- Other quants, other step counts, and the sizes 832x1248 and 1024x1024.
- Text in the picture, people and characters.
- Inpainting. The client had no inpaint mode, so holes were filled on the CPU.
