"""Partial questionnaire saves: validate the whole submission, then merge."""
import hashlib
import json

from campus_backend.core.errors import AppError
from campus_backend.profile.service import require_complete_profile

from .catalog import QuestionnaireCatalog
from .ports import QuestionnaireReplay, QuestionnaireStore
from .schemas import QUESTION_IDS, UNICODE_WHITE_SPACE, QuestionnaireUpdate, QuestionnaireView


def get_questionnaire(store: QuestionnaireStore, catalog: QuestionnaireCatalog,
                      user_id: str) -> QuestionnaireView:
    current = store.get_questionnaire(user_id)
    if current is None:
        return QuestionnaireView.empty(catalog.version)
    answers = {question: list(current.answers.get(question, [])) for question in QUESTION_IDS}
    # The catalog version is the one the app renders now; answers stay as saved.
    return current.model_copy(update={'questionnaire_version': catalog.version, 'answers': answers})


def _validate(catalog: QuestionnaireCatalog, submitted: dict[str, list[str]]) -> None:
    problems = []
    for question_id, option_ids in submitted.items():
        question = catalog.question(question_id)
        if question is None:
            problems.append({'field': f'body.answers.{question_id}', 'type': 'unknown_question'})
            continue
        if len(set(option_ids)) != len(option_ids):
            problems.append({'field': f'body.answers.{question_id}', 'type': 'duplicate_option'})
            continue
        unknown = [option_id for option_id in option_ids if option_id not in question.options]
        if unknown:
            problems.append({'field': f'body.answers.{question_id}', 'type': 'unknown_option',
                             'options': unknown})
            continue
        if question.single and len(option_ids) > 1:
            problems.append({'field': f'body.answers.{question_id}', 'type': 'single_choice_only'})
        if question.exclusive and set(option_ids) & question.exclusive and len(option_ids) > 1:
            problems.append({'field': f'body.answers.{question_id}', 'type': 'exclusive_conflict'})
    if problems:
        raise AppError(422, 'validation_error', '问卷答案不符合题目要求，请检查后重试', problems)


def _merged(base: dict[str, list[str]], submitted: dict[str, list[str]]) -> dict[str, list[str]]:
    answers = {question: list(base.get(question, [])) for question in QUESTION_IDS}
    for question_id, option_ids in submitted.items():
        answers[question_id] = list(option_ids)
    return answers


def save_questionnaire(store: QuestionnaireStore, catalog: QuestionnaireCatalog, user_id: str,
                       payload: QuestionnaireUpdate, key: str) -> QuestionnaireView:
    body = payload.model_dump()
    request_hash = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    with store.transaction() as tx:
        require_complete_profile(tx.get_profile(user_id))
        replay = tx.get_replay(user_id, key)
        if replay is not None:
            if replay.request_hash != request_hash:
                raise AppError(409, 'key_payload_conflict', '该提交标识已用于其他内容，请使用新的提交标识')
            return replay.result

        expected_version = body.pop('expected_version')
        if body['questionnaire_version'] != catalog.version:
            raise AppError(422, 'validation_error', '问卷已更新，请刷新后重新填写',
                           [{'field': 'body.questionnaire_version', 'type': 'stale_catalog'}])
        submitted = body['answers']
        if submitted is not None:
            _validate(catalog, submitted)

        current = store.get_questionnaire(user_id)
        base = current.answers if current is not None else {}
        answers = _merged(base, submitted or {})
        signature = current.signature if current is not None else None
        if 'signature' in payload.model_fields_set:
            signature = payload.signature

        result = QuestionnaireView(questionnaire_version=catalog.version,
                                   version=expected_version + 1, answers=answers, signature=signature)
        if not tx.save_questionnaire(user_id, result, expected_version):
            raise AppError(409, 'version_conflict', '问卷答案已在别处更新，请重新读取后再保存')
        tx.add_replay(user_id, key, QuestionnaireReplay(request_hash, result))
    return result


def public_author(store: QuestionnaireStore, author_id: str) -> dict:
    """社区个人主页用的公开投影：只有作者编号、公开昵称与签名，不含邮箱或其他答案。

    文档把 `public_author` 定义为模块交接（不是 HTTP 接口），所以这里只提供函数，
    等社区建起来时由它的服务层调用。
    """
    current = store.get_questionnaire(author_id)
    nickname = store.get_public_nickname(author_id)
    return {'author_id': author_id, 'nickname': nickname if nickname and nickname.strip(UNICODE_WHITE_SPACE) else '校园同学',
            'signature': current.signature if current is not None else None}
