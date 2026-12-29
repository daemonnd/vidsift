import logging
import re
import tempfile
from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadCancelled, DownloadError

from vidsift.config.models import AppConfig
from vidsift.features.transcript.errors import (TranscriptDownloadError,
                                                TranscriptError,
                                                TranscriptNotFoundError,
                                                VTTFileReadingError)
from vidsift.features.transcript.providers.base import TranscriptProvider
from vidsift.models.video import InvalidVideoError, Video
from vidsift.shared.config_helpers import get_js_runtimes_config
from vidsift.shared.logging.log_event_fields import LogEvent

logger = logging.getLogger(__name__)


class YtDlpTranscriptProvider(TranscriptProvider):
    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config

    def fetch_transcript(self, video_url: str, video_id: str, output_dir: Path) -> None:
        yt_dlp_config = self.config.video_processing.yt_dlp
        """
        Writes the transcript VTT into the per-fetch temporary directory.
        Raises:
            - TranscriptDownloadError
            - TranscriptError
        """
        ydl_opts: dict[str, Any] = {
            "writeautomaticsub": True,
            "writesubtitles": True,
            "subtitlesformat": "vtt",
            "cookiesfrombrowser": tuple([yt_dlp_config.base.cookies_from_browser]),
            "skip_download": True,
            "noplaylist": True,
            "sleep_interval_subtitles": yt_dlp_config.base.sleep_requests,
            "sleep_interval_requests": yt_dlp_config.base.sleep_requests,
            "outtmpl": str(output_dir / "%(id)s.%(lang)s.%(ext)s"),
            "remote-components": "ejs/github",
            "quiet": yt_dlp_config.base.quiet,
            "js_runtimes": get_js_runtimes_config(yt_dlp_config.base.js_runtimes),
            "max_retries": yt_dlp_config.base.max_retries,
        }

        logger.info(
            "Starting transcript provider attempt using yt-dlp.",
            extra={
                "event": LogEvent.TRANSCRIPT_PROVIDER_STARTED,
                "video_id": video_id,
                "provider": "yt_dlp",
            },
        )

        with YoutubeDL(ydl_opts) as ydl:
            try:
                ydl.extract_info(video_url, download=True)
            except DownloadError as e:
                logger.exception(
                    f"Transcript provider failed: {str(e)}",
                    extra={
                        "event": LogEvent.TRANSCRIPT_PROVIDER_FAILED,
                        "video_id": video_id,
                        "provider": "yt_dlp",
                    },
                )
                raise TranscriptDownloadError(str(e))
            except DownloadCancelled as e:
                logger.exception(
                    f"Transcript provider cancelled: {str(e)}",
                    extra={
                        "event": LogEvent.TRANSCRIPT_PROVIDER_FAILED,
                        "video_id": video_id,
                        "provider": "yt_dlp",
                    },
                )
                raise TranscriptDownloadError(str(e))
            except Exception as e:
                logger.exception(
                    f"Transcript provider unknown error: {str(e)}",
                    extra={
                        "event": LogEvent.TRANSCRIPT_PROVIDER_FAILED,
                        "video_id": video_id,
                        "provider": "yt_dlp",
                    },
                )
                raise TranscriptError(str(e))
            except BaseException:
                raise
            else:
                logger.info(
                    "Transcript provider completed successfully.",
                    extra={
                        "event": LogEvent.TRANSCRIPT_PROVIDER_COMPLETED,
                        "video_id": video_id,
                        "provider": "yt_dlp",
                    },
                )

    def find_vtt_file(self, video_id: str, output_dir: Path) -> Path:
        """
        Method to get the path of the vtt transcript file
        Returns the Path
        If it is nonexistent, it raises a TranscriptNotFoundError.
        """
        for tmp_file in output_dir.iterdir():
            if Path(tmp_file).is_file():
                if str(Path(tmp_file)).endswith(".vtt") and str(
                    Path(tmp_file).name
                ).startswith(video_id):
                    return tmp_file
        raise TranscriptNotFoundError(
            f"No .vtt transcript file got found under {output_dir} with the video id {video_id}"
        )

    def convert_vtt_to_str(self, vtt_file: Path):
        """
        Method to convert a .vtt file to a transcript string
        Raises:
        - TranscriptNotFoundError if the transcript file was not found
        - VTTFileReadingError if there were permissions missing to read the file
        """
        try:
            with open(vtt_file) as file:
                vtt_content = file.read()
        except FileNotFoundError:
            raise TranscriptNotFoundError(
                f"No .vtt transcript found under {str(vtt_file)}"
            )
        except PermissionError:
            raise VTTFileReadingError(
                f"Reading permissions are missing for {str(vtt_file)}"
            )
        else:
            vtt_content_list: list[str] = vtt_content.splitlines()
            transcript: list[str] = []
            for line in vtt_content_list:
                if "-->" in line:
                    continue
                if line == "":
                    continue
                if (
                    "WEBVTT" == line
                    or "Kind: captions" == line
                    or "Language: en" == line
                ):
                    continue
                if (
                    "-->" in line
                    or line == ""
                    or line in ["WEBVTT", "Kind: captions", "Language: en"]
                ):
                    continue
                line = re.sub(r"<[^>]+>", "", line)
                try:
                    if line == transcript[-1]:
                        continue
                except IndexError:
                    pass
                transcript.append(line)
            return " ".join(transcript)

    def get_transcript(self, video: Video) -> str:
        """
        High-level transcript fetch method.
        Logs start, failure, and completion.
        Raises:
            - TranscriptError on failure
        """

        try:
            with tempfile.TemporaryDirectory(prefix="vidsift-") as tmp_dir:
                output_dir = Path(tmp_dir)
                self.fetch_transcript(video.url, video.video_id, output_dir)
                transcript_str = self.convert_vtt_to_str(
                    vtt_file=self.find_vtt_file(
                        video_id=video.video_id, output_dir=output_dir
                    )
                )
        except InvalidVideoError:
            raise
        except TranscriptNotFoundError as e:
            logger.warning(
                f"TranscriptNotFoundError: {str(e)}",
                extra={
                    "event": LogEvent.TRANSCRIPT_FETCH_FAILED,
                    "video_id": video.video_id,
                },
            )
            raise TranscriptError(
                f"Failed to get the transcript of {video.video_id} with yt-dlp"
            )
        except TranscriptDownloadError as e:
            logger.warning(
                f"TranscriptDownloadError: Failed to download transcript: {str(e)}",
                extra={
                    "event": LogEvent.TRANSCRIPT_FETCH_FAILED,
                    "video_id": video.video_id,
                },
            )
            raise TranscriptError(
                f"Failed to get the transcript of {video.video_id} with yt-dlp"
            )
        except VTTFileReadingError as e:
            logger.warning(
                f"VTTFileReadingError: Failed to read transcript file: {str(e)}",
                extra={
                    "event": LogEvent.TRANSCRIPT_FETCH_FAILED,
                    "video_id": video.video_id,
                },
            )
            raise TranscriptError(
                f"TranscriptError: Failed to download the transcript of {video.video_id}: {str(e)}"
            )
        except TranscriptError as e:
            logger.warning(
                f"TranscriptError: Failed to fetch transcript: {str(e)}",
                extra={
                    "event": LogEvent.TRANSCRIPT_FETCH_FAILED,
                    "video_id": video.video_id,
                },
            )
            raise
        except Exception as e:
            logger.warning(
                f"Exception: Failed to fetch transcript: {str(e)}",
                extra={
                    "event": LogEvent.TRANSCRIPT_FETCH_FAILED,
                    "video_id": video.video_id,
                },
            )
            raise TranscriptError(
                f"TranscriptError: Failed to download the transcript of {video.video_id}: {str(e)}"
            )
        else:
            return transcript_str

    def get_provider_name(self) -> str:
        return "yt_dlp"
