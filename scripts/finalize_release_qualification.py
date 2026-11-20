"""Prepare a distinct sanitized source derivative and close targeted qualification."""

import ast
from collections import Counter
import copy
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile

from qualify_release_m11 import ROOT,OUT,read,write,sha
from release_m11 import security_text


def report():
    triage=read(OUT/'advisory-triage.json')
    shutil.copy2(OUT/'advisory-triage.csv',ROOT/'docs/advisory_triage.csv')
    descriptions={
        ('certifi','2022.12.7'):'Outbound TLS trust, including distrusted roots. Historical downloader exposure; offline inference does not perform TLS. Use maintained external retrieval, not this trust store.',
        ('filelock','4.1.0'):'14 conditional shared-lock/cache cases; 3 Windows-only cases do not apply to the observed WSL package. Transitive lock classes/permissions remain unverified. No direct project filelock call.',
        ('httpcore2','2.3.0'):'Secure WebSocket via SOCKS5 proxy; no such call in the project. Historical network tooling remains conditional. No browser/site dependency.',
        ('httpx2','2.3.0'):'Response decompression, multipart headers and conflicting framing. Conditional historical downloader/request exposure. Not used by local selector/controller.',
        ('idna','3.4'):'Crafted domains to idna.encode. Historical network input exposure, not local physics or the site.',
        ('pillow','12.3.0'):'33 named format/API cases absent from declared release workflow; 1 Windows-only case outside WSL; 9 input-dependent cases potentially reachable in offline rendering. No browser Pillow runtime. Reject untrusted media in this environment.',
        ('requests','2.28.1'):'Malicious URL/netrc, reused verify=False session, temporary ZIP path and proxy redirects. Conditional historical network tooling. Do not assume credentials or proxies are absent.',
        ('setuptools','78.1.0'):'One legacy PackageIndex.download case; macOS sdist and Windows installer cases do not apply on WSL. No legacy downloader is part of the declared uv/PEP517 workflow.',
        ('setuptools','81.0.0'):'Active Windows PEP517 build pin. macOS-only sdist case is outside the platform. Windows legacy installer requires a different installation path; no such call is in the project. Not a ZIP-source or site runtime blocker.',
        ('torch','2.11.0'):'Both +cu128 Windows and +cpu WSL wheels. Current eager model dependency; matched torch.jit.script API is unused. Pickle loading is a separate trusted-artifact concern.',
        ('urllib3','1.26.13'):'Proxy/redirect authorization, cookies, streaming/chunking and decompression. Conditional historical outbound networking, not an HTTP server or static dependency.'}
    lines=['# M11 targeted release qualification','','Qualified 2026-11-20. No publication, deployment, dependency change, training or new experiment occurred. Existing M11 evidence and original V1/V2 archives remain unchanged.','',
        '**Static site: GO. Qualified research source derivative: GO for disclosed source distribution, subject to owner publication choices. Initial source-review snapshot: NO-GO because of XML hostnames. Original evidence archives: NO-GO for public distribution; keep private.**','',
        '## Advisory triage table','',
        'All eleven exact package/version pairs are confirmed by primary affected ranges. The original 134 package/advisory rows resolve to 89 package/version issue combinations and 87 distinct canonical issues. Severity labels below come from the canonical GHSA; raw CVSS vectors and all aliases remain in the [complete per-advisory table](advisory_triage.csv). That CSV gives every ID, exact wheel/environment, affected range, trigger, applicability and release action. No record was dropped.','',
        '| Exact package/version | Observed environment and declared use | Canonical issues / severity | Advisory IDs | Applicability and release impact |',
        '|---|---|---|---|---|']
    for row in triage['package_summary']:
        key=(row['package'],row['version'])
        env=row['observed_environments'].replace('WSL frozen physics','WSL archival physics').replace('Windows analysis/build','Windows analysis/build')
        severities=', '.join(f'{n} {k.title()}' for k,n in row['severity_counts'].items())
        ids=row['canonical_IDs']
        shown=', '.join('`'+i+'`' for i in ids) if len(ids)<=4 else f'{len(ids)} IDs in the [full table](advisory_triage.csv), including `{ids[0]}`'
        lines.append(f"| {row['package']} {row['version']} | {env} | {row['canonical_issues']}; {severities} | {shown} | {descriptions[key]} |")
    lines+=['',
        'For Torch, the canonical label is Low, while OSV also publishes CVSS 3.1 **5.3 Medium** and CVSS 4.0 **1.9 Low**. This is not a blanket low-risk rating for arbitrary model loading. The [primary JIT record](https://osv.dev/vulnerability/GHSA-rrmf-rvhw-rf47) differs from the separate pickle trust boundary. The [setuptools macOS record](https://osv.dev/vulnerability/GHSA-h35f-9h28-mq5c) and [Windows legacy-installer record](https://osv.dev/vulnerability/GHSA-xmj3-9gf7-h52w) have different platform/precondition requirements.','',
        'No package is patched or exonerated universally. These findings do not block distributing non-executing source or the independent static site with disclosure. They do block an unrestricted production-runtime or safe-general-download claim for the frozen Python environment. No adversarial exploit test was run. A direct-call search does not prove that a transitive library path cannot execute. File-lock class selection, shared-cache permissions, optional codecs and attacker-controlled network responses remain conditional uncertainties.','',
        '## Confirmed privacy findings and source resolution','',
        'Eleven XML test receipts in the initial M11 source snapshot contain the workstation hostname. This is a machine identifier, not a detected credential. The earlier user-path scan missed XML metadata. The initial snapshot remains unchanged and is not the recommended publication copy.','',
        'The new `releases/m11-qualification/failguard-source-qualified.zip` changes only those hostname attributes in result copies, current release documentation, and explicitly listed qualification files. Every original-to-derived hash is recorded in `qualification-derivatives.json`. XML test outcomes, counts, durations and other attributes are independently compared after ignoring hostname only. Historical `publication-copies.json` and all original manifests remain intact.','',
        'The inspected source and site have no detected common credential pattern or private user path. Images have no private EXIF fields; seven video probes have no artist, author, title, comment, location or creation-time field. Software encoder and Matplotlib version tags remain as intended provenance. The existing desktop and demo previews show the application rather than an owner desktop. License author credits are retained and are not misclassified as owner identity.','',
        'The static site has no model/pickle, Python, native executable, WebAssembly or external SVG asset. Its only HTTP URL literals in compiled JavaScript are React documentation and XML namespace identifiers. The application fetches relative manifest/scenario JSON; no telemetry, upload, untrusted HTML insertion or remote model service is configured. This is a bounded asset/source inspection, not a browser-engine security certification.','',
        'Original V1/V2 research ZIPs remain private and excluded from source Git. Their previously recorded machine paths and descriptions are not removed. The qualified source is a publication derivative and cannot replace originals for frozen fingerprint verification. A source-only public checkout cannot recompute all 828 records without authorized private artifact access.','',
        '## Independent static distribution','',
        'The unchanged `releases/m11/rescue-lab-static.zip` is technically GO for static distribution. A new Node-only check performs 30 root/subdirectory resource and byte-range checks. It serves HTML, JavaScript, styles, manifest, scenarios, six original clips, demo, captions and transcript with matching bytes. No Python process, checkpoint, model, physics environment or application API is required. The temporary listener closes at the end. Existing M10 browser behavior and M11 six-test frontend evidence are reused; no rebuild or UI audit is repeated.','',
        'A host still needs normal static MIME types and video range support. Owner authorization, visibility, domain and security-reporting route remain owner choices. None is invented or deployed.','',
        '## Fresh-machine physics verification','',
        'This qualification does not run physics. The missing verification is a clean supported Ubuntu 22.04/Python 3.10 installation with compatible CPU Torch, SAPIEN, MPLib, NumPy, Vulkan/Mesa and external Panda assets. Wheel/OS-package availability, asset retrieval and the full controller configuration must be recorded, not inferred from a successful frontend build. Historical manifests must remain unchanged.','',
        'A separately authorized bounded verification should:','',
        '1. Retrieve trusted frozen artifacts and licensed assets with maintained host tooling, verify their hashes, and provision an isolated environment with a private cache. Record the actual environment and advisory exceptions. A remediated toolchain needs a new environment identity.','2. Construct StackCube-v1/Panda with pd_ee_delta_pos at 20 Hz control and 100 Hz simulation. Compare observation ordering, action scale/bounds, gains, IK configuration and task horizon with the saved full controller descriptor.','3. Cold-restore two existing development snapshots twice and replay twenty unchanged controls per restore, at most eighty controls. Check captured causal observations, controller state, policy queue, monitor history, RNGs and the existing 1e-6 restoration threshold. Do not use new held-out outcomes for tuning.','4. If explicitly authorized, run one predeclared development BC smoke episode of at most 200 controls, preserving failure and video evidence. Native outcomes and physical proxies remain separate. This is a compatibility check, not another efficacy estimate.','',
        'Until then, no fresh-machine physics or bit-identical retraining claim is justified. That limitation does not block the independent static site or a disclosed source release. Private artifact access separately limits complete public record reproducibility.','',
        '## Documentation and owner decisions','',
        'README changes are limited to accurate M11 engineering status, a genuine fixed-retry preview linked to the existing demo, a small architecture overview, and three reproduction tiers. The blocker/release guides distinguish the old snapshot, qualified derivative and private originals. Scientific counts remain fixed retry 36/36, selected DQN 19/36 and no recovery 16/36; no V2 generalization or selector superiority is added.','',
        'The owner must choose repository visibility/name and any host, confirm rightsholder/authorship and attribution, choose a maintainer or private vulnerability-reporting route, and approve the intended source/static distribution scope. No contact or URL is invented. A DOI is optional. Faculty approval is relevant to cross-course submission, not automatically to a source/static release. Original evidence stays private under the present instruction.','',
        'Technical GO is a qualification decision, not publication authorization. Stop after this qualification.']
    (ROOT/'docs/release_qualification.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def xml_without_hostname(data):
    root=ET.fromstring(data)
    for e in root.iter():e.attrib.pop('hostname',None)
    return ET.tostring(root)


def candidate():
    source=ROOT/'releases/m11/source';target=OUT/'source-qualified'
    shutil.copytree(source,target)
    changes=[]
    def record(path,reason):
        prior=source/path;after=target/path
        changes.append({'path':path.as_posix(),'change':reason,
            'initial_M11_copy_sha256':sha(prior) if prior.exists() else None,'qualified_copy_sha256':sha(after)})
    found=read(OUT/'privacy-inspection.json')['source']['findings']
    for item in found:
        relative=Path(item['file'])
        if relative.suffix!='.xml' or not item.get('machine_identifier_count'):continue
        old=(target/relative).read_bytes()
        new=re.sub(rb'\bhostname=(["\'])(.*?)\1',b'hostname="PUBLICATION_REDACTED"',old)
        assert new!=old and xml_without_hostname(old)==xml_without_hostname(new)
        (target/relative).write_bytes(new);record(relative,'Redacted hostname attribute only; XML outcomes and other metadata match exactly.')
    assert len(changes)==11
    for name in ('README.md','docs/release.md','docs/release_blockers.md','docs/release_qualification.md','docs/advisory_triage.csv'):
        p=Path(name);(target/p).parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/p,target/p);record(p,'Current qualification documentation or complete advisory facts. No historical manifest replaced.')
    for name in ('qualify_release_m11.py','triage_release_advisories.py','qualify_static_m11.mjs','finalize_release_qualification.py'):
        p=Path('scripts')/name;shutil.copy2(ROOT/p,target/p);record(p,'New read-only qualification/reproduction tool.')
    p=Path('tests/test_release_qualification.py');shutil.copy2(ROOT/p,target/p);record(p,'New focused qualification checks.')
    write(target/'qualification-derivatives.json',{'date':'2026-11-20','parent_zip_sha256':sha(ROOT/'releases/m11/failguard-source-review.zip'),
        'historical_publication_manifest_unchanged':True,'original_evidence_archives':'private and unchanged','changes':changes})
    bad=[]
    for p in target.rglob('*'):
        if not p.is_file():continue
        if p.stat().st_size>50*1024*1024:bad.append(p.relative_to(target).as_posix()+':large')
        if p.suffix in ('.xml','.py','.md','.json','.csv','.txt','.mjs','.js','.jsx','.html','.vtt','.toml','.lock','.yml','.yaml'):
            text=p.read_text(encoding='utf-8-sig',errors='replace')
            s=security_text(text)
            if s['secret_patterns'] or s['machine_paths']:bad.append(p.relative_to(target).as_posix()+':pattern')
            if not p.relative_to(target).as_posix().startswith('licenses/') and re.search(r'(?:LAPTOP|DESKTOP)-[A-Za-z0-9]+',text):
                bad.append(p.relative_to(target).as_posix()+':hostname')
    assert not bad,bad
    with zipfile.ZipFile(OUT/'failguard-source-qualified.zip','x',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(target.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(target).as_posix())
    with zipfile.ZipFile(OUT/'failguard-source-qualified.zip') as z:
        members={i.filename:{'bytes':i.file_size,'sha256':hashlib.sha256(z.read(i)).hexdigest()} for i in z.infolist()}
        assert z.testzip() is None
    write(OUT/'failguard-source-qualified.zip.manifest.json',members)
    return {'file':'failguard-source-qualified.zip','sha256':sha(OUT/'failguard-source-qualified.zip'),
        'bytes':(OUT/'failguard-source-qualified.zip').stat().st_size,'files':len(members),'XML_hostname_redactions':11,
        'changes_declared':len(changes),'privacy_pattern_findings':bad}


def close():
    report();prepared=candidate()
    old=read(OUT/'protected-m11.json')
    changed=[p for p,h in old.items() if not (ROOT/p).exists() or sha(ROOT/p)!=h]
    assert not changed,changed
    triage=read(OUT/'advisory-triage.json')
    suites=list(ET.parse(OUT/'focused-tests.xml').getroot().iter('testsuite'))
    assert sum(int(s.get('tests','0')) for s in suites)==4
    assert all(int(s.get('failures','0'))==int(s.get('errors','0'))==0 for s in suites)
    assert read(OUT/'static-node-check.json')['status']=='PASS'
    videos=read(OUT/'media-metadata.json')['videos'];assert len(videos)==7
    assert not any(v['review_fields'] for v in videos)
    for pointer,key in (('configs/recovery_selector_v1.json','checkpoint'),('configs/detector_v1.json','detector')):
        p=read(ROOT/pointer);assert sha(ROOT/p[key])==p['sha256']
    doc_links=0
    for name in ('README.md','docs/release.md','docs/release_blockers.md','docs/release_qualification.md'):
        text=(ROOT/name).read_text(encoding='utf-8')
        for value in re.findall(r'\]\(([^)]+)\)',text):
            if value.startswith(('https://','http://','#')):continue
            relative=value.split('#')[0]
            assert (ROOT/name).parent.joinpath(relative).exists(),(name,relative)
            doc_links+=1
    result={'date':'2026-11-20','status':'qualification_complete','published':False,'deployed':False,
        'decisions':{'static_site':'GO: independent unchanged static distribution, subject to owner authorization',
            'initial_source_review':'NO-GO: eleven XML workstation hostnames; preserved unchanged',
            'qualified_source':'GO: disclosed research source derivative, not an unrestricted Python runtime; owner publication choices pending',
            'original_evidence_archives':'NO-GO for public distribution; keep private'},
        'advisory_triage':{'package_version_pairs':11,'rows':len(triage['rows']),
            'canonical_package_version_issues':sum(s['canonical_issues'] for s in triage['package_summary']),
            'canonical_issue_IDs':len({r['canonical_id'] for r in triage['rows']}),
            'full_table':'docs/advisory_triage.csv','primary_records':131,'dependencies_changed':False},
        'privacy':{'initial_source_hostname_files':11,'qualified_source_findings':0,'site_findings':0,
            'private_EXIF_fields':0,'video_sensitive_fields':0,'limitations':'Pattern/metadata/source inspection, not a formal security certification or exhaustive transitive dependency trace.'},
        'preservation':{'existing_M11_files_checked':len(old),'changed_files':changed,
            'original_archives':'all four original ZIP hashes and manifests unchanged','frozen_selector_and_detector':'pointer hashes match',
            'experimental_files_modified':False,'historical_receipts_rewritten':False},
        'verification':{'focused_tests':4,'Node_only_static_checks':30,'videos_probed':7,'current_documentation_links':doc_links,
            'full_milestone_suite_rerun':False,'training_or_physics_controls':0},
        'source_derivative':prepared,'fresh_machine_physics':'Not run; limits physics/retraining reproduction claims, not static/disclosed-source distribution.',
        'owner_decisions':['Repository visibility/name and any host','Rightsholder/authorship/attribution confirmation',
            'Maintainer/security-reporting route','Authorize intended qualified-source/static publication scope; originals remain private'],
        'report':'docs/release_qualification.md','stopped_after':'Targeted M11 qualification; no research milestone or publication.'}
    write(OUT/'qualification.json',result)
    sums=[(p.name,sha(p)) for p in OUT.iterdir() if p.is_file() and p.name not in ('SHA256SUMS','protected-m11.json')]
    (OUT/'SHA256SUMS').write_text(''.join(h+'  '+name+'\n' for name,h in sorted(sums)),encoding='utf-8')
    print(json.dumps({'status':result['status'],'decisions':result['decisions'],'preservation':result['preservation'],'source_derivative':prepared},indent=2))


if __name__=='__main__':close()
