from fastapi import APIRouter
from app.schemas.partner_schema import TokenRequest, TokenResponse
from app.schemas.response import ResponseModel
from app.services.partner_service import PartnerService

router = APIRouter(prefix="/partner/auth", tags=["partner-auth"])


@router.post("/token", response_model=ResponseModel[TokenResponse])
async def partner_token(req: TokenRequest):
    try:
        token_resp = await PartnerService.authenticate_token(req)
        return ResponseModel.ok(token_resp)
    except Exception as e:
        return ResponseModel.err(str(e))
