"""Structural compatibility matrix; this does not certify textbook accuracy."""
import pytest
from punjab_test_studio.core import generate_paper
from punjab_test_studio.core.catalog import subjects_of
from punjab_test_studio.core.constants import LEVEL_ORDER, PRESETS


@pytest.mark.parametrize('level,subject', [(level, subject) for level in LEVEL_ORDER for subject in subjects_of(level)])
@pytest.mark.parametrize('preset', list(PRESETS))
@pytest.mark.parametrize('medium', ['English Medium', 'Urdu Medium'])
def test_legacy_structure_across_catalogue(level, subject, preset, medium):
    mcq, short, long = PRESETS[preset]
    paper = generate_paper(level, subject, medium=medium, mcq_count=mcq, short_count=short, long_count=long)
    assert tuple(len(paper[k]) for k in ('mcqs', 'shorts', 'longs')) == (mcq, short, long)
    assert paper['marks'] == mcq + short * 2 + long * 5
    for q in paper['mcqs']:
        assert len(q['options']) == 4
        assert q['answer'] in q['options']
