from collections import Counter


def source_index(db, case):
    records = db.execute('SELECT track, cue, length(raw), digest FROM source_window '
                         'WHERE case_id = ?', (case,))
    return {(track, cue): (size, digest) for track, cue, size, digest in records}


def stock(header, current):
    counts = Counter()
    findings = []
    for original in header['findings']:
        present = []
        removed = []
        for ref in original['references']:
            if ref['visibility'] != 'window':
                continue
            identity = (ref['track'], ref['cue'])
            stored = current.get(identity)
            if stored is None or ref['sha256'] != stored[1]:
                removed.append(list(identity))
            else:
                present.append(list(identity))
        review = original['review']
        if removed:
            review = 'index'
        counts[review] += 1
        findings.append({'finding': original['finding'], 'available_review': review,
                         'collectible': present, 'removed': removed})
    return {'findings': findings, 'review_counts': dict(sorted(counts.items())),
            'inventory': summarize_stock(findings, current)}


def summarize_stock(rows, windows):
    """Account for unique windows and quantify how often a reviewer relies on shared source."""
    reused = {}
    ready = 0
    loss = 0
    for item in rows:
        ready += item['available_review'] == 'source'
        loss += bool(item['removed'])
        for track, cue in item['collectible']:
            key = (track, cue)
            reused[key] = reused.get(key, 0) + 1
    reference_count = sum(reused.values())
    shared_references = reference_count - len(reused)
    return {'source_ready': ready, 'affected_by_removal': loss,
            'raw_referenced_bytes': sum(windows[key][0] * count for key, count in reused.items()),
            'shared_reference_count': shared_references}
