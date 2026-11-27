import base64
import hashlib
import io
import json
import tarfile
from unittest.mock import patch
import pytest
import monaco_install as mi
import main as core


def package(extra=None):
    bio=io.BytesIO()
    with tarfile.open(fileobj=bio,mode='w:gz') as tar:
        items={'package/min/vs/loader.js':b'loader','package/min/vs/editor/editor.main.js':b'editor','package/LICENSE':b'license'}
        items.update(extra or {})
        for name,data in items.items():
            entry=tarfile.TarInfo(name);entry.size=len(data);tar.addfile(entry,io.BytesIO(data))
    return bio.getvalue()


def meta(raw):
    return json.dumps({'name':'monaco-editor','version':mi.VERSION,'dist':{'tarball':mi.TARBALL,'integrity':'sha512-'+base64.b64encode(hashlib.sha512(raw).digest()).decode()}}).encode()


def test_install(tmp_path):
    root=tmp_path/'monaco/vs';raw=package()
    with patch.object(mi,'download',side_effect=[meta(raw),raw]) as d:
        mi.install(root);assert mi.ready(root);assert (root/'LICENSE.txt').read_bytes()==b'license'
        mi.install(root);assert d.call_count==2


def test_checksum(tmp_path):
    root=tmp_path/'monaco/vs';raw=package()
    with patch.object(mi,'download',side_effect=[meta(raw),raw+b'!']),pytest.raises(core.SyncError,match='完整性'):
        mi.install(root)
    assert not root.exists()


def test_traversal(tmp_path):
    root=tmp_path/'monaco/vs';raw=package({'package/min/vs/../../escape.js':b'bad'})
    with patch.object(mi,'download',side_effect=[meta(raw),raw]),pytest.raises(core.SyncError,match='不安全'):
        mi.install(root)
    assert not root.exists() and not (tmp_path/'escape.js').exists()


def test_preserve_existing_partial_on_failure(tmp_path):
    root=tmp_path/'monaco/vs';root.mkdir(parents=True);(root/'loader.js').write_text('previous')
    raw=package({'package/min/vs/../escape.js':b'bad'})
    with patch.object(mi,'download',side_effect=[meta(raw),raw]),pytest.raises(core.SyncError):mi.install(root)
    assert (root/'loader.js').read_text()=='previous'
