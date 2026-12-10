from datetime import date, datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


class ItemCategory(str, Enum):
    produce = "produce"
    dairy = "dairy"
    meat = "meat"
    seafood = "seafood"
    beverages = "beverages"
    leftovers = "leftovers"
    condiments = "condiments"
    other = "other"


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str | None = None


class AuthRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    display_name: str | None = Field(default=None, max_length=120)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    mock: bool = False


class InventoryItemBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: float = Field(gt=0, default=1)
    unit: str = Field(default="each", max_length=40)
    category: ItemCategory = ItemCategory.other
    expires_on: date | None = None
    location: str = Field(default="fridge", max_length=80)
    notes: str | None = Field(default=None, max_length=500)


class InventoryItemCreate(InventoryItemBase):
    refrigerator_id: UUID | None = None


class InventoryItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, max_length=40)
    category: ItemCategory | None = None
    expires_on: date | None = None
    location: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)


class InventoryItemOut(InventoryItemBase):
    id: UUID
    refrigerator_id: UUID
    created_at: datetime
    updated_at: datetime


class InventoryEventOut(BaseModel):
    id: UUID
    refrigerator_id: UUID
    item_id: UUID | None = None
    event_type: str
    summary: str
    created_at: datetime


class DashboardStats(BaseModel):
    total_items: int
    expiring_soon: int
    expired: int
    categories: dict[str, int]
    recent_activity: list[InventoryEventOut]
    expiring_items: list[InventoryItemOut]
    expired_items: list[InventoryItemOut]


class DetectionOut(BaseModel):
    id: str
    name: str
    category: ItemCategory
    quantity: float
    unit: str
    confidence: float
    accepted: bool = True
    role: str = "add"  # add | matched


class RemovalCandidateOut(BaseModel):
    """Inventory item present before the scan but missing from after detections."""

    item_id: UUID
    name: str
    quantity: float
    unit: str
    category: ItemCategory
    accepted: bool = True  # True = confirm removal


class UnchangedItemOut(BaseModel):
    item_id: UUID
    name: str
    matched_label: str


class AnalyzeResponse(BaseModel):
    scan_session_id: UUID
    detections: list[DetectionOut]
    provider: str
    mock: bool
    message: str
    to_remove: list[RemovalCandidateOut] = Field(default_factory=list)
    unchanged: list[UnchangedItemOut] = Field(default_factory=list)
    reconciliation_message: str = ""


class ConfirmDetection(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=120)
    category: ItemCategory = ItemCategory.other
    quantity: float = Field(gt=0)
    unit: str = Field(default="each", max_length=40)
    accepted: bool = True


class ConfirmRemoval(BaseModel):
    item_id: UUID
    accepted: bool = True  # True = remove from inventory


class ConfirmRequest(BaseModel):
    scan_session_id: UUID
    detections: list[ConfirmDetection]
    removals: list[ConfirmRemoval] = Field(default_factory=list)


class ConfirmResponse(BaseModel):
    scan_session_id: UUID
    added: list[InventoryItemOut]
    removed: list[InventoryItemOut] = Field(default_factory=list)
    rejected_count: int
    message: str


class HealthOut(BaseModel):
    status: str
    mock_mode: bool
    vision_mock: bool
    vision_provider: str = "mock"  # mock | openai | jev
    app: str


class RecipeIngredientOut(BaseModel):
    name: str
    quantity: float = 1
    unit: str = "each"
    optional: bool = False
    have: bool = False
    matched_inventory_name: str | None = None


class RecipeSummaryOut(BaseModel):
    id: str
    title: str
    description: str
    minutes: int
    tags: list[str] = Field(default_factory=list)
    have_count: int
    need_count: int
    optional_missing: int = 0
    match_ratio: float
    provider: str = "rule_catalog"


class RecipeDetailOut(RecipeSummaryOut):
    ingredients: list[RecipeIngredientOut]
    steps: list[str]
    shopping_list: list[str] = Field(default_factory=list)


class RecipeListOut(BaseModel):
    recipes: list[RecipeSummaryOut]
    inventory_count: int
    provider: str
    message: str


class NotificationOut(BaseModel):
    id: str
    title: str
    body: str
    kind: str  # expired | expiring | activity | tip
    read: bool = False
    created_at: datetime
    href: str | None = None


class NotificationListOut(BaseModel):
    notifications: list[NotificationOut]
    unread_count: int
    message: str = ""


class NotificationPrefsOut(BaseModel):
    notify_days_before: int = 3
    notify_expired: bool = True
    message: str = ""


class NotificationPrefsUpdate(BaseModel):
    notify_days_before: int | None = Field(default=None, ge=0, le=14)
    notify_expired: bool | None = None


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=8, max_length=2048)
    keys: dict[str, str]


class PushStatusOut(BaseModel):
    push_enabled: bool
    public_key: str | None = None
    subscribed: bool = False
    message: str = ""


class PushSendOut(BaseModel):
    sent: int
    failed: int
    message: str
