import importlib.util
from pathlib import Path


def load(name):
    spec=importlib.util.spec_from_file_location(name,Path('scripts')/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def test_publication_copy_redacts_machine_paths_without_changing_results():
    r=load('release_m11');machine='C:'+chr(92)+'Users'+chr(92)+'example'+chr(92)+'project'
    original='{"successes":36,"source":"'+machine+'"}'
    copy=r.sanitize(original)
    assert '"successes":36' in copy and '<LOCAL_PATH>' in copy
    assert machine in original and not r.security_text(copy)['machine_paths']


def test_secret_patterns_are_detected_without_disclosing_values():
    r=load('release_m11');secret='gh'+'p_'+'x'*36
    assert r.security_text(secret)['secret_patterns']==1
    assert r.security_text('sha256: '+'a'*64)['secret_patterns']==0


def test_native_flags_do_not_treat_nonempty_false_lists_as_success():
    r=load('verify_release_evidence')
    assert r.native([[False]]) is False and r.native([True]) is True


def test_archive_member_hashes_match_original_bytes(tmp_path):
    r=load('release_m11');source=tmp_path/'trace.json';source.write_bytes(b'{"success":false}')
    target=tmp_path/'archive.zip';r.zip_paths(target,[(source,'experiments/trace.json')])
    import hashlib,zipfile
    with zipfile.ZipFile(target) as z:
        assert hashlib.sha256(z.read('experiments/trace.json')).hexdigest()==r.sha(source)


def test_frozen_site_paths_support_static_subdirectory_hosting():
    config=Path('rescue-lab/vite.config.js').read_text()
    assert "base:'./'" in config
    html=Path('rescue-lab/dist/index.html').read_text(encoding='utf-8')
    assert 'src="./assets/' in html
