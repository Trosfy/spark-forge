# Builds the TRELLIS.2 image-to-3D ComfyUI graph and the stages that TRELLIS.2 and Pixal3D share.
# One reference image goes through background removal and a square crop into the family's
# conditioning node. Four samplers (structure, shape at 512, shape at the target resolution,
# texture) all take the one seed. The mesh is then remeshed, decimated, unwrapped, baked
# (colour, normal map, ambient occlusion) and saved as a GLB. The prompt is ignored.
#
# params carries the weight file names (unet, vae, texture_vae, clip_vision, background_removal),
# pad_factor, the four sampler step counts, target_resolution, precluster_max_verts,
# remesh_resolution, face_count, texture_size, normal_map_size, occlusion_size, occlusion_samples,
# color_bake_reference, and optional ref_images (a list of at most one file name). Without a name
# the graph holds the placeholder name below, so that every profile builds for a listing or a
# graph check.
#
# precluster_max_verts is the vertex count to which the remesh node first reduces its input. It
# bounds the remesh cost for any decoded mesh. color_bake_reference names the mesh that the colour
# bake reads: "raw" is the decoded mesh, "remesh" is the remeshed mesh. The bake asks for GPU memory
# in proportion to the faces of that mesh.

REFERENCE_PLACEHOLDER = "__reference_0__"
CROP_SIZE = 1024
COLOR_BAKE_REFERENCE_NODES = {"raw": "92", "remesh": "241"}


def build(prompt, seed, prefix, params):
    graph = reference_stages(params)
    graph["299"] = {"class_type": "Trellis2Conditioning", "inputs": {"clip_vision_model": ["15", 0], "image": ["312", 0]}}
    return mesh_stages(graph, "299", params, seed=seed, prefix=prefix)


def reference_stages(params):
    """The nodes that turn the reference image into a cropped picture and load the vision encoder."""
    references = params.get("ref_images") or [REFERENCE_PLACEHOLDER]
    if len(references) > 1:
        raise SystemExit(f"image-to-3D takes one reference image, not {len(references)}")
    return {
        "122": {"class_type": "LoadImage", "inputs": {"image": references[0]}},
        "193": {"class_type": "LoadBackgroundRemovalModel", "inputs": {"bg_removal_name": params["background_removal"]}},
        "192": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["193", 0], "image": ["122", 0]}},
        "312": {"class_type": "ImageCropToMask", "inputs": {
            "images": ["122", 0], "masks": ["192", 0], "width": CROP_SIZE, "height": CROP_SIZE,
            "pad_factor": params["pad_factor"], "grow_mask": 0, "background": "#000000"}},
        "15": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": params["clip_vision"]}},
    }


def mesh_stages(graph, conditioning_node, params, *, seed, prefix):
    """Adds model loading, sampling, decoding, mesh processing and the GLB save to a graph that holds the
    reference stages and the conditioning node. Returns the graph with its node ids in numeric order."""
    cond = conditioning_node
    color_bake_reference = _color_bake_reference_node(params)
    graph.update({
        "40": {"class_type": "UNETLoader", "inputs": {"unet_name": params["unet"], "weight_dtype": "default"}},
        "117": {"class_type": "VAELoader", "inputs": {"vae_name": params["vae"]}},
        "118": {"class_type": "VAELoader", "inputs": {"vae_name": params["texture_vae"]}},
        "199": {"class_type": "CFGOverride", "inputs": {"model": ["40", 0], "cfg": 1.0, "start_percent": 0.667, "end_percent": 1.0}},
        "125": {"class_type": "RescaleCFG", "inputs": {"model": ["199", 0], "multiplier": 0.7}},
        "108": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["125", 0], "shift": 5.0}},
        "279": {"class_type": "CFGOverride", "inputs": {"model": ["40", 0], "cfg": 1.0, "start_percent": 0.769, "end_percent": 1.0}},
        "126": {"class_type": "RescaleCFG", "inputs": {"model": ["279", 0], "multiplier": 0.5}},
        "87": {"class_type": "EmptyTrellis2LatentStructure", "inputs": {"batch_size": 1}},
        "3": _sampler(["108", 0], [cond, 0], [cond, 1], ["87", 0], seed, params["structure_steps"], 7.5, "normal"),
        "119": {"class_type": "VaeDecodeStructureTrellis2", "inputs": {"samples": ["3", 0], "vae": ["117", 0], "resolution": "32"}},
        "91": {"class_type": "Trellis2ShapeStage", "inputs": {"positive": [cond, 0], "negative": [cond, 1], "voxel": ["119", 0]}},
        "18": _sampler(["126", 0], ["91", 0], ["91", 1], ["91", 2], seed, params["shape_steps"], 7.5, "normal"),
        "94": {"class_type": "Trellis2UpsampleStage", "inputs": {
            "positive": ["91", 0], "negative": ["91", 1], "shape_latent": ["18", 0], "vae": ["117", 0],
            "target_resolution": params["target_resolution"]}},
        "23": _sampler(["126", 0], ["94", 0], ["94", 1], ["94", 2], seed, params["upsample_steps"], 7.5, "simple"),
        "98": {"class_type": "Trellis2TextureStage", "inputs": {"positive": ["94", 0], "negative": ["94", 1], "shape_latent": ["23", 0]}},
        "12": _sampler(["40", 0], ["98", 0], ["98", 1], ["98", 2], seed, params["texture_steps"], 1.0, "normal"),
        "92": {"class_type": "VaeDecodeShapeTrellis", "inputs": {"samples": ["23", 0], "vae": ["117", 0]}},
        "93": {"class_type": "VaeDecodeTextureTrellis", "inputs": {"samples": ["12", 0], "vae": ["118", 0], "shape_subdivides": ["92", 1]}},
        "202": {"class_type": "GetMeshInfo", "inputs": {"mesh": ["92", 0]}},
        "241": {"class_type": "RemeshMesh", "inputs": {
            "mesh": ["202", 0], "resolution": params["remesh_resolution"], "sign_mode": "solid", "sign_mode.fill": 20.0,
            "sign_mode.qef": False, "band": 1.0, "project_back": 0.0, "fix_poles": False, "smooth_iters": 20,
            "drop_small_components": 0.01, "precluster_max_verts": params["precluster_max_verts"]}},
        "186": {"class_type": "DecimateMesh", "inputs": {
            "mesh": ["241", 0], "target_face_count": params["face_count"], "placement_mode": "midpoint"}},
        "238": {"class_type": "MeshSmoothNormals", "inputs": {"mesh": ["186", 0], "crease_angle": 180.0}},
        "196": {"class_type": "UnwrapMesh", "inputs": {
            "mesh": ["238", 0], "segmenter": "pec", "resolution": params["texture_size"], "padding": 1, "weld_distance": 0.0002}},
        "147": {"class_type": "BakeTextureFromVoxel", "inputs": {
            "mesh": ["196", 0], "voxel_colors": ["93", 0], "texture_size": params["texture_size"], "reference_mesh": [color_bake_reference, 0]}},
        "224": {"class_type": "BakeNormalMapFromMesh", "inputs": {
            "low_poly": ["196", 0], "high_poly": ["241", 0], "resolution": params["normal_map_size"],
            "cage_distance": 0.05, "ignore_backfaces": True}},
        "233": {"class_type": "BakeAmbientOcclusion", "inputs": {
            "low_poly": ["196", 0], "high_poly": ["241", 0], "resolution": params["occlusion_size"],
            "samples": params["occlusion_samples"], "max_distance": 0.71, "strength": 1.0, "bias": 0.01}},
        "210": {"class_type": "ApplyTextureToMesh", "inputs": {
            "mesh": ["196", 0], "base_color": ["147", 0], "metallic": ["147", 1], "roughness": ["147", 2],
            "occlusion": ["233", 0], "normal_map": ["224", 0]}},
        "260": {"class_type": "MeshSmoothNormals", "inputs": {"mesh": ["210", 0], "crease_angle": 180.0}},
        "285": {"class_type": "MeshToFile3D", "inputs": {"mesh": ["260", 0]}},
        "322": {"class_type": "SaveGLB", "inputs": {"mesh": ["285", 0], "filename_prefix": prefix}},
    })
    return dict(sorted(graph.items(), key=lambda node: int(node[0])))


def _color_bake_reference_node(params):
    reference = params["color_bake_reference"]
    if reference not in COLOR_BAKE_REFERENCE_NODES:
        raise SystemExit(f"color_bake_reference takes one of {', '.join(COLOR_BAKE_REFERENCE_NODES)}, not '{reference}'")
    return COLOR_BAKE_REFERENCE_NODES[reference]


def _sampler(model, positive, negative, latent, seed, steps, cfg, scheduler):
    return {"class_type": "KSampler", "inputs": {
        "model": model, "positive": positive, "negative": negative, "latent_image": latent, "seed": seed,
        "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": scheduler, "denoise": 1.0}}
