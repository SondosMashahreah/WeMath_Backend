"""Assessment rules independent of the HTTP layer, persistence and UI."""
from datetime import timedelta, timezone
from app.domain.learning import DomainError


def is_choice(question):
    return question.get("type", "mcq") in ("true_false", "mcq")


def is_correct(question, answer):
    return type(answer) is int and answer == question["correct"]


def answered(question,index,answers):
    value=answers.get(str(index))
    def text(v):
        return isinstance(v,str) and bool(v.strip())
    if question.get('options'):
        return (type(value) is int and 0<=value<len(question['options']) and
                (not question.get('correction') or value!=1 or text(answers.get('fix'+str(index)))))
    if question.get('type')=='line':
        return isinstance(value,list) and bool(value) and all(type(n) is int and
            question.get('line_start',-6)<=n<=question.get('line_end',6) for n in value)
    if question.get('type')=='table':
        value={} if value is None else value
        return isinstance(value,dict) and all(cell or text(value.get(f'{i}-{j}'))
            for i,row in enumerate(question['grid']) for j,cell in enumerate(row))
    return text(value)


def deadline(row,item):
    minutes=(item.get('rules') or {}).get('minutes')
    if minutes and item.get('questions'):
        start=row.started_at
        return (start if start.tzinfo else start.replace(tzinfo=timezone.utc))+timedelta(minutes=minutes)


def completion_result(activity, item, checkpoint, interactions, seconds, *, expired=False):
    result = {"kind": "participation", "mastery_assessed": False}
    questions = item.get("questions") or []
    if questions:
        answers = checkpoint.get("answers", {})
        if not isinstance(answers, dict) or (not expired and any(
            not answered(q, i, answers) for i, q in enumerate(questions)
        )):
            raise DomainError("أكملي الإجابات قبل التصحيح", 422)
        if activity == "worksheet":
            return result
        choices = [(i, q) for i, q in enumerate(questions) if is_choice(q)]
        if choices:
            result.update(kind="practice",
                          score=sum(q.get("points", 1) for i, q in choices
                                    if is_correct(q, answers.get(str(i)))),
                          max_score=sum(q.get("points", 1) for _, q in choices))
        if activity == "quiz":
            result["ungraded"] = len(questions) - len(choices)
    elif item.get("game"):
        if checkpoint.get("workspace.ready") is not True:
            raise DomainError("لم تنتهِ اللعبة بعد", 422)
    else:
        videos = [m["asset_id"] for m in item.get("media", []) if m["kind"] == "video"]
        if item.get("url") and activity in ("film", "story_video"):
            videos.append("source")
        if videos and not all(checkpoint.get("ended." + k) is True for k in videos):
            raise DomainError("لم تنتهِ مشاهدة الفيديو بعد", 422)
        if not videos and (not interactions or seconds < 5):
            raise DomainError("تابع قراءة النشاط والتفاعل معه قبل إكماله", 422)
    return result


def apply_mark(result, question, index, points):
    key = str(index)
    marks = result.get("marks", {})
    maximum = question.get("points", 1)
    if key in marks or is_choice(question) or not 0 <= points <= maximum or not result.get("ungraded"):
        raise DomainError("السؤال مصحّح أو العلامة غير صالحة", 409)
    return {**result, "marks": {**marks, key: points}, "kind": "practice",
            "score": result.get("score", 0) + points,
            "max_score": result.get("max_score", 0) + maximum,
            "ungraded": result["ungraded"] - 1}
