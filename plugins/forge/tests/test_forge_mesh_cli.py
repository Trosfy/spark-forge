"""The `mesh` command: argument surface, reference check, licence gate, listing, the ComfyUI path and the artifact."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fake_comfyui import FakeComfyUi, FakeOutputFile, JobScenario
from forge_test_support import FakeBackend, isolated_environment, run_cli

import gen_audio
import gen_image
import gen_video
from forge import artifacts
from forge.backend import MeshJobRequest
from forge.errors import ErrorCode, ExitCode
from forge.licences import load_licence_records

PICTURE = b"picture-bytes"
MESH_MODELS = ["pixal3d", "trellis-2"]


class MeshCliCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.image = self.directory / "chair.png"
        self.image.write_bytes(PICTURE)

    def mesh(self, *arguments, backend=None):
        backend = FakeBackend() if backend is None else backend
        return run_cli(["mesh", *arguments], backend=backend), backend


class SubmitTest(MeshCliCase):
    def test_the_default_model_and_quant_are_submitted_with_the_picture_and_seed(self):
        run, backend = self.mesh("--image", str(self.image), "--seed", "7")
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(backend.submitted_requests, [MeshJobRequest("trellis-2", "int8", self.image, 7)])
        self.assertEqual(run.document["command"], "mesh")
        self.assertEqual((run.result["model"], run.result["quant"], run.result["seed"]), ("trellis-2", "int8", 7))
        self.assertTrue(run.result["licence"]["weights_commercial_use"])

    def test_a_named_model_and_quant_reach_the_request(self):
        run, backend = self.mesh("--image", str(self.image), "--seed", "1", "--model", "pixal3d", "--quant", "reference")
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(backend.submitted_requests, [MeshJobRequest("pixal3d", "reference", self.image, 1)])

    def test_a_stored_job_shows_its_phase_and_pair(self):
        backend = FakeBackend()
        backend.stored_for_later = True
        run, _ = self.mesh("--image", str(self.image), "--seed", "1", backend=backend)
        self.assertEqual((run.result["phase"], run.result["pair"]), ("queued", "trellis-2/int8"))

    def test_the_picture_and_the_seed_are_required_and_the_seed_is_bounded(self):
        for arguments in (("--seed", "1"), ("--image", str(self.image)), ("--image", str(self.image), "--seed", "-1")):
            with self.subTest(arguments=arguments):
                run, backend = self.mesh(*arguments)
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)
                self.assertEqual(backend.submitted_requests, [])

    def test_a_mesh_job_takes_no_prompt_or_duration(self):
        for flag in ("--prompt", "--duration", "--ref"):
            with self.subTest(flag=flag):
                run, _ = self.mesh("--image", str(self.image), "--seed", "1", flag, "x")
                self.assertEqual(run.exit_code, ExitCode.USAGE)


class ModelAndPictureCheckTest(MeshCliCase):
    def test_a_model_of_another_modality_is_refused_with_the_mesh_models_listed(self):
        for model in ("z-image-turbo", "ace-step-1.5", "wan2.2-ti2v-5b"):
            with self.subTest(model=model):
                run, backend = self.mesh("--image", str(self.image), "--seed", "1", "--model", model)
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.UNKNOWN_MODEL.value)
                self.assertEqual(run.error["details"]["available"], MESH_MODELS)
                self.assertEqual(backend.submitted_requests, [])

    def test_an_unknown_quant_is_refused_with_the_quants_listed(self):
        run, backend = self.mesh("--image", str(self.image), "--seed", "1", "--quant", "nvfp4")
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.UNKNOWN_QUANT.value)
        self.assertEqual(run.error["details"]["available"], ["int8", "reference"])
        self.assertEqual(backend.submitted_requests, [])

    def test_a_missing_or_unusable_picture_is_refused_before_the_submit(self):
        (self.directory / "chair.gif").write_bytes(PICTURE)
        for path in (self.directory / "absent.png", self.directory / "chair.gif"):
            with self.subTest(path=path.name):
                run, backend = self.mesh("--image", str(path), "--seed", "1")
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.REFERENCE_UNREADABLE.value)
                self.assertEqual(backend.submitted_requests, [])


class LicenceTest(MeshCliCase):
    def test_both_models_run_without_a_flag_and_with_commercial_safe(self):
        for model in MESH_MODELS:
            with self.subTest(model=model):
                run, _ = self.mesh("--image", str(self.image), "--seed", "1", "--model", model, "--commercial-safe")
                self.assertEqual(run.exit_code, 0, run.document)

    def test_the_records_are_verified_and_name_the_dinov3_use_limits(self):
        records = load_licence_records()
        for model in MESH_MODELS:
            with self.subTest(model=model):
                record = records[model]
                self.assertTrue(record.verified and record.commercially_usable)
                self.assertIn("DINOv3 License", record.weights_licence)
                for limit in ("International Traffic in Arms Regulations", "military or warfare", "illegal weapons"):
                    self.assertIn(limit, record.outputs_note)
        self.assertIn("Copyright (c) Microsoft Corporation", records["trellis-2"].outputs_note)
        self.assertIn("Copyright (c) 2026 Tencent", records["pixal3d"].outputs_note)


class CapabilitiesTest(MeshCliCase):
    def test_the_mesh_models_are_listed_with_modality_3d_and_their_licence(self):
        run = run_cli(["capabilities"], backend=FakeBackend())
        listed = {model["name"]: model for model in run.result["models"]}
        for model in MESH_MODELS:
            self.assertEqual(listed[model]["modality"], "3d", model)
            self.assertEqual(listed[model]["quants"], ["int8", "reference"], model)
            self.assertEqual(listed[model]["default_quant"], "int8", model)
            self.assertTrue(listed[model]["weights_commercial_use"] and listed[model]["licence_verified"], model)
        self.assertEqual(listed["z-image-turbo"]["modality"], "image")
        self.assertEqual(listed["ace-step-1.5"]["modality"], "audio")


class PlainComfyUiPathTest(MeshCliCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeComfyUi()
        self.fake.__enter__()
        self.addCleanup(self.fake.__exit__)
        self.config = {"FORGE_COMFY_URL": self.fake.base_url}

    def submit(self, *arguments):
        run = run_cli(["mesh", "--image", str(self.image), "--seed", "9", *arguments], config=self.config)
        self.assertEqual(run.exit_code, 0, run.document)
        return run

    def test_the_picture_is_uploaded_and_its_stored_name_reaches_the_graph(self):
        self.fake.upload_renames = {"chair.png": "chair_1.png"}
        self.submit()
        upload = self.fake.uploaded_files[0]
        self.assertEqual((upload.filename, upload.content_type, upload.content), ("chair.png", "image/png", PICTURE))
        graph = self.fake.submitted_graphs[0]
        self.assertEqual(graph["122"]["inputs"]["image"], "chair_1.png")
        self.assertEqual({graph[node]["inputs"]["seed"] for node in ("3", "18", "23", "12")}, {9})
        self.assertEqual(graph["322"]["class_type"], "SaveGLB")
        self.assertTrue(graph["322"]["inputs"]["filename_prefix"].startswith("forge/mesh/"))

    def test_the_named_pair_selects_the_transformer_file(self):
        self.submit("--model", "pixal3d", "--quant", "reference")
        self.assertEqual(self.fake.submitted_graphs[0]["40"]["inputs"]["unet_name"], "pixal3d_bf16.safetensors")

    def test_a_finished_job_lists_its_glb_and_artifact_get_writes_it(self):
        job_id = self.submit().result["job_id"]
        glb = b"glTF-bytes"
        job = self.fake.jobs[job_id]
        job.scenario, job.output_files = JobScenario.SUCCEEDED, (FakeOutputFile("mesh_00001_.glb", glb, "forge/mesh"),)
        with mock.patch.object(FakeComfyUi, "history_entry", save_node_history):
            status = run_cli(["job", "status", "--job-id", job_id], config=self.config)
        self.assertEqual(
            status.result["artifacts"],
            [{"artifact_id": "forge/mesh/mesh_00001_.glb", "filename": "mesh_00001_.glb",
              "media_type": "application/octet-stream"}],
        )
        destination = self.directory / "chair.glb"
        with mock.patch.object(FakeComfyUi, "history_entry", save_node_history):
            fetched = run_cli(
                ["artifact", "get", "--job-id", job_id, "--artifact-id", "forge/mesh/mesh_00001_.glb",
                 "--destination", str(destination), "--expected-sha256", hashlib.sha256(glb).hexdigest()],
                config=self.config,
            )
        self.assertEqual((fetched.exit_code, fetched.result["media_type"]), (0, "application/octet-stream"))
        self.assertEqual(destination.read_bytes(), glb)


def save_node_history(fake, job):
    """The history entry of a finished job as the 3D save node reports it: files under "3d", and other keys beside."""
    entry = {"status": {"status_str": "success", "completed": True, "messages": []}}
    entry["outputs"] = {"322": {
        "3d": [{"filename": item.filename, "subfolder": item.subfolder, "type": "output"} for item in job.output_files],
        "camera_info": [None],
        "model_3d_info": [],
    }}
    return entry


class ArtifactMediaTypeTest(unittest.TestCase):
    def test_a_glb_is_a_plain_binary_file_whatever_the_python_version_says(self):
        self.assertEqual(artifacts.media_type_of_file("mesh_00001_.glb"), "application/octet-stream")
        self.assertEqual(artifacts.media_type_of_file("MESH.GLB"), "application/octet-stream")

    def test_other_files_keep_the_type_that_their_name_gives(self):
        self.assertEqual(artifacts.media_type_of_file("image_00001_.png"), "image/png")
        self.assertEqual(artifacts.media_type_of_file("noextension"), "application/octet-stream")


class WrongScriptMessageTest(unittest.TestCase):
    def test_a_mesh_model_sent_to_another_script_names_the_mesh_command(self):
        for script, extra in ((gen_image, "--prompt"), (gen_audio, "--tags"), (gen_video, "--prompt")):
            with self.subTest(script=script.__name__):
                with isolated_environment({}), mock.patch.object(
                    sys, "argv", [script.__name__, extra, "x", "--seed", "1", "--model", "trellis-2"]
                ):
                    with self.assertRaises(SystemExit) as raised:
                        script.main()
                self.assertEqual(str(raised.exception.code), "'trellis-2' has modality 3d, use the forge mesh command")

    def test_the_other_modalities_name_their_own_script(self):
        with isolated_environment({}), mock.patch.object(
            sys, "argv", ["gen_image", "--prompt", "x", "--seed", "1", "--model", "ace-step-1.5"]
        ):
            with self.assertRaises(SystemExit) as raised:
                gen_image.main()
        self.assertEqual(str(raised.exception.code), "'ace-step-1.5' has modality audio, use gen_audio.py")


if __name__ == "__main__":
    unittest.main()
