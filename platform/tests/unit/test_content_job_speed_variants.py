from __future__ import annotations

import asyncio
import os
import subprocess
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.consumers.content_job_consumer import _variant_blob_name


class TestVariantBlobName:
    def test_base_speed_returns_unchanged(self) -> None:
        assert _variant_blob_name("content123/1.0.mp3", 1.0) == "content123/1.0.mp3"

    def test_inserts_suffix_before_extension(self) -> None:
        assert _variant_blob_name("content123/1.0.mp3", 1.5) == "content123/1.0__speed_1.5.mp3"

    def test_whole_number_speed_keeps_decimal(self) -> None:
        assert _variant_blob_name("content123/1.0.mp3", 2.0) == "content123/1.0__speed_2.0.mp3"

    def test_fractional_speed(self) -> None:
        assert _variant_blob_name("folder/subfolder/audio.wav", 0.75) == (
            "folder/subfolder/audio__speed_0.75.wav"
        )

    def test_no_extension(self) -> None:
        assert _variant_blob_name("content123/noext", 1.25) == "content123/noext__speed_1.25"


class TestApplyAtempo:
    @pytest.mark.asyncio
    async def test_runs_ffmpeg_file_to_file_with_atempo_filter(self) -> None:
        from app.consumers.content_job_consumer import (
            _apply_atempo,
            _cleanup_temp_files,
            _make_temp_output_path,
        )

        input_path = _make_temp_output_path("content-atempo-test")
        output_path = _make_temp_output_path("content-atempo-test")
        proc = AsyncMock()
        proc.communicate.return_value = (b"", b"")
        proc.returncode = 0

        try:
            with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)) as mock_exec:
                await _apply_atempo(input_path, output_path, 1.5, "content-atempo-test")
        finally:
            _cleanup_temp_files(input_path, output_path)

        cmd = mock_exec.call_args.args
        assert "-nostdin" in cmd
        assert cmd[cmd.index("-i") + 1] == input_path
        assert cmd[cmd.index("-filter:a") + 1] == "atempo=1.5"
        assert cmd[-1] == output_path
        proc.communicate.assert_called_once_with()


    @staticmethod
    def _proc(returncode: int = 0) -> AsyncMock:
        proc = AsyncMock()
        proc.communicate.return_value = (b"", b"ffmpeg error output")
        proc.returncode = returncode
        proc.kill = MagicMock()
        return proc

    @pytest.mark.asyncio
    async def test_rejects_paths_outside_the_temp_directory(self) -> None:
        from app.consumers.content_job_consumer import _apply_atempo

        with patch("asyncio.create_subprocess_exec", AsyncMock()) as mock_exec, pytest.raises(ValueError):
            await _apply_atempo("/etc/passwd", "/etc/out.wav", 1.5, "content-x")
        mock_exec.assert_not_called()

    @pytest.mark.asyncio
    async def test_nonzero_ffmpeg_exit_raises_called_process_error(self) -> None:
        from app.consumers.content_job_consumer import _apply_atempo

        with (
            patch("asyncio.create_subprocess_exec", AsyncMock(return_value=self._proc(returncode=1))),
            pytest.raises(subprocess.CalledProcessError),
        ):
            await _apply_atempo(tempfile.gettempdir() + "/in.wav", tempfile.gettempdir() + "/out.wav", 2.0, "content-x")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("raised", "expected"),
        [(TimeoutError, subprocess.TimeoutExpired), (asyncio.CancelledError, asyncio.CancelledError)],
    )
    async def test_timeout_or_cancellation_kills_ffmpeg(self, raised, expected) -> None:
        from app.consumers.content_job_consumer import _apply_atempo

        proc = self._proc()

        async def fake_wait_for(awaitable, timeout):
            awaitable.close()
            raise raised

        with (
            patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)),
            patch("asyncio.wait_for", fake_wait_for),
            pytest.raises(expected),
        ):
            await _apply_atempo(tempfile.gettempdir() + "/in.wav", tempfile.gettempdir() + "/out.wav", 2.0, "content-x")
        proc.kill.assert_called_once()
        proc.wait.assert_awaited_once()


async def _fake_apply_atempo(input_path, output_path, speed, content_id):
    if speed == 1.5:
        raise RuntimeError("ffmpeg exploded")
    with open(output_path, "wb") as fh:
        fh.write(f"variant-{speed}".encode())


class TestGenerateSpeedVariants:
    @pytest.mark.asyncio
    async def test_generates_every_non_base_speed_as_a_temp_file(self) -> None:
        from app.consumers.content_job_consumer import _cleanup_temp_files, _generate_speed_variants
        from app.services.fsm.instantiation.speed_control import SUPPORTED_SPEEDS

        async def fake_apply_atempo(input_path, output_path, speed, content_id):
            with open(output_path, "wb") as fh:
                fh.write(f"variant-{speed}".encode())

        with patch("app.consumers.content_job_consumer._apply_atempo", side_effect=fake_apply_atempo):
            variants = await _generate_speed_variants("/tmp/base.wav", "content-x")

        try:
            assert set(variants) == {s for s in SUPPORTED_SPEEDS if s != 1.0}
            with open(variants[1.5], "rb") as fh:
                assert fh.read() == b"variant-1.5"
        finally:
            _cleanup_temp_files(*variants.values())

    @pytest.mark.asyncio
    async def test_one_failed_speed_does_not_fail_the_rest_and_leaves_no_temp_file(self) -> None:
        from app.consumers.content_job_consumer import _cleanup_temp_files, _generate_speed_variants

        attempted = {}

        async def tracking_apply_atempo(input_path, output_path, speed, content_id):
            attempted[speed] = output_path
            await _fake_apply_atempo(input_path, output_path, speed, content_id)

        with patch("app.consumers.content_job_consumer._apply_atempo", side_effect=tracking_apply_atempo):
            variants = await _generate_speed_variants("/tmp/base.wav", "content-x")

        try:
            assert 1.5 not in variants
            assert not os.path.exists(attempted[1.5])
            assert set(variants) == {0.75, 1.25, 2.0}
        finally:
            _cleanup_temp_files(*variants.values())


    @pytest.mark.asyncio
    async def test_cancellation_removes_every_generated_temp_file(self) -> None:
        from app.consumers.content_job_consumer import _generate_speed_variants

        created = []

        async def cancel_on_third(input_path, output_path, speed, content_id):
            created.append(output_path)
            if len(created) == 3:
                raise asyncio.CancelledError
            with open(output_path, "wb") as fh:
                fh.write(b"variant")

        with (
            patch("app.consumers.content_job_consumer._apply_atempo", side_effect=cancel_on_third),
            pytest.raises(asyncio.CancelledError),
        ):
            await _generate_speed_variants("/tmp/base.wav", "content-x")

        assert len(created) == 3
        assert not any(os.path.exists(path) for path in created)


class TestProcessAudioItemUploadsVariants:
    @pytest.mark.asyncio
    async def test_uploads_base_and_all_speed_variants_from_files_then_cleans_up(self) -> None:
        from app.consumers.content_job_consumer import _make_temp_output_path, _process_audio_item

        async def fake_download(url, dest):
            dest.write_bytes(b"raw-mp3-bytes")

        uploaded = []

        async def fake_upload_file(container, blob_name, data, content_type):
            uploaded.append((container, blob_name, content_type, data.read()))
            return f"https://storage.example.com/{container}/{blob_name}"

        blob_provider = AsyncMock()
        blob_provider.download_from_url_to_file = AsyncMock(side_effect=fake_download)
        blob_provider.upload_file = AsyncMock(side_effect=fake_upload_file)

        async def fake_transcode(input_path, output_path):
            with open(output_path, "wb") as fh:
                fh.write(b"transcoded-wav-bytes")

        variant_paths = {}

        async def fake_generate_speed_variants(input_path, content_id):
            with open(input_path, "rb") as fh:
                assert fh.read() == b"transcoded-wav-bytes"
            for speed in (0.75, 1.25, 1.5, 2.0):
                variant_paths[speed] = _make_temp_output_path(content_id)
                with open(variant_paths[speed], "wb") as fh:
                    fh.write(f"v{speed}".encode())
            return dict(variant_paths)

        with (
            patch("app.consumers.content_job_consumer._transcode_to_wav", side_effect=fake_transcode),
            patch("app.consumers.content_job_consumer._extract_duration", AsyncMock(return_value=5.0)),
            patch(
                "app.consumers.content_job_consumer._generate_speed_variants",
                side_effect=fake_generate_speed_variants,
            ),
        ):
            new_url, duration = await _process_audio_item(
                "https://storage.example.com/uploads/lesson/clip.mp3", "content-abc", blob_provider
            )

        assert duration == 5.0
        assert new_url == "https://storage.example.com/output-container/lesson/clip.wav"
        assert {(c[1], c[3]) for c in uploaded} == {
            ("lesson/clip.wav", b"transcoded-wav-bytes"),
            ("lesson/clip__speed_0.75.wav", b"v0.75"),
            ("lesson/clip__speed_1.25.wav", b"v1.25"),
            ("lesson/clip__speed_1.5.wav", b"v1.5"),
            ("lesson/clip__speed_2.0.wav", b"v2.0"),
        }
        assert all(c[0] == "output-container" and c[2] == "audio/wav" for c in uploaded)
        assert not any(os.path.exists(path) for path in variant_paths.values())


    @pytest.mark.asyncio
    async def test_failed_variant_upload_does_not_block_others_and_all_handles_close(self) -> None:
        from app.consumers.content_job_consumer import _make_temp_output_path, _process_audio_item

        async def fake_download(url, dest):
            dest.write_bytes(b"raw-mp3-bytes")

        handles = []
        uploaded = []

        async def fake_upload_file(container, blob_name, data, content_type):
            handles.append(data)
            if blob_name.endswith("__speed_1.25.wav"):
                raise RuntimeError("blob storage unavailable")
            uploaded.append(blob_name)
            return f"https://storage.example.com/{container}/{blob_name}"

        blob_provider = AsyncMock()
        blob_provider.download_from_url_to_file = AsyncMock(side_effect=fake_download)
        blob_provider.upload_file = AsyncMock(side_effect=fake_upload_file)

        async def fake_transcode(input_path, output_path):
            with open(output_path, "wb") as fh:
                fh.write(b"transcoded-wav-bytes")

        variant_paths = []

        async def fake_generate_speed_variants(input_path, content_id):
            variants = {}
            for speed in (0.75, 1.25, 1.5, 2.0):
                variants[speed] = _make_temp_output_path(content_id)
                variant_paths.append(variants[speed])
            return variants

        with (
            patch("app.consumers.content_job_consumer._transcode_to_wav", side_effect=fake_transcode),
            patch("app.consumers.content_job_consumer._extract_duration", AsyncMock(return_value=5.0)),
            patch(
                "app.consumers.content_job_consumer._generate_speed_variants",
                side_effect=fake_generate_speed_variants,
            ),
        ):
            new_url, _ = await _process_audio_item(
                "https://storage.example.com/uploads/lesson/clip.mp3", "content-abc", blob_provider
            )

        assert new_url == "https://storage.example.com/output-container/lesson/clip.wav"
        assert set(uploaded) == {
            "lesson/clip.wav",
            "lesson/clip__speed_0.75.wav",
            "lesson/clip__speed_1.5.wav",
            "lesson/clip__speed_2.0.wav",
        }
        assert len(handles) == 5
        assert all(fh.closed for fh in handles)
        assert not any(os.path.exists(path) for path in variant_paths)


    @pytest.mark.asyncio
    async def test_cancellation_during_variant_upload_propagates_and_cleans_every_temp_file(self) -> None:
        from app.consumers.content_job_consumer import _make_temp_output_path, _process_audio_item

        async def fake_download(url, dest):
            dest.write_bytes(b"raw-mp3-bytes")

        handles = []

        async def fake_upload_file(container, blob_name, data, content_type):
            handles.append(data)
            if len(handles) == 3:
                raise asyncio.CancelledError
            return f"https://storage.example.com/{container}/{blob_name}"

        blob_provider = AsyncMock()
        blob_provider.download_from_url_to_file = AsyncMock(side_effect=fake_download)
        blob_provider.upload_file = AsyncMock(side_effect=fake_upload_file)

        transcode_paths = []

        async def fake_transcode(input_path, output_path):
            transcode_paths.extend([input_path, output_path])
            with open(output_path, "wb") as fh:
                fh.write(b"transcoded-wav-bytes")

        variant_paths = []

        async def fake_generate_speed_variants(input_path, content_id):
            variants = {}
            for speed in (0.75, 1.25, 1.5, 2.0):
                variants[speed] = _make_temp_output_path(content_id)
                variant_paths.append(variants[speed])
            return variants

        with (
            patch("app.consumers.content_job_consumer._transcode_to_wav", side_effect=fake_transcode),
            patch("app.consumers.content_job_consumer._extract_duration", AsyncMock(return_value=5.0)),
            patch(
                "app.consumers.content_job_consumer._generate_speed_variants",
                side_effect=fake_generate_speed_variants,
            ),
            pytest.raises(asyncio.CancelledError),
        ):
            await _process_audio_item(
                "https://storage.example.com/uploads/lesson/clip.mp3", "content-abc", blob_provider
            )

        assert len(handles) == 3
        assert all(fh.closed for fh in handles)
        assert len(variant_paths) == 4
        assert not any(os.path.exists(path) for path in variant_paths)
        assert len(transcode_paths) == 2
        assert not any(os.path.exists(path) for path in transcode_paths)
