from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

STATUSES = {"draft", "in_progress", "verification_pending", "completed", "cancelled"}

class ProfileCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    username_idea: str = Field(default="", max_length=120)
    status: str = "draft"
    notes: str = Field(default="", max_length=2000)

class ProfileUpdate(ProfileCreate):
    pass

class ProfileOut(ProfileCreate):
    id: int
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
