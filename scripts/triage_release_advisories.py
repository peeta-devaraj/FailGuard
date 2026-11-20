"""Build exact-version, per-advisory qualification tables from saved primary data."""

from collections import Counter
import csv
import json
from pathlib import Path

from packaging.version import Version
from qualify_release_m11 import ROOT,OUT,read,write,canonical

LEVELS={'UNKNOWN':0,'LOW':1,'MODERATE':2,'MEDIUM':2,'HIGH':3,'CRITICAL':4}


def range_contains(version,events):
    value=Version(version);active=False
    for event in events:
        if 'introduced' in event:
            active=event['introduced']=='0' or value>=Version(event['introduced'])
        elif 'fixed' in event and active:
            if value<Version(event['fixed']):return True
            active=False
        elif 'last_affected' in event and active:
            if value<=Version(event['last_affected']):return True
            active=False
        elif 'limit' in event and active:
            if value<Version(event['limit']):return True
            active=False
    return active


def version_status(record,name,version):
    entries=[a for a in record.get('affected',[]) if canonical(a['package']['name'])==canonical(name)
             and a['package']['ecosystem']=='PyPI']
    if not entries:return 'package_not_listed',[]
    evidence=[];matches=[]
    for a in entries:
        supported=[r for r in a.get('ranges',[]) if r['type'] in ('ECOSYSTEM','SEMVER')]
        explicit=version in a.get('versions',[])
        range_match=any(range_contains(version,r['events']) for r in supported) if supported else None
        evidence.append({'explicit_version_match':explicit,'range_match':range_match,
                         'ranges':supported})
        if explicit and range_match is False:matches.append('conflict')
        elif explicit or range_match:matches.append('affected')
        elif supported:matches.append('not_affected')
        else:matches.append('unresolved')
    if 'conflict' in matches:return 'metadata_conflict',evidence
    if 'affected' in matches:return 'affected',evidence
    if 'unresolved' in matches:return 'unresolved',evidence
    return 'not_affected',evidence


def applicability(name,title,environment,status):
    low=title.lower();name=canonical(name)
    if status!='affected':return ('REVIEW_METADATA' if status in ('metadata_conflict','unresolved') else 'NOT_AFFECTED',
        'Primary package/range membership does not confirm this exact version.', 'Resolve range/alias disagreement before treating this record as a positive.')
    if name=='torch':return ('UNUSED_API',
        'Requires torch.jit.script on crafted input. No project TorchScript/JIT call was found; ordinary eager Q/BC/GRU inference differs.',
        'No static-site impact. Disclose low-severity match; retain trusted-artifact boundary. Pickle loading is a separate risk, not this CVE.')
    if name=='setuptools':
        if 'macos' in low:return ('PLATFORM_NOT_APPLICABLE',
            'Requires macOS APFS/HFS+ Unicode filename normalization during sdist creation. Observed environments are Windows and Ubuntu.',
            'No block on the ZIP source snapshot or static site. A future macOS sdist needs separate review.')
        if 'windows' in low and 'Windows' not in environment:return ('PLATFORM_NOT_APPLICABLE',
            'Windows-only legacy wheel installer behavior; this exact package version is observed in Linux WSL.',
            'No observed-platform release impact. Do not infer safety of installing this version on another platform.')
        return ('LEGACY_INSTALL_PATH',
            'Requires legacy PackageIndex.download/easy_install or setuptools legacy wheel installation, with crafted package content. Declared setup uses uv and PEP517.',
            'No direct matching call found. Keep legacy installation disabled; not a blocker on non-executing source/static distribution. Do not certify general package installation.')
    if name=='filelock':
        if 'windows' in low:return ('PLATFORM_NOT_APPLICABLE',
            'This exact filelock version is observed in Linux WSL; advisory describes Windows locks or ACL behavior.',
            'No observed-platform impact. Windows and nonstandard filesystems would need their own validation.')
        return ('CONDITIONAL_LOCAL_CACHE',
            'Requires the named lock implementation and an attacker-controlled/shared writable lock path or crafted lock database. No direct filelock API use exists in project code; transitive cache usage remains possible.',
            'No site impact. Keep archival physics offline with a dedicated non-shared cache. Exact transitive lock class and permissions are unverified; no exploit absence claim.')
    if name=='pillow':
        if 'windows' in low:return ('PLATFORM_NOT_APPLICABLE',
            'Windows-specific image rendering path; matched Pillow 12.3.0 is observed in Linux WSL only.',
            'No observed-platform impact. Browser video playback does not invoke Pillow.')
        uncommon=('tiff','fpx','flashpix','gif','pdf','eps','ghostscript','wmf','mic ','spider','tario','mpo','dcx','xbm','msp ','libopenjp2','jpeg 2000','arrow','rank filter','rank filters','imagingexpand','imagingmorph','quantize','image.merge','image.transform')
        if any(t in low for t in uncommon):return ('UNUSED_FORMAT_OR_API',
            'Requires the format/operation named in the advisory title. Declared release images are JPEG/PNG; clips are MP4. Project does not directly call the named specialized operation.',
            'No site impact and no matching supplied format identified. Indirect library behavior is not exhaustively traced. Do not accept untrusted images in the archival environment.')
        return ('TRUSTED_INPUT_ONLY',
            'Image/font parsing or encoding API can be reachable in offline rendering. Supplied images, fonts and frames are trusted/provenance-checked; no image upload service exists.',
            'Potential local-tool exposure if inputs become untrusted. No site impact. Retain archival environment; use a separately reviewed maintained environment for arbitrary media.')
    if name=='certifi':return ('CONDITIONAL_OUTBOUND_TLS',
        'Trust-store advisory applies when historical Python network tooling validates a server chain through the named distrusted CA. Offline rollout/inference does not use network TLS.',
        'No static/source-text impact. Do not recommend historical environment for downloads; retrieve artifacts with maintained host tooling and verify hashes.')
    if name=='idna':return ('CONDITIONAL_NETWORK_INPUT',
        'Requires attacker-controlled or specially crafted domain input to idna.encode. Offline physics has no domain processing; downloader dependencies may use it.',
        'No static-site impact. Arbitrary URLs in historical Python tooling remain out of scope; retrieve pinned artifacts with maintained host tooling.')
    if name in ('requests','urllib3','httpcore2','httpx2'):return ('CONDITIONAL_NETWORK_TOOLING',
        'Requires the network/header/redirect/proxy/stream/multipart behavior named by this advisory. No matching HTTP API is in local controller/selector execution; dependencies may be used for artifact retrieval.',
        'No static-site impact. Exposure is conditional for historical downloads, proxies, credentials or untrusted responses; do not claim that code search proves a dependency path cannot run. Use maintained retrieval tooling.')
    return ('UNRESOLVED','No package-specific applicability classification.','Owner security review needed.')


def workflow(name):
    return {
        'torch':'Current declared BC/GRU/DQN eager inference and training dependency in both observed environments; matched JIT API not used; no Python in deployed site.',
        'setuptools':'Observed build dependency. Version 81.0.0 is the active Windows PEP517 build pin; 78.1.0 is the historical WSL pin. Neither legacy wheel installation nor macOS sdist creation is a release step.',
        'pillow':'Historical WSL rendering/plotting dependency; trusted local images/fonts. Browser displays exported media without Pillow.',
        'filelock':'Historical WSL transitive cache/locking dependency; no direct project import. Exact transitive lock classes not exhaustively traced.',
        'certifi':'Historical WSL outbound HTTPS trust store; not used by offline policy execution or static serving.',
        'idna':'Historical WSL networking dependency; not used by offline policy execution or static serving.'
    }.get(canonical(name),'Historical WSL outbound network dependency, potentially used by artifact/download tooling; no direct controller/selector HTTP path or static-site Python runtime.')


def trigger(aid,title):
    exact={
        'GHSA-7mj9-2mp8-4m2p':'Secure WebSocket wss connection through a SOCKS5 proxy does not start TLS. No WebSocket or SOCKS proxy call exists in project code.',
        'GHSA-rrmf-rvhw-rf47':'Crafted input to torch.jit.script can cause memory corruption. This is not the separate torch.load pickle trust issue.',
        'GHSA-h35f-9h28-mq5c':'Create an sdist on macOS APFS/HFS+ with NFC/NFD colliding names, bypassing MANIFEST.in exclusions.',
        'GHSA-xmj3-9gf7-h52w':'Legacy setuptools Windows wheel installation reads crafted namespace_packages.txt and can escape paths.',
        'GHSA-5rjg-fvgr-3xxf':'Legacy setuptools PackageIndex.download consumes an attacker-controlled package URL/path.',
        'GHSA-9hjg-9r4m-mvj7':'Requests .netrc credential handling with a malicious URL; no absence of owner credentials is assumed.',
        'GHSA-9wx4-h78v-vm56':'Reuse a Requests Session after a first request with verify=False.',
        'GHSA-gc5v-m9x4-r6x2':'Requests extract_zipped_paths reuses an insecure temporary file; needs the utility and local crafted filesystem state.',
        'GHSA-j8r2-6x86-q33q':'Proxy-Authorization can leak on a redirect through affected Requests proxy behavior.',
        'GHSA-8xx6-hgc6-gc2m':'HTTPX2 streams an attacker-controlled compressed response without bounding peak decompression memory.',
        'GHSA-h4x7-gw46-3wm6':'HTTPX2 multipart file Content-Type or custom headers are attacker-controlled and contain header delimiters.',
        'GHSA-pf96-p4fj-6566':'HTTPX2 automatically emits conflicting Content-Length and Transfer-Encoding under the affected request construction.'}
    return exact.get(aid,title)


def compact_ranges(evidence):
    return '; '.join(' '.join(k+'='+str(v) for event in r['events'] for k,v in event.items())
        for a in evidence for r in a['ranges'])


def build():
    records={p.stem:read(p) for p in (OUT/'advisories').glob('*.json')}
    parent={}
    def find(x):
        parent.setdefault(x,x)
        if parent[x]!=x:parent[x]=find(parent[x])
        return parent[x]
    for aid,a in records.items():
        for alias in a.get('aliases',[]):parent[find(alias)]=find(aid)
    groups={}
    for aid in records:groups.setdefault(find(aid),[]).append(aid)
    preferred={aid:sorted(ids,key=lambda x:(not x.startswith('GHSA-'),x))[0] for ids in groups.values() for aid in ids}
    raw=[];issues=[];summaries=[]
    for pair in read(OUT/'package-pairs.json'):
        env='; '.join(e['environment']+' '+e['exact_version'] for e in pair['observed_environments'])
        own=[]
        for aid in pair['advisory_ids']:
            a=records[aid];key=preferred[aid];primary=records[key]
            # Retain every raw ID and its own exact range assessment. Aliases do
            # not inherit affected package membership blindly.
            status,evidence=version_status(a,pair['name'],pair['version'])
            pstatus,pevidence=version_status(primary,pair['name'],pair['version'])
            if a.get('withdrawn'):status='withdrawn'
            severity=primary.get('database_specific',{}).get('severity','UNKNOWN')
            kind,condition,impact=applicability(pair['name'],primary.get('summary',primary.get('details','').split('\n')[0]),env,pstatus)
            item={'package':pair['name'],'normalized_version':pair['version'],'observed_environments':env,
                'advisory_id':aid,'canonical_id':key,'aliases':'; '.join(primary.get('aliases',[])),
                'severity':severity,'severity_basis':key+' database_specific.severity',
                'severity_vectors':json.dumps(primary.get('severity',[]),separators=(',',':')),
                'severity_caveat':('OSV also reports CVSS 3.1 5.3 Medium and CVSS 4.0 1.9 Low; retain both scales. GHSA label is LOW.' if key=='GHSA-rrmf-rvhw-rf47' else 'Canonical GHSA label; raw CVSS vectors retained, not normalized across scoring versions.'),
                'title':primary.get('summary',primary.get('details','').split('\n')[0]),
                'own_exact_version_status':status,'canonical_exact_version_status':pstatus,
                'applicability':kind,'required_conditions':condition,'release_impact':impact,
                'trigger':trigger(key,primary.get('summary','')),'usage':workflow(pair['name']),
                'affected_ranges':compact_ranges(pevidence),
                'source':'https://osv.dev/vulnerability/'+aid,'canonical_source':'https://osv.dev/vulnerability/'+key,
                'raw_range_evidence':evidence,'canonical_range_evidence':pevidence,
                'withdrawn':a.get('withdrawn'),'as_of':'2026-11-20'}
            raw.append(item);own.append(item)
        unique={r['canonical_id']:r for r in own}
        issues.extend(unique.values())
        summaries.append({'package':pair['name'],'version':pair['version'],'observed_environments':env,
            'raw_advisory_records':len(own),'canonical_issues':len(unique),
            'severity_counts':dict(Counter(r['severity'] for r in unique.values())),
            'applicability_counts':dict(Counter(r['applicability'] for r in unique.values())),
            'canonical_IDs':list(unique),'primary_version_statuses':dict(Counter(r['canonical_exact_version_status'] for r in unique.values()))})
    write(OUT/'advisory-triage.json',{'as_of':'2026-11-20','original_matches_preserved':True,'rows':raw,
        'package_summary':summaries,'method':'Every original ID retained; aliases grouped for issue counts; severity from canonical GHSA; both raw and canonical affected ranges checked. Applicability is bounded static workflow analysis, not exploit testing.'})
    for name,rows in (('advisory-triage.csv',raw),('advisory-issues.csv',issues)):
        fields=[k for k in rows[0] if not k.endswith('range_evidence')]
        with (OUT/name).open('w',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fields,extrasaction='ignore');writer.writeheader();writer.writerows(rows)
    print(json.dumps({'raw_package_advisory_rows':len(raw),'canonical_package_issues':len(issues),
        'exact_version_status':dict(Counter(r['canonical_exact_version_status'] for r in issues)),
        'raw_canonical_disagreements':[{'package':r['package'],'id':r['advisory_id'],'raw':r['own_exact_version_status'],'canonical':r['canonical_exact_version_status']} for r in raw if r['own_exact_version_status']!=r['canonical_exact_version_status']],
        'distinct_canonical_IDs':len({r['canonical_id'] for r in issues})},indent=2))


if __name__=='__main__':build()
