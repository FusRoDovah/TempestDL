"""Which handler produces which kind of task."""

from tempestdl.core.models import TaskKind
from tempestdl.pipeline.audio import AudioHandler
from tempestdl.pipeline.base import Handler
from tempestdl.pipeline.cutter import CutHandler
from tempestdl.pipeline.video import VideoHandler

HANDLERS: dict[TaskKind, Handler] = {
    TaskKind.SPOTIFY_TRACK: AudioHandler(),
    TaskKind.YT_AUDIO: AudioHandler(),
    TaskKind.YT_VIDEO: VideoHandler(),
    TaskKind.CUT: CutHandler(),
}
