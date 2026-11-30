# Builds the Pixal3D image-to-3D ComfyUI graph. It shares every stage with TRELLIS.2 and adds a
# camera estimate: MoGe reads the cropped picture and its field of view goes into the Pixal3D
# conditioning node. params is the TRELLIS.2 set plus geometry_estimation (the MoGe file name).
# The prompt is ignored.
import trellis2_graph


def build(prompt, seed, prefix, params):
    graph = trellis2_graph.reference_stages(params)
    graph.update({
        "55": {"class_type": "LoadMoGeModel", "inputs": {"model_name": params["geometry_estimation"]}},
        "56": {"class_type": "MoGeInference", "inputs": {
            "moge_model": ["55", 0], "image": ["312", 0], "resolution_level": 9, "fov_x_degrees": 0.0,
            "batch_size": 4, "force_projection": True, "apply_mask": True, "refine_steps": 3}},
        "242": {"class_type": "MoGeGeometryToFOV", "inputs": {"moge_geometry": ["56", 0], "axis": "horizontal", "unit": "degrees"}},
        "298": {"class_type": "Pixal3DConditioning", "inputs": {
            "clip_vision_model": ["15", 0], "image": ["312", 0], "camera_angle_x": ["242", 0]}},
    })
    return trellis2_graph.mesh_stages(graph, "298", params, seed=seed, prefix=prefix)
