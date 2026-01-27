from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from typing import List
from app.models.partner import Partner
from app.core.config import settings

oauth2_scheme_partner = OAuth2PasswordBearer(tokenUrl="/api/v1/partner/auth/token")


class PartnerPayload:
    client_id: str
    roles: List[str]
    permissions: List[str]


async def get_current_partner(
    token: str = Depends(oauth2_scheme_partner),
) -> PartnerPayload:
    try:
        payload = jwt.decode(
            token, settings.partner_jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        if not payload.get("sub", "").startswith("partner:"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject"
            )
        client_id = payload.get("client_id")
        partner = await Partner.find_one(
            Partner.client_id == client_id, Partner.is_active
        )
        if not partner:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or inactive partner",
            )
        return PartnerPayload(
            client_id=client_id, roles=partner.roles, permissions=partner.permissions
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )


def require_partner_permissions(*required_perms: str):
    async def _dep(partner: PartnerPayload = Depends(get_current_partner)):
        if "*" in partner.permissions:
            return partner
        for perm in required_perms:
            if perm in partner.permissions:
                return partner
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied for partner",
        )

    return _dep
