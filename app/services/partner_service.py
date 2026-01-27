import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from app.models.partner import Partner
from app.schemas.partner_schema import PartnerCreate, TokenRequest, TokenResponse
from fastapi import HTTPException, status
from app.core.config import settings
import jwt


class PartnerService:
    @staticmethod
    async def create_partner(data: PartnerCreate) -> Partner:
        existing = await Partner.find_one(Partner.name == data.name)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="合作方名称已存在"
            )
        client_id = secrets.token_urlsafe(16)
        raw_secret = secrets.token_urlsafe(32)
        secret_hash = hashlib.sha256(raw_secret.encode("utf-8")).hexdigest()
        partner = Partner(
            client_id=client_id,
            client_secret_hash=secret_hash,
            name=data.name,
            roles=data.roles or [],
            permissions=data.permissions or [],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        await partner.insert()
        partner_dict = partner.model_dump(exclude_none=True)
        partner_dict["client_secret"] = raw_secret
        return partner

    @staticmethod
    async def authenticate_token(req: TokenRequest) -> TokenResponse:
        partner = await Partner.find_one(
            Partner.client_id == req.client_id, Partner.is_active
        )
        if not partner:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid client_id or inactive",
            )
        secret_hash = hashlib.sha256(req.client_secret.encode("utf-8")).hexdigest()
        if secret_hash != partner.client_secret_hash:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
            )
        expire = datetime.now(timezone.utc) + timedelta(
            seconds=settings.partner_jwt_lifetime
        )
        payload = {
            "sub": f"partner:{partner.client_id}",
            "client_id": partner.client_id,
            "roles": partner.roles,
            "permissions": partner.permissions,
            "exp": expire,
        }
        token = jwt.encode(
            payload, settings.partner_jwt_secret, algorithm=settings.jwt_algorithm
        )
        return TokenResponse(
            access_token=token, expires_in=int(settings.partner_jwt_lifetime)
        )
