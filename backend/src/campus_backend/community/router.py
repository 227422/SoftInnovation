"""Session-scoped community routes; every mutation uses the shared CSRF guard."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Response

from campus_backend.auth.dependencies import Principal, require_mutation, require_user
from campus_backend.providers import get_community_service

from .schemas import (BookmarkUpdate, BookmarkView, Comment, CommentCreate, FollowUpdate, FollowView,
                      Identifier, LikeUpdate, LikeView, Page, Post, PostCard, PostCreate, PostDetail,
                      PostType, PostUpdate, ReportCreate, ReportView, UserPage)
from .service import CommunityService

router = APIRouter(prefix='/v2/community', tags=['community'])
User = Annotated[Principal, Depends(require_user)]
Writer = Annotated[Principal, Depends(require_mutation)]
Service = Annotated[CommunityService, Depends(get_community_service)]
Key = Annotated[str, Header(alias='Idempotency-Key', min_length=8, max_length=128)]


@router.post('/posts', response_model=Post, status_code=201)
def create_post(payload: PostCreate, principal: Writer, service: Service, idempotency_key: Key):
    return service.create_post(principal.user_id, payload, idempotency_key)


@router.get('/posts', response_model=Page[PostCard])
def posts(principal: User, service: Service, sort: Literal['recommended', 'latest'] = 'recommended',
          topic_tag: str | None = None, post_type: PostType | None = None,
          notice_id: Identifier | None = None, contest_id: Identifier | None = None,
          following_only: bool = False, bookmarked_only: bool = False,
          author_id: Identifier | None = None, q: str | None = None, cursor: str | None = None,
          limit: Annotated[int, Query(ge=1, le=50)] = 20):
    return service.page(principal.user_id, sort=sort, topic_tag=topic_tag, post_type=post_type,
                        notice_id=notice_id, contest_id=contest_id, following_only=following_only,
                        bookmarked_only=bookmarked_only, author_id=author_id, q=q, cursor=cursor, limit=limit)


@router.get('/posts/{post_id}', response_model=PostDetail)
def detail(post_id: str, principal: User, service: Service):
    return service.detail(principal.user_id, post_id)


@router.patch('/posts/{post_id}', response_model=Post)
def update_post(post_id: str, payload: PostUpdate, principal: Writer, service: Service):
    return service.update_post(principal.user_id, post_id, payload)


@router.delete('/posts/{post_id}', status_code=204)
def delete_post(post_id: str, principal: Writer, service: Service):
    service.delete_post(principal.user_id, post_id)
    return Response(status_code=204)


@router.post('/posts/{post_id}/comments', response_model=Comment, status_code=201)
def create_comment(post_id: str, payload: CommentCreate, principal: Writer, service: Service, idempotency_key: Key):
    return service.create_comment(principal.user_id, post_id, payload, idempotency_key)


@router.get('/posts/{post_id}/comments', response_model=Page[Comment])
def comments(post_id: str, principal: User, service: Service, cursor: str | None = None,
             limit: Annotated[int, Query(ge=1, le=50)] = 10):
    return service.comments(principal.user_id, post_id, cursor=cursor, limit=limit)


@router.delete('/comments/{comment_id}', status_code=204)
def delete_comment(comment_id: str, principal: Writer, service: Service):
    service.delete_comment(principal.user_id, comment_id)
    return Response(status_code=204)


@router.put('/posts/{post_id}/like', response_model=LikeView)
def like(post_id: str, payload: LikeUpdate, principal: Writer, service: Service):
    return service.set_like(principal.user_id, post_id, payload.liked)


@router.put('/posts/{post_id}/bookmark', response_model=BookmarkView)
def bookmark(post_id: str, payload: BookmarkUpdate, principal: Writer, service: Service):
    return service.set_bookmark(principal.user_id, post_id, payload.bookmarked)


@router.post('/reports', response_model=ReportView, status_code=201)
def report(payload: ReportCreate, principal: Writer, service: Service, idempotency_key: Key):
    return service.report(principal.user_id, payload, idempotency_key)


@router.get('/users/{user_id}', response_model=UserPage)
def public_user(user_id: str, principal: User, service: Service):
    return service.user_page(principal.user_id, user_id)


@router.put('/users/{user_id}/follow', response_model=FollowView)
def follow(user_id: str, payload: FollowUpdate, principal: Writer, service: Service):
    return service.set_follow(principal.user_id, user_id, payload.following)
