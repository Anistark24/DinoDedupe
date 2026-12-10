"""Grouping similar photos by the cosine similarity of their embeddings.

These functions only work on arrays; `workflow.py` connects them to the database.
"""

import numpy as np
from tqdm import tqdm


def normalise(vectors: np.ndarray) -> np.ndarray:
    """Scale every row to length 1, so a dot product between rows is their cosine similarity."""
    vectors = np.asarray(vectors, dtype=np.float32)
    lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
    lengths[lengths == 0] = 1.0
    return vectors / lengths


def greedy_groups(vectors: np.ndarray, threshold: float, progress: bool = True) -> list[list[int]]:
    """Group rows of `vectors` (already in sorted path order) the v2 way.

    The first photo not yet in a group becomes an anchor, and every other photo not yet
    in a group with similarity >= threshold joins it. Returns row numbers of each group
    with the anchor first. Photos without a match are not in any group.
    """
    emb = normalise(vectors)
    n = len(emb)
    assigned = np.zeros(n, dtype=bool)
    groups = []
    for i in tqdm(range(n), desc="Grouping photos", unit=" photo", disable=not progress):
        if assigned[i]:
            continue
        assigned[i] = True
        matches = np.flatnonzero((emb @ emb[i] >= threshold) & ~assigned)
        if matches.size:
            assigned[matches] = True
            groups.append([i, *matches.tolist()])
    return groups


def best_anchor(vectors: np.ndarray, anchors: np.ndarray, threshold: float) -> np.ndarray:
    """For each row of `vectors`, the index of the most similar anchor if that similarity
    is >= threshold, otherwise -1."""
    if len(vectors) == 0 or len(anchors) == 0:
        return np.full(len(vectors), -1)
    sims = normalise(vectors) @ normalise(anchors).T
    best = sims.argmax(axis=1)
    best[sims.max(axis=1) < threshold] = -1
    return best
