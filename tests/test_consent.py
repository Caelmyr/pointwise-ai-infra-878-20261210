import unittest
from voices.captions.service import import_track
from voices.consent.contracts import Level
from voices.consent.rules import agreement, decision, restrict
from voices.consent.service import compare_sheets, initial_review, preview, public_reference
from voices.desk.rehearsal import sample


class TestConsent(unittest.TestCase):
    def setUp(self):
        self.sample = sample()
        self.sheet = agreement(self.sample['consent'])
        self.machine = import_track(self.sample['machine'])

    def test_grants_do_not_cross_purposes(self):
        accepted = decision(self.sheet, 'ida', 'research-desk')
        denied = decision(self.sheet, 'ida', 'transcript-repair')
        self.assertEqual(accepted.level, Level.WINDOW)
        self.assertEqual((denied.level, denied.reason), (Level.NONE, 'unlisted'))

    def test_missing_and_withdrawn_are_distinguished(self):
        unknown = decision(self.sheet, 'new', 'research-desk')
        withdrawn = decision(self.sheet, 'ida', 'research-desk', {'ida'})
        self.assertEqual(unknown.reason, 'unlisted')
        self.assertEqual((withdrawn.level, withdrawn.reason), (Level.NONE, 'withdrawn'))

    def test_index_reference_has_provenance_without_text(self):
        cue = self.machine.cues[-1]
        reference = public_reference(cue, decision(self.sheet, cue.speaker, 'research-desk'))
        self.assertEqual(reference['sha256'], cue.sha256)
        self.assertEqual(reference['end'] - reference['start'], len(self.machine.windows[cue.ref]))
        self.assertNotIn('text', reference)
        self.assertEqual(initial_review([reference]), 'index')

    def test_none_reference_excludes_raw_range(self):
        cue = self.machine.cues[0]
        reference = public_reference(cue, decision(self.sheet, cue.speaker, 'listening-room'))
        self.assertEqual(set(reference), {'track', 'cue', 'visibility'})
        self.assertEqual(initial_review([reference]), 'location')

    def test_companion_sheet_can_only_narrow_access(self):
        companion = agreement({'serial': 'partner', 'grants': {
            'ida': {'research-desk': 'index'}, 'anon': {'research-desk': 'window'}}})
        result = restrict(self.sheet, intersection=companion)
        self.assertEqual(decision(result, 'anon', 'research-desk').level, Level.INDEX)
        report = compare_sheets([self.machine], self.sheet, result, 'research-desk')
        delta = report['supplemental_effect']['desk-tape']
        self.assertEqual(delta['transitions'], {'window_to_index': 1, 'window_to_none': 1})
        self.assertGreater(delta['window_bytes_removed'], 50)
        self.assertEqual(report['eligible_speakers'], 0)

    def test_preview_does_not_double_count_speakers(self):
        track_two = import_track(self.sample['listener'])
        result = preview((self.machine, track_two), self.sheet, 'research-desk')
        self.assertEqual(result['eligible_speakers'], 2)
        self.assertEqual(result['levels'], {'none': 0, 'index': 2, 'window': 4})
        self.assertEqual(result['tracks']['monitor-tape']['eligible_speakers'], 1)
