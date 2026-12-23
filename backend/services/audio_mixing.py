"""FFmpeg mixing graphs for episode audio."""


def music_mix_filter(volume: float, ducking_ratio: float, final_filter: str) -> str:
    """Mix uploaded music under foreground audio with a sidechain compressor."""
    return (f'[0:a]asplit=2[voice][key];[1:a]volume={volume}[music];'
            f'[music][key]sidechaincompress=threshold=0.02:ratio={ducking_ratio}:attack=100:release=500[ducked];'
            f'[voice][ducked]amix=inputs=2:duration=first:normalize=0,{final_filter}[a]')


def multitrack_music_filter(clips: list[dict], has_base: bool, base_volume: float, ducking_ratio: float, final_filter: str) -> str:
    """Build a music bus with scene-relative clips placed on the episode clock."""
    filters = ['[0:a]asplit=2[voice][key]']
    labels = []
    if has_base:
        filters.append(f'[1:a]volume={base_volume}[base]')
        labels.append('[base]')
    first = 2 if has_base else 1
    for index, clip in enumerate(clips):
        chain = ['aresample=44100', 'aformat=channel_layouts=stereo', f"atrim=duration={clip['duration']:.6f}", 'asetpts=PTS-STARTPTS', f"volume={clip['volume']}"]
        if clip['fade_in']:
            chain.append(f"afade=t=in:st=0:d={clip['fade_in']:.6f}")
        if clip['fade_out']:
            chain.append(f"afade=t=out:st={clip['duration']-clip['fade_out']:.6f}:d={clip['fade_out']:.6f}")
        chain.append(f"adelay={round(clip['start'] * 1000)}:all=1")
        filters.append(f'[{first+index}:a]{",".join(chain)}[music{index}]')
        labels.append(f'[music{index}]')
    if not labels: raise ValueError('At least one music input is required')
    filters.append(''.join(labels) + f'amix=inputs={len(labels)}:duration=longest:normalize=0[bus]')
    filters.append(f'[bus][key]sidechaincompress=threshold=0.02:ratio={ducking_ratio}:attack=100:release=500[ducked]')
    filters.append(f'[voice][ducked]amix=inputs=2:duration=first:normalize=0,{final_filter}[a]')
    return ';'.join(filters)
