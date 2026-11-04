import json
import stat
from zipfile import ZipFile

import pytest
from scripts.postgres_bundle import create, stage


@pytest.fixture
def inputs(tmp_path):
    dump = tmp_path / 'source.dump'
    dump.write_bytes(b'PGDMPsynthetic-only')
    media = tmp_path / 'images'
    media.mkdir()
    (media / 'onion.webp').write_bytes(b'synthetic-image')
    settings = tmp_path / 'settings.env'
    settings.write_text('SYNTHETIC_SETTINGS=only\n')
    settings.chmod(0o600)
    return dump, media, settings, tmp_path / 'backup.zip'


def test_private_round_trip(inputs, tmp_path):
    dump, media, settings, output = inputs
    create(*inputs)
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    target = tmp_path / 'recovered'
    stage(output, target)
    for name, source in [('database.dump', dump), ('private.env', settings), ('media/onion.webp', media / 'onion.webp')]:
        assert (target / name).read_bytes() == source.read_bytes()
        assert stat.S_IMODE((target / name).stat().st_mode) == 0o600
    assert stat.S_IMODE(target.stat().st_mode) == 0o700
    with pytest.raises(FileExistsError):
        create(*inputs)
    with pytest.raises(ValueError):
        stage(output, target)


@pytest.mark.parametrize('kind', ['settings-permissions', 'media-link', 'dump-header'])
def test_reject_unsafe_input(inputs, kind):
    dump, media, settings, output = inputs
    if kind == 'settings-permissions':
        settings.chmod(0o644)
    elif kind == 'media-link':
        (media / 'link').symlink_to(settings)
    else:
        dump.write_bytes(b'not-a-dump')
    with pytest.raises(ValueError):
        create(*inputs)
    assert not output.exists()


@pytest.mark.parametrize('kind', ['tamper', 'traversal', 'duplicate', 'missing'])
def test_reject_invalid_bundle(inputs, tmp_path, kind):
    create(*inputs)
    output = inputs[-1]
    with ZipFile(output) as archive:
        content = {n: archive.read(n) for n in archive.namelist()}
    if kind == 'tamper':
        content['media/onion.webp'] = b'altered'
    elif kind == 'traversal':
        content['../outside'] = b'bad'
    elif kind == 'missing':
        del content['private.env']
    with ZipFile(output, 'w') as archive:
        for name, data in content.items():
            archive.writestr(name, data)
        if kind == 'duplicate':
            archive.writestr('database.dump', content['database.dump'])
    target = tmp_path / 'recovered'
    with pytest.raises(ValueError):
        stage(output, target)
    assert not target.exists()
    assert not (tmp_path / 'outside').exists()
