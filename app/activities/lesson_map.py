"""Student-only progress for the published items of a single lesson."""
from sqlalchemy import select, inspect
from app.models.activity import ActivityAttempt


def percent(row, item):
    """Only an explicit completion receipt can fill the final step."""
    if row.status == 'completed':
        return 100
    state = row.checkpoint or {}
    if state.get('workspace.ready') is True:
        return 99
    questions = item.get('questions') or []
    answers = state.get('answers')
    if questions and isinstance(answers, dict):
        count = sum(str(i) in answers for i in range(len(questions)))
        return min(99, 100 * count // len(questions))
    rounds = (item.get('game') or {}).get('items') or []
    solved = state.get('game.solved')
    if rounds and isinstance(solved, list):
        return min(99, 100 * len(solved) // len(rounds))
    videos = [v['asset_id'] for v in item.get('media') or [] if v.get('kind') == 'video']
    if item.get('url') and row.activity in ('film', 'story_video'):
        videos.append('source')
    if videos:
        values = [state.get(f'watched.{key}', 0) for key in videos]
        return sum(min(99, max(0, v)) for v in values if type(v) is int) // len(videos)
    # Open-ended activities have no measurable denominator.
    return 0


def lesson_map(db, student_id, lesson):
    from app.activities.contracts import digest
    if not inspect(db.connection()).has_table('activity_attempts'):
        return []
    revisions = {}
    for group in lesson['resources']:
        if group.get('demo'):
            continue
        items = group.get('items') or ([dict(group, content_id='resource', title=group['label'])]
                                       if group.get('text') or group.get('url') else [])
        for item in items:
            revisions[group['id'], str(item['content_id'])] = (digest(item), item)
    if not revisions:
        return []
    # Rank before loading checkpoint JSON so old attempts don't inflate the response.
    from sqlalchemy import func
    attempts = select(ActivityAttempt.id, func.row_number().over(
        partition_by=(ActivityAttempt.activity, ActivityAttempt.resource_key),
        order_by=(ActivityAttempt.started_at.desc(), ActivityAttempt.id.desc())
    ).label('position')).where(ActivityAttempt.student_id == student_id,
                              ActivityAttempt.lesson_id == lesson['id']).subquery()
    rows = db.scalars(select(ActivityAttempt).join(attempts, attempts.c.id == ActivityAttempt.id)
                      .where(attempts.c.position == 1).order_by(ActivityAttempt.updated_at.desc()))
    # A new practice attempt does not erase achievement on the same edition.
    completed = set(db.execute(select(ActivityAttempt.activity, ActivityAttempt.resource_key,
        ActivityAttempt.content_revision).where(ActivityAttempt.student_id==student_id,
        ActivityAttempt.lesson_id==lesson['id'], ActivityAttempt.status=='completed')).all())
    result = []
    for row in rows:
        key = row.activity, row.resource_key
        if key not in revisions or revisions[key][0] != row.content_revision:
            continue
        done = (*key,row.content_revision) in completed
        result.append(dict(activity=row.activity, resource_key=row.resource_key, status='completed' if done else row.status,
                           updated_at=row.updated_at, percent=100 if done else percent(row, revisions[key][1])))
    return result
