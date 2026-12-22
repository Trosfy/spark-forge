"""The plain ComfyUI backend against a fake ComfyUI HTTP server on loopback."""
import hashlib
import socket
import tempfile
import unittest
from pathlib import Path

from fake_comfyui import FAKE_COMFYUI_VERSION, FakeComfyUi, FakeOutputFile, JobScenario, UploadedFile
from forge_test_support import PLUGIN_ROOT  # noqa: F401

from forge.backend import (
    ArtifactFetchRequest,
    ArtifactRef,
    ImageJobRequest,
    JobState,
    JobStatus,
    ModeOutcome,
    ModeSwitch,
)
from forge.comfyui_backend import (
    DEFAULT_MAX_ARTIFACT_BYTES,
    OUTPUT_FILENAME_PREFIX,
    ComfyUiBackend,
)
from forge.errors import ErrorCode, ForgeError

IMAGE_BYTES = b"\x89PNG-test-image" * 50
IMAGE_OUTPUT = FakeOutputFile(filename="image_00001_.png", content=IMAGE_BYTES, subfolder="forge/image")
IMAGE_ARTIFACT_ID = "forge/image/image_00001_.png"


def request(**overrides) -> ImageJobRequest:
    fields = {"model": "z-image-turbo", "quant": "nvfp4", "prompt": "a brass astrolabe", "seed": 7}
    fields.update(overrides)
    return ImageJobRequest(**fields)


def unused_loopback_url() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{probe.getsockname()[1]}"


class BackendTestCase(unittest.TestCase):
    max_artifact_bytes = 10_000

    def setUp(self):
        self.fake = FakeComfyUi()
        self.fake.__enter__()
        self.addCleanup(self.fake.__exit__)
        self.backend = ComfyUiBackend(self.fake.base_url, self.max_artifact_bytes)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def finished_job(self, **job_fields):
        return self.fake.add_job(JobScenario.SUCCEEDED, output_files=(IMAGE_OUTPUT,), **job_fields)


class CapabilitiesTest(BackendTestCase):
    def test_reports_the_version_the_bound_and_no_mode(self):
        capabilities = self.backend.capabilities()
        self.assertEqual(capabilities.backend_version, FAKE_COMFYUI_VERSION)
        self.assertFalse(capabilities.mode_supported)
        self.assertEqual(capabilities.max_artifact_bytes, self.max_artifact_bytes)

    def test_lists_only_image_models_with_their_quants(self):
        listed = {model.name: model for model in self.backend.capabilities().models}
        self.assertIn("z-image-turbo", listed)
        self.assertEqual(listed["z-image-turbo"].default_quant, "nvfp4")
        self.assertIn("fp8", listed["z-image-turbo"].quants)
        self.assertNotIn("ace-step-1.5", listed)
        self.assertNotIn("wan2.2-i2v-14b", listed)

    def test_a_redirect_is_not_followed(self):
        self.fake.redirect_system_stats_to = "/elsewhere"
        with self.assertRaises(ForgeError) as raised:
            self.backend.capabilities()
        self.assertEqual(raised.exception.code, ErrorCode.BACKEND_BAD_RESPONSE)
        self.assertNotIn("GET /elsewhere", self.fake.request_log)

    def test_an_unreachable_server_is_reported_as_unreachable(self):
        backend = ComfyUiBackend(unused_loopback_url(), self.max_artifact_bytes)
        with self.assertRaises(ForgeError) as raised:
            backend.capabilities()
        self.assertEqual(raised.exception.code, ErrorCode.BACKEND_UNREACHABLE)


class SubmitTest(BackendTestCase):
    def test_submits_the_graph_the_registry_builds_and_returns_an_accepted_job(self):
        submitted = self.backend.submit(request())
        self.assertEqual(submitted.state, JobState.ACCEPTED)
        self.assertIn(submitted.job_id, self.fake.jobs)
        graph = self.fake.submitted_graphs[0]
        class_types = {node["class_type"] for node in graph.values()}
        self.assertIn("KSampler", class_types)
        sampler = next(node for node in graph.values() if node["class_type"] == "KSampler")
        self.assertEqual(sampler["inputs"]["seed"], 7)
        prompt_node = next(node for node in graph.values() if node["class_type"] == "CLIPTextEncode")
        self.assertEqual(prompt_node["inputs"]["text"], "a brass astrolabe")
        save_node = next(node for node in graph.values() if node["class_type"] == "SaveImage")
        self.assertEqual(save_node["inputs"]["filename_prefix"], OUTPUT_FILENAME_PREFIX)

    def test_overrides_reach_the_graph_and_unset_values_keep_the_profile_default(self):
        self.backend.submit(request(width=512, steps=3))
        graph = self.fake.submitted_graphs[0]
        latent = next(node for node in graph.values() if node["class_type"] == "EmptySD3LatentImage")
        self.assertEqual({key: latent["inputs"][key] for key in ("width", "height")}, {"width": 512, "height": 1024})

    def test_reference_images_are_uploaded_and_the_stored_names_enter_the_graph(self):
        reference = self.directory / "subject.png"
        reference.write_bytes(b"reference-bytes")
        self.fake.upload_renames["subject.png"] = "subject (1).png"
        self.backend.submit(request(model="flux3-klein", quant="bf16", reference_images=(reference,)))
        uploaded = self.fake.uploaded_files[0]
        self.assertEqual(
            uploaded,
            UploadedFile(filename="subject.png", content_type="image/png", content=b"reference-bytes"),
        )
        loaders = [node for node in self.fake.submitted_graphs[0].values() if node["class_type"] == "LoadImage"]
        self.assertEqual([node["inputs"]["image"] for node in loaders], ["subject (1).png"])

    def test_a_rejected_graph_is_reported_with_the_backend_status(self):
        self.fake.reject_next_submit = True
        with self.assertRaises(ForgeError) as raised:
            self.backend.submit(request())
        self.assertEqual(raised.exception.code, ErrorCode.SUBMIT_REJECTED)
        self.assertEqual(raised.exception.details["status"], 400)
        self.assertIn("prompt_outputs_failed_validation", raised.exception.details["backend_message"])


class JobStatusTest(BackendTestCase):
    def test_each_comfyui_state_maps_to_one_job_state(self):
        expected_states = {
            JobScenario.QUEUED: JobState.ACCEPTED,
            JobScenario.RUNNING: JobState.RUNNING,
            JobScenario.SUCCEEDED: JobState.SUCCEEDED,
            JobScenario.FAILED: JobState.FAILED,
        }
        for scenario, expected_state in expected_states.items():
            job = self.fake.add_job(scenario)
            self.assertIs(self.backend.job_status(job.job_id).state, expected_state, scenario)

    def test_a_succeeded_job_lists_its_artifacts(self):
        job = self.finished_job()
        status = self.backend.job_status(job.job_id)
        self.assertEqual(len(status.artifacts), 1)
        artifact = status.artifacts[0]
        self.assertEqual(artifact, ArtifactRef(IMAGE_ARTIFACT_ID, "image_00001_.png", "image/png"))
        self.assertIsNone(status.failure_summary)

    def test_a_failed_job_carries_the_execution_error(self):
        job = self.fake.add_job(JobScenario.FAILED, error_message="out of memory")
        status = self.backend.job_status(job.job_id)
        self.assertEqual(status, JobStatus(job.job_id, JobState.FAILED, artifacts=(), failure_summary="out of memory"))

    def test_an_unknown_job_is_not_found(self):
        with self.assertRaises(ForgeError) as raised:
            self.backend.job_status("no-such-job")
        self.assertEqual(raised.exception.code, ErrorCode.JOB_NOT_FOUND)

    def test_a_job_id_cannot_reach_another_route(self):
        with self.assertRaises(ForgeError):
            self.backend.job_status("../queue")
        self.assertIn("GET /history/..%2Fqueue", self.fake.request_log)

    def test_an_unrecognised_history_status_is_a_bad_response(self):
        job = self.fake.add_job(JobScenario.SUCCEEDED, history_status_name="paused")
        with self.assertRaises(ForgeError) as raised:
            self.backend.job_status(job.job_id)
        self.assertEqual(raised.exception.code, ErrorCode.BACKEND_BAD_RESPONSE)


class FetchArtifactTest(BackendTestCase):
    def fetch(self, job, artifact_id=IMAGE_ARTIFACT_ID, backend=None, **request_fields):
        destination = request_fields.pop("destination", self.directory / "fetched.png")
        return (backend or self.backend).fetch_artifact(
            job.job_id, artifact_id, ArtifactFetchRequest(destination=destination, **request_fields)
        )

    def test_streams_the_output_to_the_destination_and_reports_its_digest(self):
        job = self.finished_job()
        fetched = self.fetch(job)
        self.assertEqual((self.directory / "fetched.png").read_bytes(), IMAGE_BYTES)
        self.assertEqual(fetched.sha256, hashlib.sha256(IMAGE_BYTES).hexdigest())
        self.assertEqual(fetched.size_bytes, len(IMAGE_BYTES))
        self.assertEqual(fetched.media_type, "image/png")
        self.assertFalse(fetched.digest_verified)

    def test_checks_the_digest_the_caller_expects(self):
        job = self.finished_job()
        fetched = self.fetch(job, expected_sha256=hashlib.sha256(IMAGE_BYTES).hexdigest())
        self.assertTrue(fetched.digest_verified)

    def test_a_digest_mismatch_leaves_no_file(self):
        job = self.finished_job()
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job, expected_sha256="f" * 64)
        self.assertEqual(raised.exception.code, ErrorCode.DIGEST_MISMATCH)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_an_artifact_over_the_capability_bound_is_refused_and_leaves_no_file(self):
        job = self.finished_job()
        small_backend = ComfyUiBackend(self.fake.base_url, len(IMAGE_BYTES) - 1)
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job, backend=small_backend)
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_TOO_LARGE)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_an_artifact_over_the_bound_is_cut_off_when_the_server_declares_no_length(self):
        job = self.finished_job()
        self.fake.view_omit_content_length = True
        small_backend = ComfyUiBackend(self.fake.base_url, len(IMAGE_BYTES) - 1)
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job, backend=small_backend)
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_TOO_LARGE)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_a_stream_cut_short_of_its_declared_length_is_a_truncation(self):
        job = self.finished_job()
        self.fake.view_truncate_after_bytes = len(IMAGE_BYTES) // 2
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job)
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_TRUNCATED)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_a_chunked_stream_that_ends_inside_a_chunk_is_a_truncation(self):
        job = self.finished_job()
        self.fake.view_chunked_and_cut_short = True
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job)
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_TRUNCATED)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_an_artifact_the_job_did_not_produce_is_not_found_and_never_requested(self):
        job = self.finished_job()
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job, artifact_id="../../etc/passwd")
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_NOT_FOUND)
        self.assertFalse([entry for entry in self.fake.request_log if entry.startswith("GET /view")])

    def test_an_unfinished_job_has_no_artifacts_to_fetch(self):
        job = self.fake.add_job(JobScenario.RUNNING)
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job)
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_NOT_FOUND)

    def test_an_existing_destination_is_kept_unless_overwrite_is_given(self):
        job = self.finished_job()
        destination = self.directory / "fetched.png"
        destination.write_bytes(b"previous")
        with self.assertRaises(ForgeError) as raised:
            self.fetch(job, destination=destination)
        self.assertEqual(raised.exception.code, ErrorCode.DESTINATION_EXISTS)
        self.assertEqual(destination.read_bytes(), b"previous")
        self.fetch(job, destination=destination, overwrite=True)
        self.assertEqual(destination.read_bytes(), IMAGE_BYTES)


class ModeTest(BackendTestCase):
    def test_every_mode_operation_answers_unsupported_without_touching_the_server(self):
        results = [
            self.backend.mode_status(),
            self.backend.mode_set(ModeSwitch.ON),
            self.backend.mode_set(ModeSwitch.OFF),
        ]
        self.assertEqual([result.outcome for result in results], [ModeOutcome.UNSUPPORTED] * 3)
        self.assertEqual(self.fake.request_log, [])


class FromConfigTest(unittest.TestCase):
    def test_uses_the_configured_url_and_the_default_bound(self):
        backend = ComfyUiBackend.from_config({"FORGE_COMFY_URL": "http://127.0.0.1:9/"})
        self.assertEqual(backend._http._base_url, "http://127.0.0.1:9")
        with FakeComfyUi() as fake:
            self.assertEqual(
                ComfyUiBackend.from_config({"FORGE_COMFY_URL": fake.base_url}).capabilities().max_artifact_bytes,
                DEFAULT_MAX_ARTIFACT_BYTES,
            )

    def test_reads_the_configured_bound(self):
        with FakeComfyUi() as fake:
            backend = ComfyUiBackend.from_config({"FORGE_COMFY_URL": fake.base_url, "FORGE_MAX_ARTIFACT_BYTES": "4096"})
            self.assertEqual(backend.capabilities().max_artifact_bytes, 4096)

    def test_refuses_a_url_that_is_not_plain_http(self):
        unusable_urls = (
            "",
            "file:///etc/passwd",
            "ftp://127.0.0.1/",
            "http://",
            "127.0.0.1:8188",
            "http://example-user:example-pass@127.0.0.1:1/",
        )
        for configured_url in unusable_urls:
            with self.subTest(url=configured_url):
                with self.assertRaises(ForgeError) as raised:
                    ComfyUiBackend.from_config({"FORGE_COMFY_URL": configured_url})
                self.assertEqual(raised.exception.code, ErrorCode.INVALID_CONFIGURATION)

    def test_refuses_a_bound_that_is_not_a_positive_integer(self):
        for configured_bound in ("0", "-5", "ten"):
            with self.subTest(bound=configured_bound):
                with self.assertRaises(ForgeError) as raised:
                    ComfyUiBackend.from_config(
                        {"FORGE_COMFY_URL": "http://127.0.0.1:1", "FORGE_MAX_ARTIFACT_BYTES": configured_bound}
                    )
                self.assertEqual(raised.exception.code, ErrorCode.INVALID_CONFIGURATION)


if __name__ == "__main__":
    unittest.main()
