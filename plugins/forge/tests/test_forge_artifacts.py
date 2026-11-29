"""write_bounded_artifact: size bound, length check, digest check and atomic placement."""
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from forge_test_support import PLUGIN_ROOT  # noqa: F401  (puts the plugin root on sys.path)

from forge.artifacts import CHUNK_BYTES, TEMPORARY_FILE_PREFIX, write_bounded_artifact
from forge.backend import ArtifactFetchRequest, FetchedArtifact
from forge.errors import ErrorCode, ForgeError

CONTENT = b"artifact-bytes" * 100
CONTENT_SHA256 = hashlib.sha256(CONTENT).hexdigest()


class WriteBoundedArtifactTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.destination = self.directory / "out.png"

    def write(self, content=CONTENT, *, max_bytes=len(CONTENT), declared_size=len(CONTENT), **request_fields):
        request = ArtifactFetchRequest(destination=self.destination, **request_fields)
        return write_bounded_artifact(
            io.BytesIO(content), request, max_bytes=max_bytes, declared_size=declared_size, media_type="image/png"
        )

    def assert_nothing_left_behind(self):
        self.assertEqual([entry.name for entry in self.directory.iterdir()], [])

    def test_writes_the_bytes_and_reports_size_digest_and_media_type(self):
        fetched = self.write()
        self.assertEqual(self.destination.read_bytes(), CONTENT)
        self.assertEqual(
            fetched,
            FetchedArtifact(
                destination=self.destination,
                size_bytes=len(CONTENT),
                sha256=CONTENT_SHA256,
                media_type="image/png",
                digest_verified=False,
            ),
        )

    def test_a_matching_expected_digest_is_reported_as_verified(self):
        fetched = self.write(expected_sha256=CONTENT_SHA256.upper())
        self.assertTrue(fetched.digest_verified)

    def test_a_different_expected_digest_is_refused_and_leaves_nothing(self):
        with self.assertRaises(ForgeError) as raised:
            self.write(expected_sha256="0" * 64)
        self.assertEqual(raised.exception.code, ErrorCode.DIGEST_MISMATCH)
        self.assertEqual(raised.exception.details["actual_sha256"], CONTENT_SHA256)
        self.assert_nothing_left_behind()

    def test_a_declared_size_over_the_bound_is_refused_before_any_read(self):
        source = io.BytesIO(CONTENT)
        request = ArtifactFetchRequest(destination=self.destination)
        with self.assertRaises(ForgeError) as raised:
            write_bounded_artifact(
                source, request, max_bytes=len(CONTENT) - 1, declared_size=len(CONTENT), media_type="image/png"
            )
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_TOO_LARGE)
        self.assertEqual(source.tell(), 0)
        self.assert_nothing_left_behind()

    def test_a_stream_that_outgrows_the_bound_without_a_declared_size_is_cut_off(self):
        oversized = b"x" * (CHUNK_BYTES * 3)
        with self.assertRaises(ForgeError) as raised:
            self.write(oversized, max_bytes=CHUNK_BYTES + 1, declared_size=None)
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_TOO_LARGE)
        self.assert_nothing_left_behind()

    def test_a_stream_exactly_at_the_bound_is_accepted(self):
        self.write(max_bytes=len(CONTENT))
        self.assertEqual(self.destination.read_bytes(), CONTENT)

    def test_fewer_bytes_than_declared_is_a_truncation(self):
        with self.assertRaises(ForgeError) as raised:
            self.write(CONTENT[:-1], max_bytes=10_000, declared_size=len(CONTENT))
        self.assertEqual(raised.exception.code, ErrorCode.ARTIFACT_TRUNCATED)
        self.assert_nothing_left_behind()

    def test_a_failed_overwrite_keeps_the_existing_file(self):
        self.destination.write_bytes(b"previous")
        with self.assertRaises(ForgeError):
            self.write(expected_sha256="0" * 64, overwrite=True)
        self.assertEqual(self.destination.read_bytes(), b"previous")
        self.assertEqual([entry.name for entry in self.directory.iterdir()], ["out.png"])

    def test_an_existing_destination_is_refused_without_overwrite(self):
        self.destination.write_bytes(b"previous")
        with self.assertRaises(ForgeError) as raised:
            self.write()
        self.assertEqual(raised.exception.code, ErrorCode.DESTINATION_EXISTS)
        self.assertEqual(self.destination.read_bytes(), b"previous")

    def test_an_existing_destination_is_replaced_with_overwrite(self):
        self.destination.write_bytes(b"previous")
        self.write(overwrite=True)
        self.assertEqual(self.destination.read_bytes(), CONTENT)

    def test_a_dangling_symlink_destination_counts_as_existing(self):
        os.symlink(self.directory / "missing-target", self.destination)
        with self.assertRaises(ForgeError) as raised:
            self.write()
        self.assertEqual(raised.exception.code, ErrorCode.DESTINATION_EXISTS)

    def test_a_missing_destination_directory_is_refused(self):
        self.destination = self.directory / "absent" / "out.png"
        with self.assertRaises(ForgeError) as raised:
            self.write()
        self.assertEqual(raised.exception.code, ErrorCode.DESTINATION_UNWRITABLE)

    def test_a_directory_destination_is_refused(self):
        self.destination = self.directory
        with self.assertRaises(ForgeError) as raised:
            self.write(overwrite=True)
        self.assertEqual(raised.exception.code, ErrorCode.DESTINATION_UNWRITABLE)

    def test_temporary_files_are_created_beside_the_destination(self):
        class RecordingSource(io.BytesIO):
            names_during_read = None

            def read(inner_self, size=-1):
                RecordingSource.names_during_read = sorted(entry.name for entry in self.directory.iterdir())
                return super().read(size)

        request = ArtifactFetchRequest(destination=self.destination)
        write_bounded_artifact(
            RecordingSource(CONTENT), request, max_bytes=len(CONTENT), declared_size=None, media_type="image/png"
        )
        self.assertEqual(len(RecordingSource.names_during_read), 1)
        self.assertTrue(RecordingSource.names_during_read[0].startswith(TEMPORARY_FILE_PREFIX))


if __name__ == "__main__":
    unittest.main()
