"""Generate synthetic offline audio fixtures; PyAV is needed only for regeneration."""

from pathlib import Path
import wave

import av
import numpy as np


ROOT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "audio"
RATE = 48000
SECONDS = 4
FORMATS = (
    ("m4a", "ipod", "aac"),
    ("mp4", "mp4", "aac"),
    ("aac", "adts", "aac"),
    ("adts", "adts", "aac"),
    ("wma", "asf", "wmav2"),
    ("mp3", "mp3", "libmp3lame"),
    ("flac", "flac", "flac"),
    ("ogg", "ogg", "vorbis"),
)


def samples() -> np.ndarray:
    t = np.arange(RATE * SECONDS, dtype=np.float64) / RATE
    phase = np.empty_like(t)
    for second in range(SECONDS):
        segment = slice(second * RATE, (second + 1) * RATE)
        phase[segment] = 2 * np.pi * (400 + 200 * second) * t[segment]
    return (0.4 * np.sin(phase)).astype(np.float32)


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    mono = samples()
    stereo = np.stack((mono, mono))
    with wave.open(str(ROOT / "tones.wav"), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes((stereo.T * 32767).astype("<i2").tobytes())
    for extension, container, codec in FORMATS:
        path = ROOT / f"tones.{extension}"
        with av.open(str(path), mode="w", format=container) as output:
            stream = output.add_stream(codec, rate=RATE)
            if codec == "vorbis":
                stream.codec_context.options = {"strict": "experimental"}
            stream.codec_context.layout = "stereo"
            stream.codec_context.bit_rate = 96000
            for start in range(0, len(mono), 1024):
                frame = av.AudioFrame.from_ndarray(
                    stereo[:, start:start + 1024], format="fltp", layout="stereo"
                )
                frame.sample_rate = RATE
                for packet in stream.encode(frame):
                    output.mux(packet)
            for packet in stream.encode(None):
                output.mux(packet)
        print(path.name, path.stat().st_size)


if __name__ == "__main__":
    main()
