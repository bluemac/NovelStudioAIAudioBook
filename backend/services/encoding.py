"""Explicit H.264 encoding settings; no hardware probing or process execution."""

def video_encoder_args(encoder: str, quality: str, resolution: str) -> list[str]:
    if quality not in ('fast', 'balanced', 'high'):
        raise ValueError('Invalid render quality')
    if encoder == 'libx264':
        preset, crf = {'fast': ('ultrafast', '23'), 'balanced': ('veryfast', '21'), 'high': ('medium', '18')}[quality]
        return ['-c:v', 'libx264', '-preset', preset, '-crf', crf]
    if encoder == 'h264_videotoolbox':
        # VideoToolbox does not implement x264 preset/CRF options. Choose an
        # explicit approximate bitrate; availability depends on FFmpeg and macOS.
        if resolution not in ('preview', '720p', '1080p', '4k'):
            raise ValueError('Invalid render resolution')
        base = {'preview': 1, '720p': 4, '1080p': 8, '4k': 24}[resolution]
        multiplier = {'fast': 0.75, 'balanced': 1, 'high': 1.5}[quality]
        return ['-c:v', 'h264_videotoolbox', '-b:v', f'{round(base * multiplier * 1000)}k']
    raise ValueError('Unsupported video encoder')
