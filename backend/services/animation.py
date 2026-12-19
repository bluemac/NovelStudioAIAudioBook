"""Local camera motion for still illustrations."""
import math

def camera_filter(instruction: str, width: int, height: int, duration: float) -> str:
    text = instruction.casefold()
    frames = max(1, math.ceil(duration * 24))
    base = f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}'
    center_x = 'iw/2-iw/zoom/2'
    center_y = 'ih/2-ih/zoom/2'
    if 'static' in text or 'locked' in text:
        zoom, x, y = '1', '0', '0'
    elif 'pan left' in text:
        zoom, x, y = '1.1', f'(iw-iw/zoom)*(1-min(on/{frames},1))', center_y
    elif 'pan right' in text:
        zoom, x, y = '1.1', f'(iw-iw/zoom)*min(on/{frames},1)', center_y
    elif 'shake' in text:
        amount = max(3, width // 160)
        zoom = '1.1'
        x = f'max(0,min(iw-iw/zoom,{center_x}+{amount}*sin(on*2)))'
        y = f'max(0,min(ih-ih/zoom,{center_y}+{amount}*cos(on*2.3)))'
    elif 'zoom out' in text:
        zoom, x, y = f'max(1,1.1-0.1*on/{frames})', center_x, center_y
    else:
        zoom, x, y = f'min(1.08,1+0.08*on/{frames})', center_x, center_y
    return f"{base},zoompan=z='{zoom}':x='{x}':y='{y}':d=1:s={width}x{height}:fps=24,format=yuv420p"


def transition_filter(transition: str, duration: float) -> str:
    """Fade to black within a scene without changing its duration."""
    if transition == 'cut': return 'null'
    if transition != 'fade': raise ValueError('Unsupported scene transition')
    fade = min(0.35, max(0.0, duration / 4))
    start_out = max(0.0, duration - fade)
    return f'fade=t=in:st=0:d={fade:.6f},fade=t=out:st={start_out:.6f}:d={fade:.6f}'


def visual_crossfade_graph(durations: list[float], overlaps: list[float]) -> str:
    """Blend into the next scene without moving the episode's audio timeline.

    Each incoming image is extended backwards with its first frame. The blend
    consumes that extension, so the actual next clip still starts at its
    original boundary. Inputs begin at index 1; index 0 is the assembled audio.
    """
    if len(overlaps) != len(durations) - 1 or not durations:
        raise ValueError('Expected one transition per scene boundary')
    filters = []
    for index, seconds in enumerate(durations):
        padding = overlaps[index - 1] if index else 0
        filters.append(
            f'[{index + 1}:v]fps=24,settb=AVTB,setpts=PTS-STARTPTS,'
            f'tpad=stop_mode=clone:stop_duration=1,trim=duration={seconds:.6f},'
            f'tpad=start_mode=clone:start_duration={padding:.6f},setpts=PTS-STARTPTS[v{index}]'
        )
    elapsed = durations[0]
    current = 'v0'
    for index, overlap in enumerate(overlaps, start=1):
        if overlap < 0 or overlap > durations[index - 1]:
            raise ValueError(f'Scene {index} visual crossfade exceeds its measured duration')
        target = f'joined{index}'
        if overlap:
            filters.append(f'[{current}][v{index}]xfade=transition=fade:duration={overlap:.6f}:offset={elapsed-overlap:.6f}[{target}]')
        else:
            filters.append(f'[{current}][v{index}]concat=n=2:v=1:a=0[{target}]')
        current = target
        elapsed += durations[index]
    filters.append(f'[{current}]tpad=stop_mode=clone:stop_duration=1,trim=duration={elapsed:.6f},format=yuv420p[outv]')
    return ';'.join(filters)
