import numpy as np

from dinodedupe.grouping import best_anchor, greedy_groups, normalise


def v2_group_images(embeddings, threshold):
    """The grouping loop from v2's detector.ipynb (tag v2.0 on GitHub; without max_group_size), as a reference."""
    emb = np.array(embeddings, dtype=np.float32)
    norms = np.linalg.norm(emb, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    emb /= norms
    n = len(emb)
    assigned = np.zeros(n, dtype=bool)
    labels = np.full(n, -1)
    group_count = 0
    for i in range(n):
        if assigned[i]:
            continue
        sims = emb @ emb[i]
        match = (sims >= threshold) & ~assigned
        match[i] = False
        matches = np.flatnonzero(match)
        assigned[i] = True
        if matches.size:
            labels[i] = group_count
            labels[matches] = group_count
            assigned[matches] = True
            group_count += 1
    return labels


def test_same_groups_as_v2():
    rng = np.random.default_rng(1)
    centres = rng.normal(size=(30, 64))
    vectors = np.concatenate([c + rng.normal(scale=0.4, size=(rng.integers(1, 6), 64)) for c in centres])
    vectors = vectors[rng.permutation(len(vectors))]
    for threshold in (0.6, 0.75, 0.9):
        labels = np.full(len(vectors), -1)
        for number, members in enumerate(greedy_groups(vectors, threshold, progress=False)):
            labels[members] = number
        np.testing.assert_array_equal(labels, v2_group_images(vectors, threshold))


def test_anchor_first_and_unmatched_left_out():
    vectors = np.array([[1, 0], [0, 1], [0.99, 0.1], [-1, 0]])
    assert greedy_groups(vectors, 0.9, progress=False) == [[0, 2]]


def test_no_photos():
    assert greedy_groups(np.zeros((0, 4)), 0.9, progress=False) == []


def test_normalise_handles_zero_vector():
    out = normalise(np.array([[3.0, 4.0], [0.0, 0.0]]))
    np.testing.assert_allclose(out, [[0.6, 0.8], [0, 0]])


def test_best_anchor():
    anchors = np.array([[1, 0], [0, 1]])
    vectors = np.array([[0.9, 0.1], [0.1, 0.9], [0.7, 0.7], [-1, 0]])
    assert best_anchor(vectors, anchors, 0.9).tolist() == [0, 1, -1, -1]
    assert best_anchor(vectors, np.zeros((0, 2)), 0.9).tolist() == [-1, -1, -1, -1]
