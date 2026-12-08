"""Incremental background extraction; no call sites on the HTTP read path."""
from datetime import datetime, timezone
from campus_backend.sources.visibility import publication_contest_official_ids


def sync_schedule(repository, *, now=None, limit=100, extractor=None, transport=None, clock=None):
    from .extractor import extract_schedule
    extractor = extractor or extract_schedule
    clock = clock or ((lambda: now) if now is not None else (lambda: datetime.now(timezone.utc)))
    result = dict(scanned=0, synced=0, failed=0, skipped=0)
    repository.reconcile_withdrawals(now=clock())
    for context in repository.candidates(now=clock(), limit=limit):
        result['scanned'] += 1
        current = clock()
        claim = repository.claim(context, now=current)
        if claim is None:
            result['skipped'] += 1
            continue
        try:
            groups = extractor(context['payload'], context['decision'],
                official_ids=publication_contest_official_ids(context['payload']), now=current, transport=transport)
        except Exception:
            # Neither provider exceptions nor untrusted source text enter CLI logs.
            groups = []
        if repository.finish(claim, groups, now=clock()):
            result['synced'] += 1
        else:
            result['failed'] += 1
    return result
