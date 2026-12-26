from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

STATUSES = {"draft", "in_progress", "verification_pending", "completed", "cancelled"}
TASK_STATUSES = {"prepared", "opened_google", "user_action_required", "verification_pending", "completed", "blocked"}

class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)

class TeamUserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")
    password: str = Field(min_length=12, max_length=256)

class TeamUserOut(BaseModel):
    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

class ProfileCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    username_idea: str = Field(default="", max_length=120)
    status: str = "draft"
    notes: str = Field(default="", max_length=2000)
    @field_validator("status")
    @classmethod
    def valid_status(cls, value):
        if value not in STATUSES:
            raise ValueError("Invalid profile status")
        return value

class ProfileUpdate(ProfileCreate):
    pass

class ProfileOut(ProfileCreate):
    id: int
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

class TaskUpdate(BaseModel):
    status: str
    verification_note: str = Field(default="", max_length=1000)
    @field_validator("status")
    @classmethod
    def valid_status(cls, value):
        if value not in TASK_STATUSES:
            raise ValueError("Invalid task status")
        return value

class TaskOut(BaseModel):
    id: int
    profile_id: int
    assigned_to: int | None
    created_by: int
    status: str
    verification_note: str
    created_at: datetime
    updated_at: datetime
    profile: ProfileOut
    model_config = ConfigDict(from_attributes=True)
