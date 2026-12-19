"""FFmpeg mixing graphs for episode audio."""


def music_mix_filter(volume: float, ducking_ratio: float, final_filter: str) -> str:
    """Mix uploaded music under foreground audio with a sidechain compressor."""
    return (f'[0:a]asplit=2[voice][key];[1:a]volume={volume}[music];'
            f'[music][key]sidechaincompress=threshold=0.02:ratio={ducking_ratio}:attack=100:release=500[ducked];'
            f'[voice][ducked]amix=inputs=2:duration=first:normalize=0,{final_filter}[a]')
