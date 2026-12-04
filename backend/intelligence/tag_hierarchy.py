"""Tag hierarchy: parent/child trees and upward inheritance materialisation.

Membership propagates strictly upward: a post carrying a child tag is
automatically classified by every ancestor tag. Propagated rows materialise
in ``article_tags`` with source='inherited' and are a pure cache — a tag
only receives an inherited row for items that have no direct row of their
own. Only direct 'manual' rows ever feed AI centroids, so there is no
feedback loop through inherited or AI-assigned rows.
"""

import logging

logger = logging.getLogger(__name__)

# ── Tree helpers ──────────────────────────────────────────────────────────────

def load_tag_tree(conn, user_id: int) -> dict[int, int | None]:
    """Map of tag_id → parent_tag_id (None = root) for one user's tags."""
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, parent_tag_id FROM smart_tags WHERE user_id = %s",
            (user_id,),
        )
        return {int(row[0]): (int(row[1]) if row[1] is not None else None)
                for row in cursor.fetchall()}
    finally:
        cursor.close()


def load_tag_tree_all(conn) -> dict[int, int | None]:
    """Map of tag_id → parent_tag_id for every tag in the instance."""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, parent_tag_id FROM smart_tags")
        return {int(row[0]): (int(row[1]) if row[1] is not None else None)
                for row in cursor.fetchall()}
    finally:
        cursor.close()


def ancestors_of(parent_of: dict[int, int | None], tag_id: int) -> list[int]:
    """Chain from the immediate parent up to the root (excluding tag_id)."""
    chain: list[int] = []
    seen = {tag_id}
    parent = parent_of.get(tag_id)
    while parent is not None and parent not in seen:
        chain.append(parent)
        seen.add(parent)
        parent = parent_of.get(parent)
    return chain


def descendants_of(parent_of: dict[int, int | None], tag_id: int) -> set[int]:
    """Every tag strictly below tag_id (children, grandchildren, …)."""
    children: dict[int, list[int]] = {}
    for tid, parent in parent_of.items():
        if parent is not None:
            children.setdefault(parent, []).append(tid)
    out: set[int] = set()
    stack = list(children.get(tag_id, []))
    while stack:
        tid = stack.pop()
        if tid in out:
            continue
        out.add(tid)
        stack.extend(children.get(tid, []))
    return out


def would_create_cycle(parent_of: dict[int, int | None], tag_id: int, new_parent: int | None) -> bool:
    """True if setting tag_id's parent to new_parent closes a loop."""
    if new_parent is None or new_parent == tag_id:
        return new_parent == tag_id
    # new_parent must not be a descendant of tag_id (tag_id would become
    # its own ancestor).
    return tag_id in ancestors_of(parent_of, new_parent)


# ── Inheritance materialisation ───────────────────────────────────────────────

def sync_item_inheritance(user_id: int, item_ids: list[str]) -> int:
    """Recompute inherited rows for specific items (live assign/unassign).

    For each item: membership tags = its direct tags (any source except
    'inherited') plus all their ancestors. An inherited row is desired for
    every membership tag without a direct row. Stale inherited rows
    (membership lost after an unassign) are removed.
    Returns the number of rows inserted or deleted.
    """
    if not item_ids:
        return 0
    from database.init_db import get_db

    changed = 0
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            parent_of = load_tag_tree(conn, user_id)
            fmt = ",".join(["%s"] * len(item_ids))
            cursor.execute(
                f"SELECT item_id, tag_id, source FROM article_tags "
                f"WHERE user_id = %s AND item_id IN ({fmt})",
                [user_id] + list(item_ids),
            )
            rows = cursor.fetchall()
        finally:
            cursor.close()

        per_item: dict[str, tuple[set[int], set[int]]] = {}
        for item_id, tag_id, source in rows:
            direct, inherited = per_item.setdefault(item_id, (set(), set()))
            if source == "inherited":
                inherited.add(int(tag_id))
            else:
                direct.add(int(tag_id))

        to_add: list[tuple] = []
        to_del: list[tuple] = []
        for item_id, (direct, inherited) in per_item.items():
            desired: set[int] = set()
            for tid in direct:
                desired.update(ancestors_of(parent_of, tid))
            desired -= direct
            for tid in desired - inherited:
                to_add.append((user_id, item_id, tid))
            for tid in inherited - desired:
                to_del.append((item_id, tid))

        try:
            wcursor = conn.cursor()
            try:
                if to_add:
                    wcursor.executemany(
                        "INSERT IGNORE INTO article_tags "
                        "(user_id, item_id, tag_id, source) "
                        "VALUES (%s, %s, %s, %s)",
                        [(u, i, t, "inherited") for u, i, t in to_add],
                    )
                    changed += wcursor.rowcount
                if to_del:
                    for item_id, tid in to_del:
                        wcursor.execute(
                            "DELETE FROM article_tags "
                            "WHERE item_id = %s AND tag_id = %s "
                            "AND user_id = %s AND source = 'inherited'",
                            (item_id, tid, user_id),
                        )
                        changed += wcursor.rowcount
                conn.commit()
            finally:
                wcursor.close()
        finally:
            cursor.close()
    return changed


def rebuild_user_inheritance(user_id: int) -> int:
    """Bulk (re)materialisation for one user after full tag evaluation.

    Recomputes membership for every tag bottom-up: full_set(T) = items
    directly tagged T ∪ full_set of each child. Desired inherited rows for
    T are full_set(T) minus its direct rows.
    """
    from database.init_db import get_db

    with get_db() as conn:
        cursor = conn.cursor()
        try:
            parent_of = load_tag_tree(conn, user_id)
            children: dict[int, list[int]] = {}
            for tid, parent in parent_of.items():
                if parent is not None:
                    children.setdefault(parent, []).append(tid)

            cursor.execute(
                "DELETE FROM article_tags WHERE user_id = %s AND source = 'inherited'",
                (user_id,),
            )

            direct_sets: dict[int, set[str]] = {tid: set() for tid in parent_of}
            cursor.execute(
                "SELECT tag_id, item_id FROM article_tags WHERE user_id = %s",
                (user_id,),
            )
            for tag_id, item_id in cursor.fetchall():
                if int(tag_id) in direct_sets:
                    direct_sets[int(tag_id)].add(str(item_id))

            # Post-order via iterative DFS from roots.
            full_sets: dict[int, set[str]] = {}
            stack: list[tuple[int, bool]] = [
                (tid, False) for tid in parent_of if parent_of[tid] is None
            ]
            while stack:
                tid, processed = stack.pop()
                if processed:
                    acc = set(direct_sets.get(tid, set()))
                    for child in children.get(tid, []):
                        acc |= full_sets.get(child, set())
                    full_sets[tid] = acc
                else:
                    stack.append((tid, True))
                    for child in children.get(tid, []):
                        stack.append((child, False))

            batch: list[tuple] = []
            for tid, full in full_sets.items():
                for item_id in full - direct_sets.get(tid, set()):
                    batch.append((user_id, item_id, tid))

            inserted = 0
            for i in range(0, len(batch), 1000):
                cursor.executemany(
                    "INSERT IGNORE INTO article_tags "
                    "(user_id, item_id, tag_id, source) "
                    "VALUES (%s, %s, %s, %s)",
                    [(u, i, t, "inherited") for u, i, t in batch[i:i + 1000]],
                )
                inserted += cursor.rowcount
            conn.commit()
            if inserted:
                logger.info("Inheritance rebuilt for user %d: %d rows", user_id, inserted)
            return inserted
        finally:
            cursor.close()
