"""Reference images on the command line: FLUX 3 Klein edits with one, FLUX.2 takes several."""
import tempfile
import unittest
from pathlib import Path

from forge_test_support import FakeBackend, run_cli

from forge.errors import ExitCode

IMAGE_ARGUMENTS = ["image", "--prompt", "a brass astrolabe", "--seed", "7", "--allow-non-commercial"]


class ReferenceLimitTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.references = [Path(directory.name) / name for name in ("first.png", "second.png")]
        for reference in self.references:
            reference.write_bytes(b"png")

    def run_with_references(self, model, count):
        backend = FakeBackend()
        reference_arguments = [argument for path in self.references[:count] for argument in ("--ref", str(path))]
        return run_cli(IMAGE_ARGUMENTS + ["--model", model] + reference_arguments, backend=backend), backend

    def test_klein_edits_with_one_reference(self):
        run, backend = self.run_with_references("flux3-klein", 1)
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(backend.submitted_requests[0].reference_images, (self.references[0],))

    def test_a_second_reference_for_klein_is_refused_before_anything_is_sent(self):
        run, backend = self.run_with_references("flux3-klein", 2)
        run.assert_failure(self, exit_code=ExitCode.USAGE, code="reference_unsupported")
        self.assertIn("at most 1 reference image", run.error["message"])
        self.assertEqual(run.error["details"], {"max_reference_images": 1, "reference_images": 2})
        self.assertEqual(backend.submitted_requests, [])

    def test_flux2_still_takes_several_references(self):
        run, backend = self.run_with_references("flux2-dev", 2)
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(backend.submitted_requests[0].reference_images, tuple(self.references))

    def test_the_built_in_default_model_needs_the_non_commercial_opt_in(self):
        run = run_cli(["image", "--prompt", "a brass astrolabe", "--seed", "7"], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.REFUSED, code="non_commercial_opt_in_required")
        self.assertEqual(run.error["details"]["model"], "flux3-klein")


if __name__ == "__main__":
    unittest.main()
