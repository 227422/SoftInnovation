"""Editable public identity, independent of academic profile version locking."""
from typing import Annotated

from fastapi import APIRouter, Depends

from campus_backend.auth.dependencies import Principal, require_mutation, require_user
from campus_backend.community.schemas import PublicProfile, PublicProfileUpdate
from campus_backend.community.service import CommunityService
from campus_backend.providers import get_community_service

router = APIRouter(prefix='/v2/me/public-profile', tags=['public-profile'])


@router.get('', response_model=PublicProfile)
def public_profile(principal: Annotated[Principal, Depends(require_user)],
                   service: Annotated[CommunityService, Depends(get_community_service)]):
    return service.public_profile(principal.user_id)


@router.patch('', response_model=PublicProfile)
def update_public_profile(payload: PublicProfileUpdate, principal: Annotated[Principal, Depends(require_mutation)],
                          service: Annotated[CommunityService, Depends(get_community_service)]):
    return service.update_public_profile(principal.user_id, payload)
