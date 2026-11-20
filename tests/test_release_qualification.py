import importlib.util
import sys
from pathlib import Path
import xml.etree.ElementTree as ET


sys.path.insert(0,str(Path('scripts').resolve()))
from triage_release_advisories import range_contains,version_status,applicability


def test_affected_ranges_respect_fixed_last_affected_and_disjoint_intervals():
    events=[{'introduced':'0'},{'fixed':'2.0'},{'introduced':'3.0'},{'last_affected':'3.5'}]
    assert range_contains('1.9',events)
    assert not range_contains('2.0',events)
    assert not range_contains('2.5',events)
    assert range_contains('3.5',events)
    assert not range_contains('3.6',events)


def test_aliases_cannot_inherit_another_packages_affected_range():
    advisory={'affected':[{'package':{'name':'httpx2','ecosystem':'PyPI'},
        'ranges':[{'type':'ECOSYSTEM','events':[{'introduced':'2.6.0'},{'fixed':'2.10.0'}]}]}]}
    assert version_status(advisory,'httpx2','2.3.0')[0]=='not_affected'
    assert version_status(advisory,'httpcore2','2.3.0')[0]=='package_not_listed'


def test_windows_issue_is_not_relabelled_as_linux_exposure():
    state,_,_=applicability('setuptools','Windows path escape via legacy wheel installation',
                            'WSL frozen physics 78.1.0','affected')
    assert state=='PLATFORM_NOT_APPLICABLE'
    state,_,_=applicability('setuptools','Windows path escape via legacy wheel installation',
                            'Windows analysis/build 81.0.0','affected')
    assert state=='LEGACY_INSTALL_PATH'


def test_jit_advisory_is_distinct_from_pickle_loading():
    state,condition,_=applicability('torch','memory corruption','both environments','affected')
    assert state=='UNUSED_API' and 'jit.script' in condition
