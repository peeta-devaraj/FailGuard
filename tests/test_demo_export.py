from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import pytest
from failguard.demo_export import (read,sha,observation_time,decision_time,video_metadata,
    recording_timeline,study_metrics)

ROOT=Path('rescue-lab/public/lab')


def test_pre_control_and_post_control_markers_match_the_source_video_clock():
    assert decision_time(0)==0 and observation_time(1)==0
    assert observation_time(60)==2.95 and decision_time(61)==3.05
    assert observation_time(200)==9.95
    with pytest.raises(ValueError): observation_time(0)
    with pytest.raises(ValueError): decision_time(-1)


def test_exported_causal_scores_and_markers_reconstruct_from_authentic_logs():
    manifest=read(ROOT/'manifest.json')
    for case in manifest['scenarios']:
        exported=read(ROOT/'scenarios'/f"{case['id']}.json")
        for recording in exported['recordings'].values():
            source=read(Path('experiments/evaluation/m9-v1/episodes')/(recording['source']['job_id']+'.json.gz'))
            assert recording_timeline(source,manifest['thresholds'])['points']==recording['points']
            assert all(0<=e['at_s']<=recording['outcome']['duration_s']-.05+1e-8 for e in recording['events'])
            for row,point in zip(source['controls'],recording['points']):
                assert point['scores']==row['scores']['detector_scores']
                assert point['step']/20==point['video_s']
                assert point['observation_frame']==point['step']+1
            assert recording['points'][0]['ratios']['failure_classifier_score'] is None


def test_all_exported_videos_are_identical_to_the_frozen_m9_sources_and_have_matching_metadata():
    for case in read(ROOT/'manifest.json')['scenarios']:
        for recording in read(ROOT/'scenarios'/f"{case['id']}.json")['recordings'].values():
            assert sha(ROOT/recording['video'])==recording['source_sha256']['video']
            assert video_metadata(ROOT/recording['video'],recording['outcome']['controls'])==recording['video_metadata']
            with pytest.raises(ValueError): video_metadata(ROOT/recording['video'],recording['outcome']['controls']+1)


def test_study_headlines_reject_a_corrupted_outcome_instead_of_silently_updating_the_claim():
    report=read('experiments/results/milestone9.json')
    records=[json.loads(s) for s in Path('experiments/evaluation/m9-v1/records.jsonl').read_text().splitlines()]
    independent=read('experiments/results/milestone9-recomputed.json')
    actual=study_metrics(report,records,independent)
    assert actual==read(ROOT/'manifest.json')['study']
    corrupt=deepcopy(records)
    row=next(r for r in corrupt if r['protocol']=='full' and r['population']=='core' and r['family']!='none' and r['method']=='fixed_retry')
    row['success']=False
    with pytest.raises(ValueError): study_metrics(report,corrupt,independent)


def test_exported_primitive_completion_never_overwrites_native_task_failure():
    case=read(ROOT/'scenarios'/f"{read(ROOT/'manifest.json')['scenarios'][0]['id']}.json")
    dqn=case['recordings']['dqn_seed_1']
    assert dqn['outcome']['physical_primitives_completed']==2
    assert dqn['outcome']['task_success'] is False
    assert case['baseline_detection']['advance_alert'] is False


def test_exporter_import_does_not_load_the_simulator_or_evaluation_runner():
    subprocess.run([sys.executable,'-B','-c',"import sys; import failguard.demo_export; assert 'mani_skill' not in sys.modules; assert 'failguard.evaluation_runtime' not in sys.modules"],check=True)


def test_sixty_second_demo_has_true_source_provenance_and_complete_caption_coverage():
    receipt=read(ROOT/'demo/receipt.json')
    assert receipt['duration_s']==60 and receipt['frames']==1200 and receipt['fps']==20
    video_metadata(ROOT/'demo/rescue-lab-60s.mp4',1200)
    assert [s['start_s'] for s in receipt['scenes']]==[0,10,20,30,40,50]
    assert [s['end_s'] for s in receipt['scenes']]==[10,20,30,40,50,60]
    assert all(s['source_speed']==1 for s in receipt['scenes'])
    assert receipt['scenes'][0]['methods']==['no_recovery','fixed_retry']
    assert receipt['scenes'][-1]['recorded_end_states_only']
    for scene in receipt['scenes']:
        for video,digest in zip(scene['source_videos'],scene['source_sha256']): assert sha(ROOT/video)==digest
    vtt=(ROOT/'demo/en.vtt').read_text(encoding='utf-8')
    assert vtt.startswith('WEBVTT') and vtt.count(' --> ')==6 and '00:01:00.000' in vtt
