import sqlite3

import pytest

from enterprise_agent.research_review import ResearchReviewStore


def test_confirmation_requires_original_and_real_input(tmp_path):
    store = ResearchReviewStore(tmp_path)
    evidence = {'doc_id': 'demo', 'source_version': 'a' * 64, 'pdf_page': 1}
    with pytest.raises(ValueError):
        store.append('case1', 'supports', '', 'note', evidence, original_checked=True)
    with pytest.raises(ValueError):
        store.append('case1', 'supports', 'actual user', 'note', evidence)
    row = store.append('case1', 'supports', 'actual user', 'checked original', evidence,
                       original_checked=True, independence_attested=True)
    assert row['label_changed'] is False
    assert row['knowledge_published'] is False
    assert store.list_reviews('case1')[0] == row


def test_history_persists_without_overwriting_and_is_immutable(tmp_path):
    store = ResearchReviewStore(tmp_path)
    evidence = {'doc_id': 'demo'}
    first = store.append('case1', 'uncertain', 'user', 'needs table review', evidence)
    store.append('case1', 'disputes', 'user', 'column mismatch', evidence)
    reopened = ResearchReviewStore(tmp_path)
    assert len(reopened.list_reviews('case1')) == 2
    with sqlite3.connect(store.path) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('DELETE FROM human_reviews WHERE review_id=?', (first['review_id'],))


def test_feedback_does_not_touch_old_runtime_or_gold(tmp_path):
    store = ResearchReviewStore(tmp_path)
    store.append('case1', 'uncertain', 'user', 'pending', {'doc_id': 'demo'})
    assert not (tmp_path / 'runtime').exists()
    assert not (tmp_path / 'data').exists()
