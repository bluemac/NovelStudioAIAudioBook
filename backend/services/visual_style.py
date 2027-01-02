"""Expand built-in visual styles while preserving custom style prompts."""
LIVE_ACTION_FANTASY = 'Live-action fantasy VFX, natural lighting, tactile materials, atmospheric depth, restrained glow'


def is_live_action(style: str) -> bool:
    return style.strip().casefold() == LIVE_ACTION_FANTASY.casefold()


def visual_style_direction(style: str) -> str:
    if not is_live_action(style):
        return style
    return (f'{style}; photorealistic live-action cinematography, believable anatomy and scale, '
            'detailed hair, skin, weathered metal and armor, natural directional lighting and contact shadows, '
            'atmospheric perspective, realistic depth of field and reflections, controlled highlights, '
            'cinematic color grading, clear silhouettes and physically plausible materials; '
            'localized supernatural effects with readable faces, controlled exposure and natural environmental light; '
            'compose the initial moment of the scene before later action or climax, preserving character features')
