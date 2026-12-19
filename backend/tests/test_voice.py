from backend.providers import media

def test_local_delivery_controls_do_not_change_spoken_text(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(media.shutil, 'which', lambda executable: '/usr/bin/espeak-ng' if executable == 'espeak-ng' else None)
    monkeypatch.setattr(media.subprocess, 'run', lambda command, **kwargs: calls.append((command, kwargs)))
    media.speech('Keep the gate closed.', 'en-us', tmp_path / 'voice.wav', 'whispering')
    command, options = calls[0]
    assert options['input'] == 'Keep the gate closed.'
    assert '--stdin' in command and command[command.index('-a') + 1] == '45'
    assert 'whispering' not in options['input']
    media.speech('Keep the gate closed.', 'en-us', tmp_path / 'faster.wav', 'whispering', speed=1.2)
    faster_command, faster_options = calls[1]
    assert int(faster_command[faster_command.index('-s') + 1]) > int(command[command.index('-s') + 1])
    assert faster_options['input'] == options['input']
