from fastapi import APIRouter, Depends
from typing import List
from app.schemas.partner_schema import PartnerCreate, PartnerRead
from app.schemas.response import ResponseModel
from app.services.partner_service import PartnerService
from app.core.permissions import require_superuser
from app.core.partner_security import require_partner_permissions

router = APIRouter(prefix="/partner", tags=["partner"])


@router.post("/", response_model=ResponseModel[PartnerRead])
async def create_partner(data: PartnerCreate, admin=Depends(require_superuser)):
    try:
        partner = await PartnerService.create_partner(data)
        return ResponseModel.ok(partner)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get("/", response_model=ResponseModel[List[PartnerRead]])
async def list_partners(admin=Depends(require_superuser)):
    apps = await PartnerService.list_all()
    return ResponseModel.ok(apps)


@router.get(
    "/device", dependencies=[Depends(require_partner_permissions("device:read"))]
)
async def get_device_status():
    pass
