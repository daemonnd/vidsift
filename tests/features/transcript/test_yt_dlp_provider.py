from pathlib import Path

from vidsift.config.loader import load_config
from vidsift.features.transcript.providers import yt_dlp_provider
from vidsift.features.transcript.providers.yt_dlp_provider import (
    YtDlpTranscriptProvider,
)
from vidsift.models.video import Video


def test_transcript_files_are_isolated_and_cleaned_up(monkeypatch):
    config = load_config(Path("tests/fakes/fake_config.toml"))
    output_dirs = []

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options
            output_dirs.append(Path(options["outtmpl"]).parent)

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

        def extract_info(self, video_url, download):
            transcript_file = output_dirs[-1] / "abcdefghijk.en.vtt"
            transcript_file.write_text(
                "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nTranscript text\n"
            )

    monkeypatch.setattr(yt_dlp_provider, "YoutubeDL", FakeYoutubeDL)
    provider = YtDlpTranscriptProvider(config)
    video = Video(
        title="Test video",
        url="https://www.youtube.com/watch?v=abcdefghijk",
        author="Test channel",
        channel_id="UC9x0AN7BWHpCDHSm9NiJFJQ",
        published="today",
        video_id="abcdefghijk",
    )

    assert provider.get_transcript(video) == "Transcript text"
    assert provider.get_transcript(video) == "Transcript text"
    assert output_dirs[0] != output_dirs[1]
    assert not output_dirs[0].exists()
    assert not output_dirs[1].exists()
