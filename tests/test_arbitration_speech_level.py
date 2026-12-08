"""Selection regressions from 2026-12-06; measurements contain no speech/audio."""
import json,unittest
from unittest.mock import Mock,patch
import test_speaker_arbitration as base
from speaker_arbitration import rank_candidates,speech_level,factory

class SpeechLevelTests(unittest.TestCase):
    setUp=base.ArbitrationTests.setUp
    row=base.ArbitrationTests.row
    decisions=base.ArbitrationTests.decisions

    def measured(self,name,level,snr,clipping=0):
        row=self.row(name,level=level)
        row['metrics'].update(snr_db=snr,clipping=clipping)
        return row

    def test_recorded_office_trials_choose_office_despite_quieter_bathroom(self):
        for offset,values in enumerate(((-17.92,19.09,0,-21.69,25.56,0),
                                       (-11.54,25.95,.0064,-16.23,30.33,0))):
            ol,os,oc,bl,bs,bc=values
            office=self.measured('office',ol,os,oc);bath=self.measured('bath',bl,bs,bc)
            for row in (office,bath):
                row['started']+=offset*10;row['token']+=str(offset)
            self.store.update([office,bath],now=100.3+offset*10)
            decision=self.decisions()[0]
            self.assertEqual(decision['winner'],'office')
            self.assertEqual(decision['candidates'][0]['selection_basis'],'speech_level')

    def test_recorded_near_bathroom_trial_retains_quality_comparison(self):
        self.store.update([self.measured('office',-12.1,21.81,.0046),
                           self.measured('bath',-12.25,26.72,.0156)],now=100.3)
        self.assertEqual(self.decisions()[0]['winner'],'bath')
        self.assertEqual(self.decisions()[0]['candidates'][0]['selection_basis'],'signal_quality')

    def test_very_loud_but_noisy_signal_does_not_override_clean_voice(self):
        self.store.update([self.measured('noise',-5,6),self.measured('voice',-30,25)],now=100.3)
        self.assertEqual(self.decisions()[0]['winner'],'voice')

    def test_distorted_signal_does_not_get_a_level_override(self):
        self.store.update([self.measured('clipped',-2,20,.3),self.measured('clean',-20,30)],now=100.3)
        self.assertEqual(self.decisions()[0]['winner'],'clean')

    def test_measured_gain_correction_removes_hardware_level_advantage(self):
        quiet=self.measured('quiet',-20,30);boosted=self.measured('boosted',-10,25)
        boosted['metrics']['microphone_gain_db']=12
        self.store.update([quiet,boosted],now=100.3)
        self.assertEqual(self.decisions()[0]['winner'],'quiet')
        self.assertEqual(speech_level(boosted['metrics']),-22)

    def test_common_gain_shift_does_not_change_ranking_or_margin(self):
        members=[dict(self.measured('a',-12,22)['metrics'],speaker_id='a'),
                 dict(self.measured('b',-18,30)['metrics'],speaker_id='b')]
        first,basis=rank_candidates(members)
        shifted=[dict(m,level_db=m['level_db']-20) for m in members]
        second,other=rank_candidates(shifted)
        self.assertEqual(basis,other)
        self.assertEqual([m['speaker_id'] for _,m in first],[m['speaker_id'] for _,m in second])
        self.assertAlmostEqual(first[0][0]-first[1][0],second[0][0]-second[1][0])

    def test_no_priority_from_device_name_or_input_order(self):
        for names in (('bathroom','office'),('office','bathroom')):
            members=[dict(self.measured(names[0],-12,22)['metrics'],speaker_id=names[0]),
                     dict(self.measured(names[1],-18,30)['metrics'],speaker_id=names[1])]
            for sequence in (members,list(reversed(members))):
                self.assertEqual(rank_candidates(sequence)[0][0][1]['speaker_id'],names[0])

    def test_gain_configuration_is_scoped_and_invalid_values_are_ignored(self):
        key='5555666677778888'
        for value,expected in ((4,4),(True,0),(100,0),('4',0),(float('nan'),0)):
            (self.app/'speaker_arbitration.json').write_text(json.dumps({'mode':'shadow','microphone_gain_db':{key:value}}))
            with patch('speaker_arbitration.Reporter',return_value=Mock()):
                make=factory(self.app,speaker_id=key)
                self.assertEqual(make().microphone_gain_db,expected)

    def test_short_loud_burst_is_not_a_candidate(self):
        burst=self.measured('burst',-2,20);burst['metrics']['voice_ms']=36
        self.store.update([burst,self.measured('voice',-25,30)],now=100.3)
        self.assertEqual(self.decisions()[0]['winner'],'voice')

    def unequal_samples(self):
        bath=self.measured('bath',-17.22,17.29)
        office=self.measured('office',-21.62,12.62)
        bath['metrics'].update(voice_ms=432,capture_finished=False,eligible_mono=101.81,first_voice_ms=1737.65)
        office['metrics'].update(voice_ms=144,capture_finished=False,eligible_mono=102.106,first_voice_ms=1795.87)
        office['started']=100.223
        return bath,office

    def test_recorded_unequal_samples_wait_for_office_before_committing(self):
        bath,office=self.unequal_samples()
        self.store.update([bath,office],now=102.178)
        self.assertEqual(self.decisions(),[])
        office['metrics'].update(voice_ms=324,level_db=-12.8,snr_db=21.43,clipping=.0052)
        self.store.update([office],now=102.35)
        self.assertEqual(self.decisions()[0]['winner'],'office')

    def test_partial_decoder_wait_is_bounded_even_without_more_samples(self):
        self.store.update(self.unequal_samples(),now=102.178)
        self.store.update([],now=102.407)
        self.assertEqual(self.decisions()[0]['winner'],'bath')

    def test_finished_short_sample_does_not_wait_for_impossible_extra_audio(self):
        bath,office=self.unequal_samples();office['metrics']['capture_finished']=True
        self.store.update([bath,office],now=102.178)
        self.assertEqual(self.decisions()[0]['winner'],'bath')
