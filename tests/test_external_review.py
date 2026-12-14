"""Regression cases discovered in the December 2026 independent review."""
import pytest

from punjab_test_studio.web.patterns import validate_pattern_definition
from punjab_test_studio.web.drive_sync import parse_untrusted_catalogue, _infer_book_metadata


@pytest.mark.parametrize('field', ['print_count', 'attempt_count', 'marks_each'])
@pytest.mark.parametrize('value', [True, 1.5, [], {}])
def test_pattern_rejects_non_integer_values(field, value):
    section = dict(kind='short', print_count=2, attempt_count=1, marks_each=2)
    section[field] = value
    with pytest.raises(ValueError):
        validate_pattern_definition('9', 'Physics', {'sections': [section]})


@pytest.mark.parametrize('marks', [[2, 3], [[], []], [True, True]])
def test_pattern_does_not_silently_discard_item_marks(marks):
    with pytest.raises(ValueError):
        validate_pattern_definition('9', 'Physics', {'sections': [dict(
            kind='short', print_count=2, attempt_count=1, marks_each=2,
            item_marks=marks, marking_rule='custom text cannot implement scoring')]})


def test_uploaded_catalogue_format_is_recognized():
    raw = '\ufeffclass_folder,title,source_url,relative_path,status,bytes,pages,sha256,error\nClass 09,Physics English Medium 2025-26 Class 9,https://example.test/book,Class 09/114_Physics English Medium 2025-26 Class 9.pdf,downloaded,100,1,abc,\n'
    parsed = parse_untrusted_catalogue(raw.encode('utf-8'), 'Catalogue.csv')
    assert '114_physics english medium 2025-26 class 9.pdf' in parsed


def test_zero_padded_class_and_subject_language_are_not_confused():
    hint = _infer_book_metadata('105_Urdu Class 9.pdf', 'Class 09/105_Urdu Class 9.pdf')
    assert hint['level'] == '9'
    assert hint['medium'] == ''  # Urdu is the subject; medium was not specified.


def test_api_rejects_malformed_generation_without_500_or_credit(client):
    payloads = [[1], 'hello', 2, {'idempotency_key': 42}, {'pattern_id': []},
                {'show_marking_table': 'false'}, {'use_alternate_questions': 'false'}]
    for body in payloads:
        response = client.post('/api/v1/papers', json=body)
        assert response.status_code == 400, (body, response.status_code)
    assert client.get('/api/v1/me').json['entitlement']['free_used'] == 0


def _seed_book(client, app, edition, *, questions=True):
    from punjab_test_studio.web.database import db
    from punjab_test_studio.web.drive_sync import review_library_book
    from punjab_test_studio.web.time_utils import utc_now
    with app.app_context():
        now = db().ts(utc_now())
        row = db().execute(
            'INSERT INTO library_books(title,level,subject,medium,edition,created_at,updated_at) '
            'VALUES(?,?,?,?,?,?,?) RETURNING id',
            ('Physics ' + edition, '9', 'Physics', 'English Medium', edition, now, now)).fetchone()
        book_id = row['id']
        actor = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        review_library_book(book_id, actor=actor, updates=dict(publication_status='published',
            approve_current_edition=True, edition_source_url='https://pectaa.edu.pk/curriculum-compliance/'))
    if questions:
        for kind in ('mcq', 'short', 'long'):
            result = client.post('/api/v1/admin/reviewed-questions', json=dict(
                level='9', subject='Physics', chapter='Kinematics', medium='English Medium',
                textbook_edition=edition, source_book_id=book_id, source_page_ref='p. 34',
                kind=kind, prompt_text=f'{kind} from {edition}', options=['A', 'B', 'C', 'D'], correct_answer='A'))
            assert result.status_code == 201, result.json
            q_id = result.json['question']['id']
            assert client.post(f'/api/v1/admin/reviewed-questions/{q_id}/review',
                               json={'decision': 'reviewed'}).status_code == 200
    return book_id


def _generation(**overrides):
    return dict(level='9', subject='Physics', chapters=['Kinematics'],
                mcq_count=1, short_count=1, long_count=1, **overrides)


def test_current_default_rejects_legacy_and_unknown_modes_without_charging(client, app):
    app.config['CURRENT_TEXTBOOKS_ONLY'] = True
    for mode in ('legacy_practice', 'mistyped-mode'):
        assert client.post('/api/v1/papers', json=_generation(generation_mode=mode)).status_code == 400
    assert client.post('/api/v1/papers', json=_generation()).status_code == 422
    assert client.get('/api/v1/me').json['entitlement']['free_used'] == 0


def test_current_versions_preserve_citations_and_exclude_older_editions(client, app):
    app.config['CURRENT_TEXTBOOKS_ONLY'] = True
    _seed_book(client, app, '2020')
    current_id = _seed_book(client, app, '2026-27')
    response = client.post('/api/v1/papers', json=_generation(version_count=3))
    assert response.status_code == 200, response.json
    for version in response.json['versions']:
        for key in ('mcqs', 'short_items', 'long_items'):
            q = version['paper'][key][0]
            assert q['source_book_id'] == current_id
            assert q['textbook_edition'] == '2026-27'
            assert q['source_page_ref'] == 'p. 34'
    assert client.post('/api/v1/papers', json=_generation(edition='2020')).status_code == 422
    assert client.get('/api/v1/me').json['entitlement']['free_used'] == 3


@pytest.mark.parametrize('change', ['no_questions', 'missing', 'archived', 'hash', 'size', 'modified', 'uncited'])
def test_unavailable_current_content_never_falls_back_to_old_book(client, app, change):
    from punjab_test_studio.web.database import db
    app.config['CURRENT_TEXTBOOKS_ONLY'] = True
    _seed_book(client, app, '2020')
    current_id = _seed_book(client, app, '2026-27', questions=change != 'no_questions')
    statements = {
        'missing': "UPDATE library_books SET sync_status='missing' WHERE id=?",
        'archived': "UPDATE library_books SET publication_status='archived' WHERE id=?",
        'hash': "UPDATE library_books SET drive_md5='changed' WHERE id=?",
        'size': 'UPDATE library_books SET size_bytes=123 WHERE id=?',
        'modified': "UPDATE library_books SET drive_modified_at='2026-12-01T00:00:00+00:00' WHERE id=?",
        'uncited': "UPDATE questions SET source_page_ref='' WHERE source_book_id=?",
    }
    if change in statements:
        with app.app_context():
            db().execute(statements[change], (current_id,))
    result = client.post('/api/v1/papers', json=_generation())
    assert result.status_code == 422, result.json
    assert client.get('/api/v1/me').json['entitlement']['free_used'] == 0


def test_legacy_saved_paper_remains_readable_but_replacement_cannot_bypass_current_policy(client, app):
    result = client.post('/api/v1/papers', json=_generation()).json
    public_id = result['public_id']
    app.config['CURRENT_TEXTBOOKS_ONLY'] = True
    assert client.get(f'/api/v1/documents/{public_id}').status_code == 200
    from punjab_test_studio.web.database import db
    from punjab_test_studio.web.papers import replace_draft_question
    with app.app_context():
        user = db().execute("SELECT * FROM users WHERE email='teacher@example.test'").fetchone()
        with pytest.raises(ValueError, match='current reviewed textbooks'):
            replace_draft_question(public_id, user=user, expected_revision=1, kind='mcq', index=0)
