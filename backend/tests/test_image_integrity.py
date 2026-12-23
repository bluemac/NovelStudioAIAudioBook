import pytest
from backend.services.image_integrity import snapshot_image_hashes, verify_image_hashes


def test_image_snapshots_detect_changes_missing_files_and_path_escape(tmp_path):
    root=tmp_path/'storage';root.mkdir();image=root/'scene.png';image.write_bytes(b'first')
    paths={'1':'scene.png','2':'scene.png'}
    expected=snapshot_image_hashes(root,paths)
    assert expected['1']==expected['2']
    verify_image_hashes(root,paths,expected)
    image.write_bytes(b'other')
    with pytest.raises(ValueError,match='changed since this job was queued'):
        verify_image_hashes(root,paths,expected)
    with pytest.raises(ValueError,match='snapshot is invalid'):
        verify_image_hashes(root,paths,{'1':expected['1']})
    image.unlink()
    with pytest.raises(ValueError,match='unavailable'):
        snapshot_image_hashes(root,paths)
    outside=tmp_path/'outside.png';outside.write_bytes(b'private')
    image.symlink_to(outside)
    with pytest.raises(ValueError,match='unavailable'):
        snapshot_image_hashes(root,paths)


def test_image_hashing_preserves_cancellation(tmp_path):
    image=tmp_path/'large.png';image.write_bytes(b'x' * (2 * 1024 * 1024))
    calls=[]
    def cancel():
        calls.append(True)
        if len(calls) == 2: raise InterruptedError('Cancelled by user')
    with pytest.raises(InterruptedError,match='Cancelled'):
        snapshot_image_hashes(tmp_path,{'1':'large.png'},cancel)
    assert len(calls)==2
