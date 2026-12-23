"""Local camera motion for still illustrations."""
import math


def validate_parallax_dimensions(illustration, mask):
    """Check alignment without decoding a full image or trusting file paths."""
    from PIL import Image
    try:
        with Image.open(illustration) as source_image, Image.open(mask) as mask_image:
            if source_image.size != mask_image.size:
                raise ValueError('The parallax mask must have the same pixel dimensions as its illustration')
    except OSError as exc:
        raise ValueError('The parallax illustration or mask is invalid') from exc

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


def masked_parallax_graph(camera: str, width: int, height: int, duration: float,
                          transition: str, particles: bool = False, animated_lighting: bool = False) -> str:
    """Move a user-masked foreground relative to the still background.

    Input 0 is the illustration, input 1 is its matching grayscale mask, and
    optional input 2 is the particle layer. White selects the foreground.
    This is a manual two-layer approximation, not automatic depth estimation.
    """
    if not math.isfinite(duration) or duration <= 0 or width <= 0 or height <= 0:
        raise ValueError('Parallax needs positive dimensions and duration')
    camera_chain = camera_filter(camera, width, height, duration)
    filters = [f'[0:v]split=2[bgsrc][fgsrc]',
               f'[bgsrc]{camera_chain}[base]',
               f'[fgsrc]{camera_chain},format=rgba[fg]',
               f'[1:v]{camera_chain},format=gray[mask]',
               '[fg][mask]alphamerge[front]',
               "[base][front]overlay=x='W*0.012*sin(t*0.8)':y=0:shortest=1[parallax]"]
    if particles:
        filters += [f'[2:v]scale={width}:{height},format=rgba,split=2[p1][p2]',
                    "[parallax][p1]overlay=x=0:y='-mod(t*12,H)':shortest=1[v1]",
                    "[v1][p2]overlay=x=0:y='H-mod(t*12,H)':shortest=1[composite]"]
        base = 'composite'
    else:
        base = 'parallax'
    lighting = "eq=brightness='0.035*sin(t*0.6)':eval=frame," if animated_lighting else ''
    filters.append(f'[{base}]{lighting}{transition_filter(transition, duration)},format=yuv420p[v]')
    return ';'.join(filters)


def visual_crossfade_graph(durations: list[float], overlaps: list[float]) -> str:
    """Blend into the next scene without moving the episode's audio timeline.

    Each incoming image is extended backwards with its first frame. The blend
    consumes that extension, so the actual next clip still starts at its
    original boundary. Inputs begin at index 1; index 0 is the assembled audio.
    """
    if len(overlaps) != len(durations) - 1 or not durations:
        raise ValueError('Expected one transition per scene boundary')
    if any(not math.isfinite(seconds) or seconds <= 0 for seconds in durations):
        raise ValueError('Scene durations must be positive finite numbers')
    if any(not math.isfinite(overlap) for overlap in overlaps):
        raise ValueError('Scene crossfades must be finite numbers')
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


def visual_cuts_graph(cameras: list[str], starts: list[float], width: int, height: int, duration: float, transition: str, particles: bool = False, animated_lighting: bool = False) -> str:
    """Build consecutive image cuts, preserving the measured scene duration."""
    if (not math.isfinite(duration) or duration <= 0 or not starts or
            any(not math.isfinite(start) or start < 0 for start in starts) or
            starts[0] != 0 or len(starts) != len(cameras) or
            starts != sorted(set(starts)) or starts[-1] >= duration):
        raise ValueError('Visual cuts must begin at zero and fit within the measured scene')
    filters = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else duration
        filters.append(f'[{index}:v]{camera_filter(cameras[index], width, height, end-start)},trim=duration={end-start:.6f},setpts=PTS-STARTPTS[v{index}]')
    filters.append(''.join(f'[v{index}]' for index in range(len(starts))) + f'concat=n={len(starts)}:v=1:a=0[sequence]')
    if particles:
        filters += [f'[{len(starts)}:v]scale={width}:{height},format=rgba,split=2[p1][p2]',
                    "[sequence][p1]overlay=x=0:y='-mod(t*12,H)':shortest=1[v1]",
                    "[v1][p2]overlay=x=0:y='H-mod(t*12,H)':shortest=1[composite]"]
        base = 'composite'
    else:
        base = 'sequence'
    lighting = "eq=brightness='0.035*sin(t*0.6)':eval=frame," if animated_lighting else ''
    filters.append(f'[{base}]{lighting}{transition_filter(transition, duration)}[v]')
    return ';'.join(filters)


def overlapping_scenes_graph(durations: list[float], overlaps: list[float]) -> str:
    """Assemble synchronized audio and video with actual timeline overlaps.

    Inputs are scene clips. Speech safety is checked against measured segments
    before this graph is used. Adjacent transitions must not overlap each other.
    """
    if not durations or len(overlaps) != len(durations)-1:
        raise ValueError('Expected one overlap per scene boundary')
    if any(not math.isfinite(value) for value in [*durations, *overlaps]):
        raise ValueError('Scene durations and overlaps must be finite numbers')
    for index, seconds in enumerate(durations):
        incoming=overlaps[index-1] if index else 0
        outgoing=overlaps[index] if index < len(overlaps) else 0
        if seconds <= 0 or incoming < 0 or outgoing < 0 or incoming+outgoing >= seconds:
            raise ValueError(f'Scene {index+1} is too short for its transitions')
    filters=[]
    for index, seconds in enumerate(durations):
        filters.append(f'[{index}:v]fps=24,settb=AVTB,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=1,trim=duration={seconds:.6f},setpts=PTS-STARTPTS[v{index}]')
        filters.append(f'[{index}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=pad_dur=1,atrim=duration={seconds:.6f},asetpts=PTS-STARTPTS[a{index}]')
    elapsed=durations[0]; video='v0'; audio='a0'
    for index, overlap in enumerate(overlaps, start=1):
        vnext=f'joinedv{index}'; anext=f'joineda{index}'
        if overlap:
            filters.append(f'[{video}][v{index}]xfade=transition=fade:duration={overlap:.6f}:offset={elapsed-overlap:.6f}[{vnext}]')
            filters.append(f'[{audio}][a{index}]acrossfade=d={overlap:.6f}:c1=tri:c2=tri[{anext}]')
        else:
            filters.append(f'[{video}][v{index}]concat=n=2:v=1:a=0[{vnext}]')
            filters.append(f'[{audio}][a{index}]concat=n=2:v=0:a=1[{anext}]')
        elapsed+=durations[index]-overlap; video=vnext; audio=anext
    filters.append(f'[{video}]trim=duration={elapsed:.6f},format=yuv420p[outv]')
    filters.append(f'[{audio}]atrim=duration={elapsed:.6f},alimiter=limit=0.95:level=0:latency=1[outa]')
    return ';'.join(filters)
